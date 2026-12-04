from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.sequences import next_sequence_number
from app.modules.audit.service import record_audit
from app.modules.auth.deps import require_permissions
from app.modules.auth.models import User
from app.modules.billing.models import Invoice, Payment


class PaymentCreate(BaseModel):
    payment_date: date
    amount_kzt: Decimal = Field(gt=0)
    reference_number: str | None = Field(default=None, max_length=100)
    source: Literal["1C_SYNC", "MANUAL"] = "MANUAL"


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_id: UUID
    payment_date: date
    amount_kzt: Decimal
    reference_number: str | None
    source: str
    created_at: datetime


class InvoiceCreate(BaseModel):
    counterparty_id: UUID
    deal_id: UUID | None = None
    contract_doc_id: UUID | None = None
    avr_doc_id: UUID | None = None
    issue_date: date | None = None
    due_date: date
    amount_kzt: Decimal = Field(gt=0)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    invoice_number: str
    counterparty_id: UUID
    deal_id: UUID | None
    contract_doc_id: UUID | None
    avr_doc_id: UUID | None
    issue_date: date
    due_date: date
    amount_kzt: Decimal
    paid_amount_kzt: Decimal
    payment_status: str
    payments: list[PaymentOut] = []
    created_at: datetime


router = APIRouter(prefix="/invoices", tags=["billing"])


@router.get("", response_model=list[InvoiceOut])
async def list_invoices(
    payment_status: str | None = None,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("billing.read")),
) -> list[InvoiceOut]:
    stmt = select(Invoice).order_by(Invoice.created_at.desc())
    if payment_status:
        stmt = stmt.where(Invoice.payment_status == payment_status)
    rows = (await db.execute(stmt)).scalars().all()
    return [InvoiceOut.model_validate(r) for r in rows]


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def create_invoice(
    body: InvoiceCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("billing.write")),
) -> InvoiceOut:
    inv_number = await next_sequence_number(db, scope="invoice", prefix="INV")

    inv = Invoice(
        invoice_number=inv_number,
        counterparty_id=body.counterparty_id,
        deal_id=body.deal_id,
        contract_doc_id=body.contract_doc_id,
        avr_doc_id=body.avr_doc_id,
        issue_date=body.issue_date or date.today(),
        due_date=body.due_date,
        amount_kzt=body.amount_kzt,
        paid_amount_kzt=Decimal("0.00"),
        payment_status="UNPAID",
        created_by=actor.id,
    )
    db.add(inv)
    await db.flush()
    await record_audit(
        db,
        action="INVOICE_CREATE",
        entity_type="invoice",
        entity_id=inv.id,
        user_id=actor.id,
        request=request,
        details={"invoice_number": inv_number, "amount_kzt": str(body.amount_kzt)},
    )
    await db.commit()
    await db.refresh(inv)
    return InvoiceOut.model_validate(inv)


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("billing.read")),
) -> InvoiceOut:
    res = await db.execute(select(Invoice).where(Invoice.id == invoice_id))
    inv = res.scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if inv.payment_status == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot record payment for a CANCELLED invoice",
        )
    return InvoiceOut.model_validate(inv)


@router.post("/{invoice_id}/payments", response_model=InvoiceOut)
async def add_payment(
    invoice_id: UUID,
    body: PaymentCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("billing.write")),
) -> InvoiceOut:
    res = await db.execute(select(Invoice).where(Invoice.id == invoice_id))
    inv = res.scalar_one_or_none()
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    if inv.payment_status == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot record payment for a CANCELLED invoice",
        )

    pay = Payment(
        invoice_id=inv.id,
        payment_date=body.payment_date,
        amount_kzt=body.amount_kzt,
        reference_number=body.reference_number,
        source=body.source,
    )
    db.add(pay)
    await db.flush()

    total_paid = (
        await db.execute(
            select(func.coalesce(func.sum(Payment.amount_kzt), 0)).where(Payment.invoice_id == inv.id)
        )
    ).scalar_one()
    inv.paid_amount_kzt = Decimal(total_paid)
    if inv.paid_amount_kzt >= inv.amount_kzt:
        inv.payment_status = "PAID"
    elif inv.paid_amount_kzt > 0:
        inv.payment_status = "PARTIALLY_PAID"

    await record_audit(
        db,
        action="PAYMENT_RECORDED",
        entity_type="invoice",
        entity_id=inv.id,
        user_id=actor.id,
        request=request,
        details={"amount_kzt": str(body.amount_kzt), "payment_status": inv.payment_status},
    )
    await db.commit()
    db.expire(inv)
    res2 = await db.execute(select(Invoice).where(Invoice.id == invoice_id))
    return InvoiceOut.model_validate(res2.scalar_one())
