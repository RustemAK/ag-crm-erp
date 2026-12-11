import json
import re
import secrets
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import Request
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.service import record_audit
from app.modules.auth.models import User
from app.modules.billing.models import Invoice
from app.modules.crm.models import Counterparty
from app.modules.crm.schemas import CounterpartyCreate, DealCreate, TreatmentObjectCreate
from app.modules.crm.service import create_counterparty, create_deal, create_object
from app.modules.documents.models import Document
from app.modules.notifications.telegram import create_notification
from app.modules.warehouse.models import Nomenclature, WarehouseBatch
from app.modules.warehouse.router import _expiry_traffic_light

_CLIENT_TYPE_MAP: dict[str, Literal["ТОО", "ИП", "Физлицо"]] = {
    "тоо": "ТОО",
    "жшс": "ТОО",
    "ао": "ТОО",
    "юрлицо": "ТОО",
    "юридическое лицо": "ТОО",
    "legal": "ТОО",
    "ип": "ИП",
    "жк": "ИП",
    "индивидуальный предприниматель": "ИП",
    "ie": "ИП",
    "физлицо": "Физлицо",
    "физ.лицо": "Физлицо",
    "физ. лицо": "Физлицо",
    "физическое лицо": "Физлицо",
    "жеке тұлға": "Физлицо",
    "жеке тулга": "Физлицо",
    "частное лицо": "Физлицо",
    "individual": "Физлицо",
}

_SERVICE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("дезинфекц", "DISINFECTION"),
    ("залалсыздан", "DISINFECTION"),
    ("disinfect", "DISINFECTION"),
    ("дезинсекц", "DISINSECTION"),
    ("таракан", "DISINSECTION"),
    ("тарақан", "DISINSECTION"),
    ("клоп", "DISINSECTION"),
    ("насеком", "DISINSECTION"),
    ("жәндік", "DISINSECTION"),
    ("жандик", "DISINSECTION"),
    ("клещ", "DISINSECTION"),
    ("кене", "DISINSECTION"),
    ("disinsect", "DISINSECTION"),
    ("дератизац", "DERATIZATION"),
    ("грызун", "DERATIZATION"),
    ("крыс", "DERATIZATION"),
    ("мыш", "DERATIZATION"),
    ("егеуқұйрық", "DERATIZATION"),
    ("тышқан", "DERATIZATION"),
    ("derat", "DERATIZATION"),
    ("фумигац", "FUMIGATION"),
    ("fumigat", "FUMIGATION"),
    ("обработк", "DISINFECTION"),
    ("өңдеу", "DISINFECTION"),
    ("ондеу", "DISINFECTION"),
)


