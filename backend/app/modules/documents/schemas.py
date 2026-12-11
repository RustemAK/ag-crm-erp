from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

DocType = Literal[
    "CONTRACT",
    "ADDENDUM",
    "AVR",
    "INVOICE",
    "CERTIFICATE",
    "SGR",
    "SANITARY_CONCLUSION",
    "LICENSE",
    "HR_ORDER",
    "WAREHOUSE_WAYBILL",
    "OTHER",
]


TemplateDocType = Literal[
    "CONTRACT",
    "ADDENDUM",
    "AVR",
    "INVOICE",
    "HR_ORDER",
    "WAREHOUSE_WAYBILL",
    "OTHER",
]


class TemplateCreate(BaseModel):
    code: str = Field(min_length=2, max_length=60)
    doc_type: TemplateDocType
    name: str = Field(min_length=2, max_length=255)
    html_template: str = Field(min_length=10)
    is_active: bool = True


class TemplateUpdate(BaseModel):
    doc_type: TemplateDocType | None = None
    name: str | None = Field(default=None, min_length=2, max_length=255)
    html_template: str | None = Field(default=None, min_length=10)
    is_active: bool | None = None


class TemplatePreviewRequest(BaseModel):
    html_template: str = Field(min_length=5)
    title: str = "Комплексная санитарная обработка объекта"
    amount_kzt: Decimal = Field(default=Decimal("150000.00"), ge=0)
    counterparty_id: UUID | None = None


class DocxConvertResponse(BaseModel):
    suggested_name: str
    html_template: str


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    doc_type: str
    name: str
    html_template: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class DocumentCreateFromTemplate(BaseModel):
    doc_type: DocType
    title: str = Field(min_length=2, max_length=350)
    template_id: UUID
    counterparty_id: UUID | None = None
    deal_id: UUID | None = None
    object_id: UUID | None = None
    employee_id: UUID | None = None
    parent_document_id: UUID | None = None
    amount_kzt: Decimal | None = Field(default=None, ge=0)
    issue_date: date | None = None
    valid_from: date | None = None
    valid_until: date | None = None
    requires_eds: bool = True
    context: dict[str, Any] = Field(default_factory=dict)


class DocumentVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_number: int
    source_s3_key: str
    stamped_s3_key: str | None
    sha256_hash: str
    file_size_bytes: int
    mime_type: str
    comment: str | None
    created_by: UUID
    created_at: datetime


class ApprovalStepInput(BaseModel):
    step_order: int = Field(ge=1)
    approver_role_code: str | None = None
    approver_user_id: UUID | None = None

    @model_validator(mode="after")
    def _require_approver_target(self) -> "ApprovalStepInput":
        if not self.approver_role_code and not self.approver_user_id:
            raise ValueError("Each approval step must specify approver_role_code or approver_user_id")
        return self


class SubmitApprovalRequest(BaseModel):
    steps: list[ApprovalStepInput] | None = None


class ApprovalActionRequest(BaseModel):
    comment: str | None = None


class ApprovalStepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    step_order: int
    approver_user_id: UUID | None
    approver_role_code: str | None
    status: str
    comment: str | None
    acted_by: UUID | None
    acted_at: datetime | None


class EdsSignatureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    signer_type: str
    signature_format: str
    cert_subject_cn: str
    cert_iin: str | None
    cert_bin: str | None
    cert_serial_number: str
    ocsp_status: str
    tsp_timestamp: datetime | None
    signed_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doc_number: str
    doc_type: str
    title: str
    counterparty_id: UUID | None
    deal_id: UUID | None
    object_id: UUID | None
    employee_id: UUID | None
    parent_document_id: UUID | None
    template_id: UUID | None
    status: str
    amount_kzt: Decimal | None
    issue_date: date | None
    valid_from: date | None
    valid_until: date | None
    requires_eds: bool
    current_version_id: UUID | None
    verify_hash: str | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    versions: list[DocumentVersionOut] = []
    approval_steps: list[ApprovalStepOut] = []
    signatures: list[EdsSignatureOut] = []


class SoftDeleteRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
