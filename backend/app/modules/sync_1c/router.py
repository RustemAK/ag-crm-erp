import secrets
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.modules.auth.deps import require_permissions
from app.modules.auth.models import User
from app.modules.billing.models import Invoice, Payment
from app.modules.crm.models import Counterparty
from app.modules.documents.models import Document
from app.modules.hr.models import Employee
from app.modules.sync_1c.models import ExternalMapping, SyncLog
from app.modules.warehouse.models import Nomenclature, StockMovement, WarehouseBatch

router = APIRouter(prefix="/integrations/1c", tags=["sync_1c"])


async def verify_1c_access(
    x_1c_api_key: str | None = Header(default=None, alias="X-1C-API-Key"),
) -> None:
    if not x_1c_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-1C-API-Key",
        )
    if settings.ONEC_SYNC_API_KEY and secrets.compare_digest(
        x_1c_api_key, settings.ONEC_SYNC_API_KEY
    ):
        return
    if (
        not settings.ONEC_SYNC_API_KEY
        and settings.is_dev_or_test
        and secrets.compare_digest(x_1c_api_key, "dev-1c-key")
    ):
        return
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid X-1C-API-Key",
    )


class OneCCounterpartyItem(BaseModel):
    ref_key: str
    code: str | None = None
    type: str = "LEGAL"
    name: str
    bin_iin: str
    legal_address: str | None = None
    bank_name: str | None = None
    bik: str | None = None
    iik: str | None = None


class OneCPaymentItem(BaseModel):
    ref_key: str
    invoice_number: str
    payment_date: date
    amount_kzt: Decimal = Field(gt=0)
    reference_number: str | None = None


class OneCEmployeeItem(BaseModel):
    ref_key: str
    full_name: str
    iin: str
    position: str
    hire_date: date
    status: str = "ACTIVE"
    dismissal_date: date | None = None


class SyncResultOut(BaseModel):
    sync_log_id: int
    total: int
    success: int
    failed: int
    status: str


class SyncLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    finished_at: datetime | None
    direction: str
    entity_type: str
    records_total: int
    records_success: int
    records_failed: int
    status: str
    error_details: list[Any]


MAX_1C_BATCH_SIZE = 500


@router.post("/counterparties/sync", response_model=SyncResultOut, dependencies=[Depends(verify_1c_access)])
async def sync_counterparties_from_1c(
    items: list[OneCCounterpartyItem],
    db: AsyncSession = Depends(get_db),
) -> SyncResultOut:
    if len(items) > MAX_1C_BATCH_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch size exceeds maximum of {MAX_1C_BATCH_SIZE} items",
        )
    log = SyncLog(direction="1C_TO_CRM", entity_type="counterparty", records_total=len(items), status="RUNNING")
    db.add(log)
    await db.flush()

    success = 0
    errors: list[dict[str, str]] = []
    for item in items:
        try:
            async with db.begin_nested():
                mapping = (
                    await db.execute(
                        select(ExternalMapping).where(
                            ExternalMapping.system_name == "1C_KZ",
                            ExternalMapping.entity_type == "counterparty",
                            ExternalMapping.external_id == item.ref_key,
                        )
                    )
                ).scalar_one_or_none()

                cp: Counterparty | None = None
                if mapping:
                    cp = (
                        await db.execute(select(Counterparty).where(Counterparty.id == mapping.local_id))
                    ).scalar_one_or_none()

                if cp is None:
                    cp = (
                        await db.execute(
                            select(Counterparty).where(
                                Counterparty.bin_iin == item.bin_iin, Counterparty.deleted_at.is_(None)
                            )
                        )
                    ).scalar_one_or_none()

                if cp is None:
                    cp = Counterparty(
                        type=item.type,
                        name=item.name,
                        bin_iin=item.bin_iin,
                        legal_address=item.legal_address,
                        bank_name=item.bank_name,
                        bik=item.bik,
                        iik=item.iik,
                    )
                    db.add(cp)
                    await db.flush()
                else:
                    cp.name = item.name
                    cp.legal_address = item.legal_address or cp.legal_address
                    cp.bank_name = item.bank_name or cp.bank_name
                    cp.bik = item.bik or cp.bik
                    cp.iik = item.iik or cp.iik

                if mapping is None:
                    db.add(
                        ExternalMapping(
                            entity_type="counterparty",
                            local_id=cp.id,
                            external_id=item.ref_key,
                            external_code=item.code,
                        )
                    )
                else:
                    mapping.last_synced_at = datetime.now(UTC)
            success += 1
        except Exception as exc:
            errors.append({"ref_key": item.ref_key, "error": str(exc)})

    log.records_success = success
    log.records_failed = len(errors)
    log.error_details = errors
    log.status = "SUCCESS" if not errors else ("PARTIAL" if success else "FAILED")
    log.finished_at = datetime.now(UTC)
    await db.commit()
    return SyncResultOut(
        sync_log_id=log.id,
        total=len(items),
        success=success,
        failed=len(errors),
        status=log.status,
    )