class LeadIntakeInput(BaseModel):
    name: str = Field(
        min_length=2,
        max_length=300,
        description="Имя клиента или название компании",
    )
    client_type: Literal["ТОО", "ИП", "Физлицо", "LEGAL", "IE", "INDIVIDUAL"] = Field(
        description="Тип клиента: ТОО, ИП или Физлицо"
    )
    phone: str = Field(description="Контактный телефон (10–15 цифр)")
    service_type: str = Field(
        min_length=2,
        max_length=200,
        description="Тип обработки: дезинфекция, дезинсекция или дератизация",
    )
    area_sqm: Decimal = Field(gt=0, le=Decimal("1000000"), description="Площадь объекта в м²")
    address: str = Field(min_length=3, max_length=500, description="Адрес и город объекта")
    bin_iin: str | None = Field(
        default=None,
        description="БИН или ИИН из 12 цифр (необязательно)",
    )

    @field_validator("client_type", mode="before")
    @classmethod
    def normalize_client_type(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        mapped = _CLIENT_TYPE_MAP.get(cleaned.lower())
        return mapped if mapped is not None else cleaned

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        raw = value.strip()
        if any(ch.isalpha() for ch in raw):
            raise ValueError("Телефон не должен содержать буквы; укажите 10–15 цифр.")
        if not re.fullmatch(r"[\d\s+\-()]+", raw):
            raise ValueError("Телефон содержит недопустимые символы; укажите 10–15 цифр.")
        digits = re.sub(r"\D", "", raw)
        if not (10 <= len(digits) <= 15):
            raise ValueError("Номер телефона должен содержать от 10 до 15 цифр.")
        return f"+{digits}"

    @field_validator("service_type")
    @classmethod
    def validate_service_type(cls, value: str) -> str:
        cleaned = value.strip()
        low = cleaned.lower()
        if not any(stem in low for stem, _ in _SERVICE_KEYWORDS):
            raise ValueError(
                "Укажите тип обработки: дезинфекция, дезинсекция или дератизация."
            )
        return cleaned

    @field_validator("bin_iin", mode="before")
    @classmethod
    def validate_bin_iin(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return None
            if len(cleaned) != 12 or not cleaned.isdigit():
                raise ValueError("БИН/ИИН должен состоять ровно из 12 цифр.")
            return cleaned
        raise ValueError("БИН/ИИН должен состоять ровно из 12 цифр.")

    def to_crm_counterparty_type(self) -> Literal["LEGAL", "IE", "INDIVIDUAL"]:
        mapping: dict[str, Literal["LEGAL", "IE", "INDIVIDUAL"]] = {
            "ТОО": "LEGAL",
            "LEGAL": "LEGAL",
            "ИП": "IE",
            "IE": "IE",
            "Физлицо": "INDIVIDUAL",
            "INDIVIDUAL": "INDIVIDUAL",
        }
        return mapping[self.client_type]

    def to_crm_service_types(self) -> list[str]:
        low = self.service_type.lower()
        found: list[str] = []
        for stem, code in _SERVICE_KEYWORDS:
            if stem in low and code not in found:
                found.append(code)
        return found or ["DISINFECTION"]

    def to_object_type(self) -> Literal["RESIDENTIAL", "OTHER"]:
        return "RESIDENTIAL" if self.to_crm_counterparty_type() == "INDIVIDUAL" else "OTHER"


AI_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "create_crm_lead",
            "description": (
                "Создаёт контрагента, объект обработки и сделку (лид) в начальной стадии "
                "воронки CRM для ТОО «AG DISINFECTION SERVICES» после сбора всех обязательных "
                "данных клиента."
            ),
            "parameters": LeadIntakeInput.model_json_schema(),
        },
    }
]


async def _generate_unique_placeholder_bin(db: AsyncSession) -> str:
    for _ in range(25):
        candidate = f"99{secrets.randbelow(10**10):010d}"
        exists = await db.execute(
            select(Counterparty.id).where(
                Counterparty.bin_iin == candidate,
                Counterparty.deleted_at.is_(None),
            )
        )
        if exists.scalar_one_or_none() is None:
            return candidate
    raise RuntimeError("Failed to generate unique placeholder BIN/IIN")


async def _resolve_actor_and_managers(
    db: AsyncSession, actor: User | None
) -> tuple[User, list[User]]:
    res = await db.execute(
        select(User).where(User.is_active.is_(True), User.deleted_at.is_(None))
    )
    users = list(res.scalars().all())
    managers = [u for u in users if "MANAGER" in u.get_role_codes()]
    notify_targets = managers or [
        u
        for u in users
        if "ADMIN" in u.get_role_codes() or "DIRECTOR" in u.get_role_codes()
    ]
    resolved_actor = actor or (
        managers[0]
        if managers
        else (notify_targets[0] if notify_targets else (users[0] if users else None))
    )
    if resolved_actor is None:
        raise RuntimeError("No active CRM user available to assign AI lead")
    return resolved_actor, notify_targets


