from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

CounterpartyType = Literal["LEGAL", "INDIVIDUAL", "IE"]
ObjectType = Literal[
    "OFFICE", "WAREHOUSE", "HORECA", "PRODUCTION", "RESIDENTIAL", "MEDICAL", "OTHER"
]
FrequencyType = Literal["ONE_TIME", "MONTHLY", "QUARTERLY", "CUSTOM"]
DealStage = Literal[
    "NEW",
    "CALCULATION_KP",
    "CONTRACT_REVIEW",
    "IN_PROGRESS",
    "COMPLETED_AVR",
    "ARCHIVED",
    "LOST",
]
ScheduleStatus = Literal["PLANNED", "IN_PROGRESS", "COMPLETED", "CANCELLED", "RESCHEDULED"]


def _validate_bin_iin(v: str) -> str:
    v = v.strip()
    if len(v) != 12 or not v.isdigit():
        raise ValueError("BIN/IIN must be exactly 12 digits")
    return v


class ContactCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    position: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    is_primary: bool = False
    notes: str | None = None


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    counterparty_id: UUID
    full_name: str
    position: str | None
    phone: str | None
    email: str | None
    is_primary: bool
    notes: str | None


class CounterpartyCreate(BaseModel):
    type: CounterpartyType
    name: str = Field(min_length=2, max_length=300)
    short_name: str | None = Field(default=None, max_length=200)
    bin_iin: str
    legal_address: str | None = None
    actual_address: str | None = None
    bank_name: str | None = Field(default=None, max_length=200)
    bik: str | None = Field(default=None, max_length=20)
    iik: str | None = Field(default=None, max_length=34)
    kbe: str | None = Field(default=None, max_length=5)
    director_name: str | None = Field(default=None, max_length=255)
    director_position: str | None = Field(default="Директор", max_length=150)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    notes: str | None = None

    @field_validator("bin_iin")
    @classmethod
    def check_bin(cls, v: str) -> str:
        return _validate_bin_iin(v)


class CounterpartyUpdate(BaseModel):
    type: CounterpartyType | None = None
    name: str | None = Field(default=None, min_length=2, max_length=300)
    short_name: str | None = Field(default=None, max_length=200)
    legal_address: str | None = None
    actual_address: str | None = None
    bank_name: str | None = Field(default=None, max_length=200)
    bik: str | None = Field(default=None, max_length=20)
    iik: str | None = Field(default=None, max_length=34)
    kbe: str | None = Field(default=None, max_length=5)
    director_name: str | None = Field(default=None, max_length=255)
    director_position: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    notes: str | None = None


class CounterpartyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str
    name: str
    short_name: str | None
    bin_iin: str
    legal_address: str | None
    actual_address: str | None
    bank_name: str | None
    bik: str | None
    iik: str | None
    kbe: str | None
    director_name: str | None
    director_position: str | None
    phone: str | None
    email: str | None
    notes: str | None
    contacts: list[ContactOut] = []
    created_at: datetime


class ExcelImportRowResult(BaseModel):
    row_number: int
    bin_iin: str
    name: str
    status: Literal["READY", "DUPLICATE", "INVALID", "IMPORTED"]
    error: str | None = None


class ExcelImportResult(BaseModel):
    dry_run: bool
    total_rows: int
    imported_count: int
    duplicate_count: int
    invalid_count: int
    rows: list[ExcelImportRowResult]


class TreatmentObjectCreate(BaseModel):
    counterparty_id: UUID
    name: str = Field(min_length=2, max_length=255)
    address: str = Field(min_length=2)
    object_type: ObjectType
    area_sqm: Decimal = Field(gt=0)
    service_types: list[str] = Field(default_factory=list)
    frequency: FrequencyType
    contact_person_id: UUID | None = None
    assigned_brigade_id: UUID | None = None
    notes: str | None = None


class TreatmentObjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    address: str | None = None
    object_type: ObjectType | None = None
    area_sqm: Decimal | None = Field(default=None, gt=0)
    service_types: list[str] | None = None
    frequency: FrequencyType | None = None
    contact_person_id: UUID | None = None
    assigned_brigade_id: UUID | None = None
    notes: str | None = None


class TreatmentObjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    counterparty_id: UUID
    name: str
    address: str
    object_type: str
    area_sqm: Decimal
    service_types: list[str]
    frequency: str
    contact_person_id: UUID | None
    assigned_brigade_id: UUID | None
    notes: str | None
    created_at: datetime


class DealCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    counterparty_id: UUID
    manager_id: UUID | None = None
    budget_kzt: Decimal = Field(default=Decimal("0"), ge=0)
    lead_source: str | None = Field(default=None, max_length=100)
    expected_close_date: date | None = None
    object_ids: list[UUID] = Field(default_factory=list)


class DealUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=300)
    manager_id: UUID | None = None
    budget_kzt: Decimal | None = Field(default=None, ge=0)
    lead_source: str | None = Field(default=None, max_length=100)
    expected_close_date: date | None = None
    object_ids: list[UUID] | None = None


class DealMoveStage(BaseModel):
    to_stage: DealStage
    comment: str | None = None
    loss_reason: str | None = None


class DealStageHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_stage: str | None
    to_stage: str
    changed_by: UUID | None
    comment: str | None
    changed_at: datetime


class DealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deal_number: str
    title: str
    counterparty_id: UUID
    manager_id: UUID
    stage: str
    budget_kzt: Decimal
    lead_source: str | None
    loss_reason: str | None
    expected_close_date: date | None
    objects: list[TreatmentObjectOut] = []
    created_at: datetime
    updated_at: datetime


class TreatmentScheduleCreate(BaseModel):
    deal_id: UUID | None = None
    object_id: UUID
    brigade_id: UUID | None = None
    planned_date: date
    notes: str | None = None


class TreatmentScheduleUpdate(BaseModel):
    brigade_id: UUID | None = None
    planned_date: date | None = None
    status: ScheduleStatus | None = None
    notes: str | None = None


class TreatmentScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    deal_id: UUID | None
    object_id: UUID
    brigade_id: UUID | None
    planned_date: date
    completed_at: datetime | None
    status: str
    notes: str | None
    created_at: datetime
