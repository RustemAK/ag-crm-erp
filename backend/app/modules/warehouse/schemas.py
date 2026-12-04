from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NomenclatureCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=2, max_length=255)
    category: Literal[
        "DISINFECTANT", "RODENTICIDE", "INSECTICIDE", "PPE", "EQUIPMENT", "CONSUMABLE"
    ]
    base_unit: str = Field(min_length=1, max_length=20)
    pack_unit: str = Field(min_length=1, max_length=40)
    pack_to_base_ratio: Decimal = Field(default=Decimal("1"), gt=0)
    min_stock_base: Decimal = Field(default=Decimal("0"), ge=0)
    default_norm_per_sqm: Decimal | None = Field(default=None, gt=0)
    sgr_document_id: UUID | None = None


class NomenclatureUpdate(BaseModel):
    name: str | None = None
    min_stock_base: Decimal | None = Field(default=None, ge=0)
    default_norm_per_sqm: Decimal | None = Field(default=None, gt=0)
    sgr_document_id: UUID | None = None
    is_active: bool | None = None


class NomenclatureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    name: str
    category: str
    base_unit: str
    pack_unit: str
    pack_to_base_ratio: Decimal
    min_stock_base: Decimal
    default_norm_per_sqm: Decimal | None
    sgr_document_id: UUID | None
    is_active: bool


class BatchCreate(BaseModel):
    nomenclature_id: UUID
    batch_number: str = Field(min_length=1, max_length=100)
    manufactured_date: date | None = None
    expiry_date: date | None = None
    pack_qty: Decimal | None = Field(default=None, gt=0)
    qty_base: Decimal | None = Field(default=None, gt=0)
    unit_cost_kzt: Decimal | None = Field(default=None, ge=0)
    supplier_id: UUID | None = None


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    nomenclature_id: UUID
    batch_number: str
    manufactured_date: date | None
    expiry_date: date | None
    initial_qty_base: Decimal
    current_qty_base: Decimal
    unit_cost_kzt: Decimal | None
    received_at: datetime
    expiry_status: str = "OK"


class StockIssueRequest(BaseModel):
    nomenclature_id: UUID
    qty_base: Decimal = Field(gt=0)
    brigade_id: UUID | None = None
    employee_id: UUID | None = None
    comment: str | None = None


class StockWriteOffRequest(BaseModel):
    nomenclature_id: UUID
    qty_base: Decimal = Field(gt=0)
    movement_type: Literal["WRITE_OFF_TREATMENT", "WRITE_OFF_EXPIRED"] = "WRITE_OFF_TREATMENT"
    treatment_schedule_id: UUID | None = None
    comment: str | None = None


class StockMovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    movement_type: str
    nomenclature_id: UUID
    batch_id: UUID | None
    qty_base: Decimal
    brigade_id: UUID | None
    employee_id: UUID | None
    treatment_schedule_id: UUID | None
    comment: str | None
    created_at: datetime


class PurchaseRequestItemIn(BaseModel):
    nomenclature_id: UUID
    qty_base: Decimal = Field(gt=0)
    estimated_price_kzt: Decimal | None = Field(default=None, ge=0)


class PurchaseRequestItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    nomenclature_id: UUID
    qty_base: Decimal
    estimated_price_kzt: Decimal | None


class PurchaseRequestCreate(BaseModel):
    justification: str | None = None
    items: list[PurchaseRequestItemIn] = Field(min_length=1)


class PurchaseRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_number: str
    status: str
    total_budget_kzt: Decimal
    trigger_type: str
    justification: str | None
    items: list[PurchaseRequestItemOut] = []
    created_at: datetime
