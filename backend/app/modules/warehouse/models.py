from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Nomenclature(Base):
    __tablename__ = "nomenclature"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sku: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    base_unit: Mapped[str] = mapped_column(String(20), nullable=False)
    pack_unit: Mapped[str] = mapped_column(String(40), nullable=False)
    pack_to_base_ratio: Mapped[Decimal] = mapped_column(Numeric(12, 4), default=1, nullable=False)
    min_stock_base: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0, nullable=False)
    default_norm_per_sqm: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    sgr_document_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class WarehouseBatch(Base):
    __tablename__ = "warehouse_batches"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    nomenclature_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("nomenclature.id"), nullable=False
    )
    batch_number: Mapped[str] = mapped_column(String(100), nullable=False)
    manufactured_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    initial_qty_base: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    current_qty_base: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    unit_cost_kzt: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    supplier_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("counterparties.id")
    )
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    movement_type: Mapped[str] = mapped_column(String(30), nullable=False)
    nomenclature_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("nomenclature.id"), nullable=False
    )
    batch_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("warehouse_batches.id")
    )
    qty_base: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    brigade_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("brigades.id")
    )
    employee_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("employees.id")
    )
    treatment_schedule_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("treatment_schedules.id")
    )
    waybill_doc_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id")
    )
    comment: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PurchaseRequest(Base):
    __tablename__ = "purchase_requests"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    request_number: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="DRAFT", nullable=False)
    total_budget_kzt: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(20), default="MANUAL", nullable=False)
    justification: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    approved_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    items: Mapped[list["PurchaseRequestItem"]] = relationship(
        back_populates="purchase_request",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class PurchaseRequestItem(Base):
    __tablename__ = "purchase_request_items"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    purchase_request_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False
    )
    nomenclature_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("nomenclature.id"), nullable=False
    )
    qty_base: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    estimated_price_kzt: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    purchase_request: Mapped["PurchaseRequest"] = relationship(back_populates="items")
