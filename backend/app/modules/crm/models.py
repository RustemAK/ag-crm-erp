from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.types import StringArrayType


class Counterparty(Base):
    __tablename__ = "counterparties"
    __table_args__ = (
        Index(
            "uq_counterparties_bin_active",
            "bin_iin",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(200))
    bin_iin: Mapped[str] = mapped_column(String(12), nullable=False)
    legal_address: Mapped[str | None] = mapped_column(Text)
    actual_address: Mapped[str | None] = mapped_column(Text)
    bank_name: Mapped[str | None] = mapped_column(String(200))
    bik: Mapped[str | None] = mapped_column(String(20))
    iik: Mapped[str | None] = mapped_column(String(34))
    kbe: Mapped[str | None] = mapped_column(String(5))
    director_name: Mapped[str | None] = mapped_column(String(255))
    director_position: Mapped[str | None] = mapped_column(String(150), default="Директор")
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    contacts: Mapped[list["CounterpartyContact"]] = relationship(
        back_populates="counterparty", cascade="all, delete-orphan", lazy="selectin"
    )


class CounterpartyContact(Base):
    __tablename__ = "counterparty_contacts"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    counterparty_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("counterparties.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[str | None] = mapped_column(String(150))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    counterparty: Mapped["Counterparty"] = relationship(back_populates="contacts")


class TreatmentObject(Base):
    __tablename__ = "treatment_objects"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    counterparty_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("counterparties.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    object_type: Mapped[str] = mapped_column(String(40), nullable=False)
    area_sqm: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    service_types: Mapped[list[str]] = mapped_column(StringArrayType, default=list, nullable=False)
    frequency: Mapped[str] = mapped_column(String(30), nullable=False)
    contact_person_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("counterparty_contacts.id")
    )
    assigned_brigade_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("brigades.id")
    )
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Deal(Base):
    __tablename__ = "deals"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    deal_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    counterparty_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("counterparties.id"), nullable=False
    )
    manager_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(40), default="NEW", nullable=False)
    budget_kzt: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0, nullable=False)
    lead_source: Mapped[str | None] = mapped_column(String(100))
    loss_reason: Mapped[str | None] = mapped_column(Text)
    expected_close_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    objects: Mapped[list["TreatmentObject"]] = relationship(
        secondary="deal_objects", lazy="selectin"
    )


class DealObject(Base):
    __tablename__ = "deal_objects"

    deal_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("deals.id", ondelete="CASCADE"), primary_key=True
    )
    object_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("treatment_objects.id", ondelete="CASCADE"), primary_key=True
    )


class DealStageHistory(Base):
    __tablename__ = "deal_stage_history"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    deal_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("deals.id", ondelete="CASCADE"), nullable=False
    )
    from_stage: Mapped[str | None] = mapped_column(String(40))
    to_stage: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    comment: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TreatmentSchedule(Base):
    __tablename__ = "treatment_schedules"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    deal_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("deals.id"))
    object_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("treatment_objects.id"), nullable=False
    )
    brigade_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("brigades.id")
    )
    planned_date: Mapped[date] = mapped_column(Date, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="PLANNED", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