async def create_crm_lead(
    db: AsyncSession,
    *,
    lead: LeadIntakeInput,
    session_id: str,
    actor: User | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    resolved_actor, notify_targets = await _resolve_actor_and_managers(db, actor)

    cp: Counterparty | None = None
    if lead.bin_iin:
        res = await db.execute(
            select(Counterparty).where(
                Counterparty.bin_iin == lead.bin_iin,
                Counterparty.deleted_at.is_(None),
            )
        )
        cp = res.scalar_one_or_none()
    if cp is None and actor is not None:
        res_phone = await db.execute(
            select(Counterparty).where(
                Counterparty.phone == lead.phone,
                Counterparty.deleted_at.is_(None),
            )
        )
        cp = res_phone.scalars().first()

    if cp is None:
        bin_value = lead.bin_iin or await _generate_unique_placeholder_bin(db)
        cp = await create_counterparty(
            db,
            data=CounterpartyCreate(
                type=lead.to_crm_counterparty_type(),
                name=lead.name,
                bin_iin=bin_value,
                phone=lead.phone,
                actual_address=lead.address,
                notes="Создан автоматически через AI-агента (ai_agent)",
            ),
            actor=resolved_actor,
            request=request,
        )

    obj = await create_object(
        db,
        data=TreatmentObjectCreate(
            counterparty_id=cp.id,
            name=f"Объект — {lead.name}"[:255],
            address=lead.address,
            object_type=lead.to_object_type(),
            area_sqm=lead.area_sqm,
            service_types=lead.to_crm_service_types(),
            frequency="ONE_TIME",
            notes=f"Заявка через AI-агента ({lead.service_type}), тел.: {lead.phone}",
        ),
        actor=resolved_actor,
    )

    assigned_manager_id = notify_targets[0].id if notify_targets else resolved_actor.id
    deal = await create_deal(
        db,
        data=DealCreate(
            title=f"Заявка ({lead.service_type}): {lead.name} — {lead.area_sqm} м²"[:300],
            counterparty_id=cp.id,
            manager_id=assigned_manager_id,
            budget_kzt=Decimal("0"),
            lead_source="ai_agent",
            object_ids=[obj.id],
        ),
        actor=resolved_actor,
        request=request,
    )

    notif_body = (
        f"Клиент: {lead.name} ({lead.client_type})\n"
        f"Телефон: {lead.phone}\n"
        f"Услуга: {lead.service_type}\n"
        f"Площадь: {lead.area_sqm} м²\n"
        f"Адрес: {lead.address}"
    )
    for mgr in notify_targets:
        await create_notification(
            db,
            user_id=mgr.id,
            category="AI_LEAD_CREATED",
            title=f"Новая заявка от AI-агента: {deal.deal_number}",
            body=notif_body,
            channel="BOTH",
            entity_type="deal",
            entity_id=deal.id,
            telegram_chat_id=mgr.telegram_chat_id,
        )

    await record_audit(
        db,
        action="AI_LEAD_CREATED",
        entity_type="deal",
        entity_id=deal.id,
        user_id=resolved_actor.id,
        actor_type="AI_AGENT",
        request=request,
        details={
            "source": "ai_agent",
            "session_id": session_id,
            "deal_number": deal.deal_number,
            "counterparty_id": str(cp.id),
            "object_id": str(obj.id),
            "client_name": lead.name,
            "client_type": lead.client_type,
            "phone": lead.phone,
            "service_type": lead.service_type,
            "area_sqm": str(lead.area_sqm),
            "address": lead.address,
        },
    )
    await db.commit()

    return {
        "ok": True,
        "deal_id": str(deal.id),
        "deal_number": deal.deal_number,
        "stage": deal.stage,
        "counterparty_id": str(cp.id),
        "object_id": str(obj.id),
        "notified_managers": len(notify_targets),
    }


async def execute_create_crm_lead(
    db: AsyncSession,
    *,
    raw_arguments: str | dict[str, Any],
    session_id: str,
    actor: User | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    if actor is not None:
        perms = set(actor.get_permission_codes())
        if not {"crm.counterparties.write", "crm.deals.write"}.issubset(perms):
            return {
                "ok": False,
                "error": "Нет прав доступа для создания заявок в CRM (RBAC).",
                "validation_errors": [],
            }
    if isinstance(raw_arguments, str):
        try:
            parsed_args = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            return {
                "ok": False,
                "error": f"Некорректный JSON аргументов инструмента: {exc}",
                "validation_errors": [],
            }
    elif isinstance(raw_arguments, dict):
        parsed_args = raw_arguments
    else:
        return {
            "ok": False,
            "error": "Аргументы инструмента должны быть JSON-объектом.",
            "validation_errors": [],
        }

    try:
        lead = LeadIntakeInput.model_validate(parsed_args)
    except ValidationError as exc:
        errors = [
            {
                "field": ".".join(str(p) for p in err["loc"]),
                "message": err["msg"],
            }
            for err in exc.errors()
        ]
        summary = "; ".join(f"{item['field']}: {item['message']}" for item in errors)
        return {
            "ok": False,
            "error": f"Ошибка валидации данных заявки: {summary}. Уточни эти поля у клиента.",
            "validation_errors": errors,
        }

    try:
        return await create_crm_lead(
            db,
            lead=lead,
            session_id=session_id,
            actor=actor,
            request=request,
        )
    except Exception as exc:
        await db.rollback()
        return {
            "ok": False,
            "error": f"Не удалось сохранить заявку в CRM: {type(exc).__name__}",
            "validation_errors": [],
        }


class ExpiringContractsInput(BaseModel):
    days: int = Field(
        default=30,
        ge=1,
        le=365,
        description="Горизонт в днях для поиска истекающих договоров и документов",
    )


class EmptyToolInput(BaseModel):
    pass


ASSISTANT_TOOL_PERMISSIONS: dict[str, set[str]] = {
    "get_expiring_contracts": {"documents.read"},
    "get_overdue_receivables": {"billing.read"},
    "get_warehouse_low_stock": {"warehouse.read"},
}

ASSISTANT_TOOL_SPECS: dict[str, dict[str, Any]] = {
    "get_expiring_contracts": {
        "type": "function",
        "function": {
            "name": "get_expiring_contracts",
            "description": (
                "Возвращает список действующих договоров/документов, срок действия которых "
                "истекает в ближайшие N дней (по умолчанию 30), включая контрагента и остаток дней."
            ),
            "parameters": ExpiringContractsInput.model_json_schema(),
        },
    },
    "get_overdue_receivables": {
        "type": "function",
        "function": {
            "name": "get_overdue_receivables",
            "description": (
                "Возвращает просроченную дебиторскую задолженность: счета к оплате с истёкшим "
                "сроком, суммы долга, контрагентов и общую непогашенную дебиторку."
            ),
            "parameters": EmptyToolInput.model_json_schema(),
        },
    },
    "get_warehouse_low_stock": {
        "type": "function",
        "function": {
            "name": "get_warehouse_low_stock",
            "description": (
                "Возвращает препараты/ТМЦ со склада ниже минимального остатка и партии "
                "с просроченным или истекающим (<=60 дней) сроком годности по FEFO."
            ),
            "parameters": EmptyToolInput.model_json_schema(),
        },
    },
}


def user_can_use_assistant_tool(user: User, tool_name: str) -> bool:
    required_any = ASSISTANT_TOOL_PERMISSIONS.get(tool_name)
    if not required_any:
        return False
    return bool(set(user.get_permission_codes()) & required_any)


def get_assistant_tools_for_user(user: User) -> list[dict[str, Any]]:
    return [
        spec
        for name, spec in ASSISTANT_TOOL_SPECS.items()
        if user_can_use_assistant_tool(user, name)
    ]


async def _load_counterparty_names(
    db: AsyncSession, cp_ids: list[Any]
) -> dict[Any, str]:
    unique_ids = [cid for cid in set(cp_ids) if cid is not None]
    if not unique_ids:
        return {}
    rows = (
        await db.execute(select(Counterparty.id, Counterparty.name).where(Counterparty.id.in_(unique_ids)))
    ).all()
    return {row[0]: row[1] for row in rows}


async def get_expiring_contracts(
    db: AsyncSession,
    *,
    days: int = 30,
    include_counterparty: bool = True,
    include_hr_orders: bool = False,
) -> dict[str, Any]:
    today = date.today()
    horizon = today + timedelta(days=days)
    stmt = (
        select(Document)
        .where(
            Document.deleted_at.is_(None),
            Document.status.notin_(["DRAFT", "CANCELLED", "EXPIRED", "REJECTED"]),
            Document.valid_until.is_not(None),
            Document.valid_until >= today,
            Document.valid_until <= horizon,
        )
        .order_by(Document.valid_until.asc())
        .limit(50)
    )
    if not include_hr_orders:
        stmt = stmt.where(Document.doc_type != "HR_ORDER")
    docs = (await db.execute(stmt)).scalars().all()

    cp_names = (
        await _load_counterparty_names(db, [d.counterparty_id for d in docs])
        if include_counterparty
        else {}
    )
    items = []
    expiring_14d_count = 0
    for d in docs:
        days_left = (d.valid_until - today).days if d.valid_until else None
        if days_left is not None and days_left <= 14:
            expiring_14d_count += 1
        items.append(
            {
                "id": str(d.id),
                "doc_number": d.doc_number,
                "doc_type": d.doc_type,
                "title": d.title,
                "status": d.status,
                "counterparty_name": (
                    cp_names.get(d.counterparty_id)
                    if include_counterparty and d.counterparty_id
                    else None
                ),
                "valid_until": d.valid_until.isoformat() if d.valid_until else None,
                "days_left": days_left,
                "amount_kzt": str(d.amount_kzt) if d.amount_kzt is not None else None,
            }
        )

    return {
        "ok": True,
        "days": days,
        "count": len(items),
        "expiring_14d_count": expiring_14d_count,
        "items": items,
    }


async def get_overdue_receivables(
    db: AsyncSession, *, include_counterparty: bool = True
) -> dict[str, Any]:
    today = date.today()
    open_statuses = ["UNPAID", "PARTIALLY_PAID", "OVERDUE"]
    all_open_invoices = (
        await db.execute(
            select(Invoice)
            .where(Invoice.payment_status.in_(open_statuses))
            .order_by(Invoice.due_date.asc())
        )
    ).scalars().all()

    all_unpaid_total = Decimal("0.00")
    overdue_invoices: list[Invoice] = []
    overdue_total = Decimal("0.00")

    for inv in all_open_invoices:
        balance = max(Decimal("0.00"), Decimal(inv.amount_kzt) - Decimal(inv.paid_amount_kzt))
        all_unpaid_total += balance
        if inv.due_date < today:
            overdue_invoices.append(inv)
            overdue_total += balance

    limited_overdue = overdue_invoices[:50]
    cp_names = (
        await _load_counterparty_names(db, [i.counterparty_id for i in limited_overdue])
        if include_counterparty
        else {}
    )
    items = [
        {
            "id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "counterparty_name": cp_names.get(inv.counterparty_id) if include_counterparty else None,
            "due_date": inv.due_date.isoformat(),
            "days_overdue": (today - inv.due_date).days,
            "amount_kzt": str(inv.amount_kzt),
            "paid_amount_kzt": str(inv.paid_amount_kzt),
            "debt_kzt": str(
                max(Decimal("0.00"), Decimal(inv.amount_kzt) - Decimal(inv.paid_amount_kzt))
            ),
            "payment_status": inv.payment_status,
        }
        for inv in limited_overdue
    ]

    return {
        "ok": True,
        "overdue_count": len(overdue_invoices),
        "overdue_total_kzt": str(overdue_total),
        "all_unpaid_total_kzt": str(all_unpaid_total),
        "items": items,
    }


async def get_warehouse_low_stock(db: AsyncSession) -> dict[str, Any]:
    today = date.today()
    noms = (
        await db.execute(
            select(Nomenclature)
            .where(Nomenclature.is_active.is_(True))
            .order_by(Nomenclature.name.asc())
        )
    ).scalars().all()
    batches = (
        await db.execute(
            select(WarehouseBatch)
            .where(WarehouseBatch.current_qty_base > 0)
            .order_by(
                WarehouseBatch.expiry_date.asc().nulls_last(),
                WarehouseBatch.received_at.asc(),
            )
        )
    ).scalars().all()

    nom_map = {n.id: n for n in noms}
    valid_qty_by_nom: dict[Any, Decimal] = {n.id: Decimal("0") for n in noms}
    fefo_expiring_batches: list[dict[str, Any]] = []

    for b in batches:
        qty = Decimal(b.current_qty_base)
        if b.expiry_date is None or b.expiry_date >= today:
            valid_qty_by_nom[b.nomenclature_id] = (
                valid_qty_by_nom.get(b.nomenclature_id, Decimal("0")) + qty
            )
        traffic = _expiry_traffic_light(b.expiry_date)
        if traffic in {"EXPIRED", "CRITICAL_30D", "WARNING_60D"}:
            nom = nom_map.get(b.nomenclature_id)
            fefo_expiring_batches.append(
                {
                    "batch_id": str(b.id),
                    "batch_number": b.batch_number,
                    "nomenclature_name": nom.name if nom else str(b.nomenclature_id),
                    "sku": nom.sku if nom else None,
                    "qty_base": str(qty),
                    "base_unit": nom.base_unit if nom else "",
                    "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
                    "expiry_status": traffic,
                }
            )

    low_stock_items = []
    for n in noms:
        min_stock = Decimal(n.min_stock_base)
        available = valid_qty_by_nom.get(n.id, Decimal("0"))
        if min_stock > 0 and available < min_stock:
            low_stock_items.append(
                {
                    "nomenclature_id": str(n.id),
                    "sku": n.sku,
                    "name": n.name,
                    "available_qty_base": str(available),
                    "min_stock_base": str(min_stock),
                    "base_unit": n.base_unit,
                }
            )

    return {
        "ok": True,
        "low_stock_count": len(low_stock_items),
        "fefo_alert_batches_count": len(fefo_expiring_batches),
        "low_stock_items": low_stock_items[:30],
        "fefo_expiring_batches": fefo_expiring_batches[:30],
    }


async def execute_assistant_tool(
    db: AsyncSession,
    *,
    user: User,
    tool_name: str,
    raw_arguments: str | dict[str, Any],
) -> dict[str, Any]:
    if not user_can_use_assistant_tool(user, tool_name):
        return {
            "ok": False,
            "error": "Нет прав доступа к данному модулю CRM (RBAC).",
        }

    if isinstance(raw_arguments, str):
        raw_str = raw_arguments.strip() or "{}"
        try:
            parsed_args = json.loads(raw_str)
        except json.JSONDecodeError as exc:
            return {"ok": False, "error": f"Некорректный JSON аргументов: {exc}"}
    elif isinstance(raw_arguments, dict):
        parsed_args = raw_arguments
    else:
        parsed_args = {}

    user_perms = set(user.get_permission_codes())
    include_cp = "crm.counterparties.read" in user_perms

    if tool_name == "get_expiring_contracts":
        try:
            validated = ExpiringContractsInput.model_validate(parsed_args)
        except ValidationError as exc:
            return {"ok": False, "error": f"Некорректный параметр days: {exc}"}
        return await get_expiring_contracts(
            db,
            days=validated.days,
            include_counterparty=include_cp,
            include_hr_orders="hr.read" in user_perms,
        )
    if tool_name == "get_overdue_receivables":
        return await get_overdue_receivables(db, include_counterparty=include_cp)
    if tool_name == "get_warehouse_low_stock":
        return await get_warehouse_low_stock(db)

    return {"ok": False, "error": f"Неизвестный инструмент: {tool_name}"}