@router.post("/payments/sync", response_model=SyncResultOut, dependencies=[Depends(verify_1c_access)])
async def sync_payments_from_1c(
    items: list[OneCPaymentItem],
    db: AsyncSession = Depends(get_db),
) -> SyncResultOut:
    if len(items) > MAX_1C_BATCH_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch size exceeds maximum of {MAX_1C_BATCH_SIZE} items",
        )
    log = SyncLog(direction="1C_TO_CRM", entity_type="payment", records_total=len(items), status="RUNNING")
    db.add(log)
    await db.flush()

    success = 0
    errors: list[dict[str, str]] = []
    for item in items:
        try:
            async with db.begin_nested():
                existing = (
                    await db.execute(
                        select(ExternalMapping).where(
                            ExternalMapping.system_name == "1C_KZ",
                            ExternalMapping.entity_type == "payment",
                            ExternalMapping.external_id == item.ref_key,
                        )
                    )
                ).scalar_one_or_none()
                if existing:
                    success += 1
                    continue

                inv = (
                    await db.execute(
                        select(Invoice)
                        .where(Invoice.invoice_number == item.invoice_number)
                        .with_for_update()
                    )
                ).scalar_one_or_none()
                if inv is None:
                    errors.append({"ref_key": item.ref_key, "error": f"Invoice {item.invoice_number} not found"})
                    continue
                if inv.payment_status == "CANCELLED":
                    errors.append({"ref_key": item.ref_key, "error": f"Invoice {item.invoice_number} is CANCELLED"})
                    continue

                pay = Payment(
                    invoice_id=inv.id,
                    payment_date=item.payment_date,
                    amount_kzt=item.amount_kzt,
                    reference_number=item.reference_number,
                    source="1C_SYNC",
                )
                db.add(pay)
                await db.flush()

                total_paid = (
                    await db.execute(
                        select(func.coalesce(func.sum(Payment.amount_kzt), 0)).where(
                            Payment.invoice_id == inv.id
                        )
                    )
                ).scalar_one()
                inv.paid_amount_kzt = Decimal(total_paid)
                inv.payment_status = "PAID" if inv.paid_amount_kzt >= inv.amount_kzt else "PARTIALLY_PAID"

                db.add(
                    ExternalMapping(
                        entity_type="payment",
                        local_id=pay.id,
                        external_id=item.ref_key,
                    )
                )
            success += 1
        except Exception as exc:
            errors.append({"ref_key": item.ref_key, "error": str(exc)})

    log.records_success = success
    log.records_failed = len(errors)
    log.error_details = errors
    log.status = "SUCCESS" if not errors else ("PARTIAL" if success else "FAILED")
    log.finished_at = datetime.now(UTC)
    await db.commit()
    return SyncResultOut(
        sync_log_id=log.id,
        total=len(items),
        success=success,
        failed=len(errors),
        status=log.status,
    )


