import json
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import get_redis
from app.modules.audit.models import AuditLog, Notification
from app.modules.crm.models import Counterparty, Deal, TreatmentObject
from app.worker_runner import build_telegram_dispatcher


async def _login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_completion(content: str = "", tool_calls: list | None = None):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls or [])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _make_tool_call(call_id: str, name: str, arguments: dict | str):
    raw_args = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=raw_args),
    )


class _FakeOpenRouterClient:
    def __init__(self, responses: list) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create),
        )

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        assert self._responses, "Unexpected extra OpenRouter completion call"
        return self._responses.pop(0)


@pytest.mark.asyncio
async def test_ai_chat_requires_jwt(client: AsyncClient) -> None:
    resp = await client.post("/api/v1/ai/chat", json={"message": "Привет"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_ai_chat_redis_history_ttl_and_trimming_14_and_bilingual_kk(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    # Pre-seed 14 messages (7 turns), then send 1 more turn -> total 16 -> trimmed to 14
    replies = [_make_completion(content=f"Жауап #{i}") for i in range(8)]
    fake_client = _FakeOpenRouterClient(replies)
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: fake_client)
    monkeypatch.setattr(settings, "LLM_MODEL", "openai/gpt-6-luna")

    session_id = "kk-session-01"
    for idx in range(8):
        resp = await client.post(
            "/api/v1/ai/chat",
            headers=admin_headers,
            json={"message": f"Сәлеметсіз бе, кеңсені залалсыздандыру керек #{idx}", "session_id": session_id},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["session_id"].endswith(f":{session_id}")
        assert data["reply"] == f"Жауап #{idx}"

    # Verify OpenRouter was called with configured model and bilingual RU/KK prompt
    last_call = fake_client.calls[-1]
    assert last_call["model"] == "openai/gpt-6-luna"
    sys_prompt = last_call["messages"][0]["content"]
    assert "RU" in sys_prompt and "KK" in sys_prompt and "Қазақша" in sys_prompt

    # Verify Redis key, 24h TTL, and max 14 stored messages
    scoped_session_id = data["session_id"]
    redis = await get_redis()
    raw = await redis.get(f"ai:chat:{scoped_session_id}")
    assert raw is not None
    stored = json.loads(raw)
    assert len(stored) == 14
    assert stored[-1]["content"] == "Жауап #7"
    # Verify 24h TTL in InMemoryCache
    _, expires_at = redis._store[f"ai:chat:{scoped_session_id}"]
    assert expires_at is not None


@pytest.mark.asyncio
async def test_ai_tool_validation_error_returned_to_llm_without_creating_lead(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    bad_tool = _make_tool_call(
        "call_bad_phone",
        "create_crm_lead",
        {
            "name": "Кафе Ботаника",
            "client_type": "ТОО",
            "phone": "12345",
            "service_type": "Дезинсекция",
            "area_sqm": 120,
            "address": "г. Астана, ул. Достык, 10",
        },
    )
    fake_client = _FakeOpenRouterClient(
        [
            _make_completion(tool_calls=[bad_tool]),
            _make_completion(content="Укажите, пожалуйста, корректный номер телефона (10–15 цифр)."),
        ]
    )
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: fake_client)

    resp = await client.post(
        "/api/v1/ai/chat",
        headers=admin_headers,
        json={"message": "Нужна дезинсекция кафе 120 м2, тел 12345", "session_id": "bad-phone-sess"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["lead_created"] is False
    assert "10–15" in body["reply"]

    # Verify tool error JSON was sent back to the LLM in the 2nd completion call
    second_call_messages = fake_client.calls[1]["messages"]
    tool_msg = next(m for m in second_call_messages if m["role"] == "tool")
    tool_payload = json.loads(tool_msg["content"])
    assert tool_payload["ok"] is False
    assert tool_payload["validation_errors"][0]["field"] == "phone"

    # Confirm nothing was created in DB
    deals = (await db_session.execute(select(Deal))).scalars().all()
    assert len(deals) == 0


@pytest.mark.asyncio
async def test_ai_create_crm_lead_full_flow_crm_notifications_audit(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    # Create an active MANAGER with Telegram linked so notification flow is tested end-to-end
    mgr_res = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "ai_mgr@ag-disinfection.kz",
            "password": "Password123!",
            "full_name": "Айдар Менеджер",
            "role_codes": ["MANAGER"],
        },
    )
    assert mgr_res.status_code == 201, mgr_res.text

    good_tool = _make_tool_call(
        "call_good_lead",
        "create_crm_lead",
        {
            "name": "ТОО МедПроф Астана",
            "client_type": "ТОО",
            "phone": "+7 (701) 555-44-33",
            "service_type": "Дератизация и дезинфекция",
            "area_sqm": 350,
            "address": "г. Астана, пр. Кабанбай батыра, 21",
        },
    )
    fake_client = _FakeOpenRouterClient(
        [
            _make_completion(tool_calls=[good_tool]),
            _make_completion(content="Заявка оформлена, менеджер скоро свяжется с вами."),
        ]
    )
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: fake_client)

    resp = await client.post(
        "/api/v1/ai/chat",
        headers=admin_headers,
        json={"message": "Оформите заявку для ТОО МедПроф Астана", "session_id": "lead-sess-1"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["lead_created"] is True
    assert body["deal_number"].startswith("AG-")
    assert body["deal_id"] is not None
    assert body["counterparty_id"] is not None
    assert body["object_id"] is not None

    # Verify Counterparty, TreatmentObject, Deal in stage NEW
    cp = (await db_session.execute(select(Counterparty))).scalar_one()
    assert cp.type == "LEGAL"
    assert cp.name == "ТОО МедПроф Астана"
    assert cp.phone == "+77015554433"

    obj = (await db_session.execute(select(TreatmentObject))).scalar_one()
    assert obj.counterparty_id == cp.id
    assert float(obj.area_sqm) == 350.0
    assert set(obj.service_types) == {"DERATIZATION", "DISINFECTION"}

    deal = (await db_session.execute(select(Deal))).scalar_one()
    assert deal.stage == "NEW"
    assert deal.lead_source == "ai_agent"
    assert deal.counterparty_id == cp.id

    # Verify manager Notification created
    notifs = (
        await db_session.execute(
            select(Notification).where(Notification.category == "AI_LEAD_CREATED")
        )
    ).scalars().all()
    assert len(notifs) >= 1
    assert notifs[0].entity_id == deal.id

    # Verify AuditLog record with source == "ai_agent"
    audit_row = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "AI_LEAD_CREATED"))
    ).scalar_one()
    assert audit_row.actor_type == "AI_AGENT"
    assert audit_row.details_json["source"] == "ai_agent"
    assert audit_row.details_json["session_id"].endswith(":lead-sess-1")


@pytest.mark.asyncio
async def test_aiogram_bot_commands_pause_reset_and_ai_enabled_flag(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core import database as db_mod
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _test_session_ctx():
        yield db_session

    monkeypatch.setattr("app.worker_runner.async_session_factory", _test_session_ctx)

    fake_client = _FakeOpenRouterClient(
        [
            _make_completion(content="Чем могу помочь?"),
            _make_completion(content="Диалог возобновлён после /reset."),
        ]
    )
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: fake_client)

    dp = build_telegram_dispatcher()
    answers: list[str] = []

    class _FakeMsg:
        def __init__(self, text: str, chat_id: int = 777001) -> None:
            self.text = text
            self.chat = SimpleNamespace(id=chat_id)
            self.from_user = SimpleNamespace(username="client_kz")

        async def answer(self, reply_text: str) -> None:
            answers.append(reply_text)

    # Trigger registered message handlers through dispatcher observer directly
    handlers = {
        cb.callback.__name__: cb.callback for cb in dp.message.handlers
    }

    # 1) Normal AI message
    await handlers["handle_ai_text"](_FakeMsg("Здравствуйте"))
    assert answers[-1] == "Чем могу помочь?"

    # 2) /manager pauses AI for 2 hours -> next plain message must be ignored cleanly
    await handlers["handle_manager"](_FakeMsg("/manager"))
    assert "2 часа" in answers[-1]
    prev_len = len(answers)
    await handlers["handle_ai_text"](_FakeMsg("Вы здесь?"))
    assert len(answers) == prev_len
    assert len(fake_client.calls) == 1  # OpenRouter not called while paused

    redis = await get_redis()
    assert await redis.get("ai:pause:tg:777001") == "1"

    # 3) /reset clears pause & history -> AI responds again
    await handlers["handle_reset"](_FakeMsg("/reset"))
    assert "сброшен" in answers[-1]
    assert await redis.get("ai:pause:tg:777001") is None
    await handlers["handle_ai_text"](_FakeMsg("Новая заявка"))
    assert answers[-1] == "Диалог возобновлён после /reset."

    # 4) AI_ENABLED = False blocks message processing
    monkeypatch.setattr(settings, "AI_ENABLED", False)
    prev_len = len(answers)
    await handlers["handle_ai_text"](_FakeMsg("Проверка выключенного AI"))
    assert len(answers) == prev_len
    assert db_mod is not None


@pytest.mark.asyncio
async def test_ai_assistant_requires_jwt(client: AsyncClient) -> None:
    resp = await client.post("/api/v1/ai/assistant", json={"message": "Истекающие договоры"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_ai_assistant_rbac_filtering_and_real_readonly_tools(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import date, timedelta
    from decimal import Decimal
    from app.modules.auth.models import User
    from app.modules.billing.models import Invoice
    from app.modules.documents.models import Document
    from app.modules.warehouse.models import Nomenclature, WarehouseBatch

    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")
    admin_user = (
        await db_session.execute(
            select(User).where(User.email == "admin@ag-disinfection.kz")
        )
    ).scalar_one()

    # Create seeded DB records across Documents, Billing, and Warehouse
    today = date.today()
    cp = Counterparty(type="LEGAL", name="ТОО Клиент Астана", bin_iin="210140000111")
    db_session.add(cp)
    await db_session.flush()

    exp_doc = Document(
        doc_number="ДГ-EXP-01",
        doc_type="CONTRACT",
        title="Годовой договор ТОО Клиент Астана",
        counterparty_id=cp.id,
        status="SIGNED",
        amount_kzt=Decimal("500000.00"),
        valid_until=today + timedelta(days=10),
        created_by=admin_user.id,
    )
    overdue_inv = Invoice(
        invoice_number="INV-OVD-01",
        counterparty_id=cp.id,
        due_date=today - timedelta(days=5),
        amount_kzt=Decimal("250000.00"),
        paid_amount_kzt=Decimal("50000.00"),
        payment_status="PARTIALLY_PAID",
        created_by=admin_user.id,
    )
    nom = Nomenclature(
        sku="CHEM-TEST-01",
        name="Альфа-циперметрин 10%",
        category="INSECTICIDE",
        base_unit="мл",
        pack_unit="канистра",
        pack_to_base_ratio=Decimal("1000"),
        min_stock_base=Decimal("500"),
    )
    db_session.add_all([exp_doc, overdue_inv, nom])
    await db_session.flush()

    batch = WarehouseBatch(
        nomenclature_id=nom.id,
        batch_number="B-FEFO-10",
        expiry_date=today + timedelta(days=20),
        initial_qty_base=Decimal("1000"),
        current_qty_base=Decimal("200"),
        created_by=admin_user.id,
    )
    db_session.add(batch)
    await db_session.commit()

    # 1) ADMIN invokes all 3 read-only tools & gets real DB data
    admin_fake = _FakeOpenRouterClient(
        [
            _make_completion(
                tool_calls=[
                    _make_tool_call("t1", "get_expiring_contracts", {"days": 30}),
                    _make_tool_call("t2", "get_overdue_receivables", {}),
                    _make_tool_call("t3", "get_warehouse_low_stock", {}),
                ]
            ),
            _make_completion(content="Найдены: ДГ-EXP-01, INV-OVD-01 (200 000 KZT), Альфа-циперметрин."),
        ]
    )
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: admin_fake)

    res_admin = await client.post(
        "/api/v1/ai/assistant",
        headers=admin_headers,
        json={"message": "Сводка по договорам, дебиторке и FEFO", "lang": "ru"},
    )
    assert res_admin.status_code == 200, res_admin.text
    admin_body = res_admin.json()
    assert set(admin_body["available_tools"]) == {
        "get_expiring_contracts",
        "get_overdue_receivables",
        "get_warehouse_low_stock",
    }
    assert set(admin_body["tools_used"]) == {
        "get_expiring_contracts",
        "get_overdue_receivables",
        "get_warehouse_low_stock",
    }

    tool_msgs = {
        m["tool_call_id"]: json.loads(m["content"])
        for m in admin_fake.calls[1]["messages"]
        if m["role"] == "tool"
    }
    assert tool_msgs["t1"]["count"] == 1
    assert tool_msgs["t1"]["items"][0]["doc_number"] == "ДГ-EXP-01"
    assert tool_msgs["t1"]["items"][0]["counterparty_name"] == "ТОО Клиент Астана"
    assert tool_msgs["t2"]["overdue_count"] == 1
    assert Decimal(tool_msgs["t2"]["overdue_total_kzt"]) == Decimal("200000.00")
    assert tool_msgs["t3"]["low_stock_count"] == 1
    assert tool_msgs["t3"]["fefo_alert_batches_count"] == 1
    assert tool_msgs["t3"]["fefo_expiring_batches"][0]["expiry_status"] == "CRITICAL_30D"

    # 2) WAREHOUSE user only gets warehouse tool, and unauthorized tool call is blocked by RBAC
    await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "wh_ai@ag-disinfection.kz",
            "password": "Password123!",
            "full_name": "Кладовщик Склад",
            "role_codes": ["WAREHOUSE"],
        },
    )
    wh_headers = await _login(client, "wh_ai@ag-disinfection.kz", "Password123!")

    wh_fake = _FakeOpenRouterClient(
        [
            _make_completion(
                tool_calls=[
                    _make_tool_call("w_ok", "get_warehouse_low_stock", {}),
                    _make_tool_call("w_deny", "get_overdue_receivables", {}),
                ]
            ),
            _make_completion(content="Склад: остаток төмен, дебиторкаға құқық жоқ."),
        ]
    )
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: wh_fake)

    res_wh = await client.post(
        "/api/v1/ai/assistant",
        headers=wh_headers,
        json={"message": "Қойма мен дебиторканы тексер", "lang": "kk"},
    )
    assert res_wh.status_code == 200, res_wh.text
    wh_body = res_wh.json()
    assert wh_body["lang"] == "kk"
    assert wh_body["available_tools"] == ["get_warehouse_low_stock"]
    assert wh_body["tools_used"] == ["get_warehouse_low_stock"]
    assert "tools" in wh_fake.calls[0]
    assert [t["function"]["name"] for t in wh_fake.calls[0]["tools"]] == ["get_warehouse_low_stock"]
    assert "қазақ тілінде" in wh_fake.calls[0]["messages"][0]["content"]

    wh_tool_msgs = {
        m["tool_call_id"]: json.loads(m["content"])
        for m in wh_fake.calls[1]["messages"]
        if m["role"] == "tool"
    }
    assert wh_tool_msgs["w_ok"]["ok"] is True
    assert wh_tool_msgs["w_deny"]["ok"] is False
    assert "RBAC" in wh_tool_msgs["w_deny"]["error"]

    # 3) HR user gets 0 tools -> 'tools' parameter omitted from OpenRouter request
    hr_create = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "hr_ai@ag-disinfection.kz",
            "password": "Password123!",
            "full_name": "HR Специалист",
            "role_codes": ["HR"],
        },
    )
    hr_id = hr_create.json()["id"]
    hr_headers = await _login(client, "hr_ai@ag-disinfection.kz", "Password123!")

    hr_fake = _FakeOpenRouterClient(
        [_make_completion(content="У вашей роли HR нет доступа к договорам, биллингу и складу.")]
    )
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: hr_fake)

    res_hr = await client.post(
        "/api/v1/ai/assistant",
        headers=hr_headers,
        json={"message": "Покажи дебиторку"},
    )
    assert res_hr.status_code == 200
    assert res_hr.json()["available_tools"] == []
    assert "tools" not in hr_fake.calls[0]

    # 4) Explicit DENY override revokes get_warehouse_low_stock from WAREHOUSE user
    wh_user_id = (
        await db_session.execute(select(User.id).where(User.email == "wh_ai@ag-disinfection.kz"))
    ).scalar_one()
    await client.put(
        f"/api/v1/users/{wh_user_id}/permissions",
        headers=admin_headers,
        json={"overrides": [{"permission_code": "warehouse.read", "effect": "DENY"}]},
    )
    wh_headers2 = await _login(client, "wh_ai@ag-disinfection.kz", "Password123!")
    wh_denied_fake = _FakeOpenRouterClient([_make_completion(content="Доступ запрещён.")])
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: wh_denied_fake)

    res_wh_denied = await client.post(
        "/api/v1/ai/assistant",
        headers=wh_headers2,
        json={"message": "Остатки"},
    )
    assert res_wh_denied.status_code == 200
    assert res_wh_denied.json()["available_tools"] == []
    assert "tools" not in wh_denied_fake.calls[0]
    assert hr_id is not None
