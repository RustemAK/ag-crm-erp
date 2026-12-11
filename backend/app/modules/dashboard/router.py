from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.modules.audit.models import Notification
from app.modules.auth.deps import require_any_permission
from app.modules.auth.models import User
from app.modules.billing.models import Invoice
from app.modules.crm.models import Deal
from app.modules.documents.models import Document
from app.modules.tasks.models import Task


class ExecutiveDashboardOut(BaseModel):
    deals_by_stage: dict[str, int]
    active_pipeline_budget_kzt: Decimal
    documents_in_approval: int
    documents_awaiting_sign: int
    expiring_contracts_30d: int
    expiring_contracts_14d: int
    overdue_tasks_count: int
    unpaid_invoices_kzt: Decimal
    overdue_invoices_count: int
    unread_notifications_count: int


router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/executive", response_model=ExecutiveDashboardOut)
async def get_executive_dashboard(
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(
        require_any_permission("dashboard.read", "dashboard.read_finance")
    ),
) -> ExecutiveDashboardOut:
    # Deals by stage
    deal_rows = (
        await db.execute(
            select(Deal.stage, func.count(), func.coalesce(func.sum(Deal.budget_kzt), 0))
            .where(Deal.deleted_at.is_(None))
            .group_by(Deal.stage)
        )
    ).all()
    deals_by_stage = {row[0]: int(row[1]) for row in deal_rows}
    active_budget = sum(
        (Decimal(row[2]) for row in deal_rows if row[0] not in {"ARCHIVED", "LOST"}),
        Decimal("0.00"),
    )

    docs_in_approval = (
        await db.execute(
            select(func.count())
            .select_from(Document)
            .where(Document.deleted_at.is_(None), Document.status == "IN_APPROVAL")
        )
    ).scalar_one()

    docs_awaiting_sign = (
        await db.execute(
            select(func.count())
            .select_from(Document)
            .where(
                Document.deleted_at.is_(None),
                Document.status.in_(["APPROVED_FOR_SIGN", "PARTIALLY_SIGNED"]),
            )
        )
    ).scalar_one()

    today = date.today()
    exp_30 = (
        await db.execute(
            select(func.count())
            .select_from(Document)
            .where(
                Document.deleted_at.is_(None),
                Document.doc_type == "CONTRACT",
                Document.status.notin_(["DRAFT", "CANCELLED", "EXPIRED", "REJECTED"]),
                Document.valid_until.is_not(None),
                Document.valid_until >= today,
                Document.valid_until <= today + timedelta(days=30),
            )
        )
    ).scalar_one()

    exp_14 = (
        await db.execute(
            select(func.count())
            .select_from(Document)
            .where(
                Document.deleted_at.is_(None),
                Document.doc_type == "CONTRACT",
                Document.status.notin_(["DRAFT", "CANCELLED", "EXPIRED", "REJECTED"]),
                Document.valid_until.is_not(None),
                Document.valid_until >= today,
                Document.valid_until <= today + timedelta(days=14),
            )
        )
    ).scalar_one()

    now = datetime.now(UTC)
    overdue_tasks = (
        await db.execute(
            select(func.count())
            .select_from(Task)
            .where(
                Task.deleted_at.is_(None),
                Task.status.in_(["TODO", "IN_PROGRESS"]),
                Task.due_at.is_not(None),
                Task.due_at < now,
            )
        )
    ).scalar_one()

    unpaid_sum = (
        await db.execute(
            select(func.coalesce(func.sum(Invoice.amount_kzt - Invoice.paid_amount_kzt), 0)).where(
                Invoice.payment_status.in_(["UNPAID", "PARTIALLY_PAID", "OVERDUE"])
            )
        )
    ).scalar_one()

    overdue_invoices = (
        await db.execute(
            select(func.count())
            .select_from(Invoice)
            .where(
                Invoice.payment_status.in_(["UNPAID", "PARTIALLY_PAID", "OVERDUE"]),
                Invoice.due_date < today,
            )
        )
    ).scalar_one()

    unread_notifs = (
        await db.execute(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == actor.id, Notification.is_read.is_(False))
        )
    ).scalar_one()

    return ExecutiveDashboardOut(
        deals_by_stage=deals_by_stage,
        active_pipeline_budget_kzt=Decimal(active_budget),
        documents_in_approval=int(docs_in_approval),
        documents_awaiting_sign=int(docs_awaiting_sign),
        expiring_contracts_30d=int(exp_30),
        expiring_contracts_14d=int(exp_14),
        overdue_tasks_count=int(overdue_tasks),
        unpaid_invoices_kzt=Decimal(unpaid_sum),
        overdue_invoices_count=int(overdue_invoices),
        unread_notifications_count=int(unread_notifs),
    )