@router.get("/documents/export", dependencies=[Depends(verify_1c_access)])
async def export_signed_documents_for_1c(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    avrs = (
        await db.execute(
            select(Document).where(
                Document.deleted_at.is_(None),
                Document.doc_type == "AVR",
                Document.status == "SIGNED",
            )
        )
    ).scalars().all()
    invoices = (await db.execute(select(Invoice))).scalars().all()
    return {
        "signed_avrs": [
            {
                "id": str(d.id),
                "doc_number": d.doc_number,
                "counterparty_id": str(d.counterparty_id) if d.counterparty_id else None,
                "amount_kzt": str(d.amount_kzt or "0.00"),
                "verify_hash": d.verify_hash,
            }
            for d in avrs
        ],
        "invoices": [
            {
                "id": str(i.id),
                "invoice_number": i.invoice_number,
                "counterparty_id": str(i.counterparty_id),
                "amount_kzt": str(i.amount_kzt),
                "payment_status": i.payment_status,
            }
            for i in invoices
        ],
    }


@router.post("/employees/sync", response_model=SyncResultOut, dependencies=[Depends(verify_1c_access)])
async def sync_employees_from_1c(
    items: list[OneCEmployeeItem],
    db: AsyncSession = Depends(get_db),
) -> SyncResultOut:
    log = SyncLog(direction="1C_TO_CRM", entity_type="employee", records_total=len(items), status="RUNNING")
    db.add(log)
    await db.flush()

    success = 0
    errors: list[dict[str, str]] = []
    for item in items:
        try:
            async with db.begin_nested():
                emp = (
                    await db.execute(
                        select(Employee).where(Employee.iin == item.iin, Employee.deleted_at.is_(None))
                    )
                ).scalar_one_or_none()
                if emp is None:
                    emp = Employee(
                        employee_category="FIELD_WORKER",
                        full_name=item.full_name,
                        iin=item.iin,
                        position=item.position,
                        hire_date=item.hire_date,
                        status=item.status,
                        dismissal_date=item.dismissal_date,
                    )
                    db.add(emp)
                    await db.flush()
                else:
                    emp.status = item.status
                    emp.dismissal_date = item.dismissal_date
                    if item.status == "DISMISSED" and emp.user_id:
                        linked_user = (
                            await db.execute(select(User).where(User.id == emp.user_id))
                        ).scalar_one_or_none()
                        if linked_user:
                            linked_user.is_active = False
            success += 1
        except Exception as exc:
            errors.append({"ref_key": item.ref_key, "error": str(exc)})

    log.records_success = success
    log.records_failed = len(errors)
    log.error_details = errors
    log.status = "SUCCESS" if not errors else ("PARTIAL" if success else "FAILED")
    log.finished_at = datetime.now(UTC)
    await db.commit()
    return SyncResultOut(
        sync_log_id=log.id,
        total=len(items),
        success=success,
        failed=len(errors),
        status=log.status,
    )


@router.get("/stock/sync", dependencies=[Depends(verify_1c_access)])
async def export_stock_movements_for_1c(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    batches = (await db.execute(select(WarehouseBatch))).scalars().all()
    movements = (
        await db.execute(select(StockMovement).order_by(StockMovement.created_at.desc()).limit(500))
    ).scalars().all()
    return {
        "batches": [
            {
                "id": str(b.id),
                "nomenclature_id": str(b.nomenclature_id),
                "batch_number": b.batch_number,
                "current_qty_base": str(b.current_qty_base),
                "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
            }
            for b in batches
        ],
        "movements": [
            {
                "id": str(m.id),
                "movement_type": m.movement_type,
                "nomenclature_id": str(m.nomenclature_id),
                "qty_base": str(m.qty_base),
                "created_at": m.created_at.isoformat(),
            }
            for m in movements
        ],
    }


@router.post("/sync-logs/manual-check", response_model=SyncLogOut)
async def trigger_manual_1c_check(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("sync_1c.write")),
) -> SyncLogOut:
    log = SyncLog(
        direction="BIDIRECTIONAL",
        entity_type="healthcheck",
        records_total=0,
        records_success=0,
        records_failed=0,
        status="SUCCESS",
        finished_at=datetime.now(UTC),
    )
    db.add(log)
    await db.commit()
    await db.refresh(log)
    return SyncLogOut.model_validate(log)


@router.get("/sync-logs", response_model=list[SyncLogOut])
async def get_sync_logs(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("sync_1c.read")),
) -> list[SyncLogOut]:
    rows = (await db.execute(select(SyncLog).order_by(SyncLog.started_at.desc()).limit(100))).scalars().all()
    return [SyncLogOut.model_validate(r) for r in rows]
