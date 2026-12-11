from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class NcaLayerSignPayloadResponse(BaseModel):
    signing_session_id: UUID
    document_id: UUID
    doc_number: str
    sha256_hash: str
    pdf_base64: str


class NcaLayerVerifyRequest(BaseModel):
    session_id: UUID
    cms_base64: str = Field(min_length=8)


class ExternalSignLinkRequest(BaseModel):
    signer_type: Literal["COUNTERPARTY", "FIELD_EMPLOYEE"] = "COUNTERPARTY"
    expected_bin_iin: str = Field(min_length=12, max_length=12, pattern=r"^\d{12}$")
    signer_name_hint: str | None = Field(default=None, max_length=255)
    pin_code: str | None = Field(default=None, min_length=4, max_length=8)
    ttl_hours: int | None = Field(default=None, ge=1, le=168)


class ExternalSignLinkResponse(BaseModel):
    signing_session_id: UUID
    sign_url: str
    token: str
    expected_bin_iin: str
    expires_at: datetime


class PublicSignUnlockRequest(BaseModel):
    pin_code: str = Field(min_length=4, max_length=8)


class PublicSignInfoResponse(BaseModel):
    pin_required: bool = False
    document_id: UUID
    doc_number: str
    title: str
    status: str
    signer_name_hint: str | None
    expected_bin_iin: str | None = None
    sigex_doc_id: str | None = None
    qr_payload_url: str | None = None
    pdf_base64: str | None = None
    expires_at: datetime


class PublicSignStatusResponse(BaseModel):
    session_status: str
    document_status: str
    signed: bool
    verify_hash: str | None = None
    error: str | None = None


class PublicVerifySignatureOut(BaseModel):
    signer_type: str
    cert_subject_cn: str
    cert_iin: str | None
    cert_bin: str | None
    cert_serial_number: str
    ocsp_status: str
    tsp_timestamp: datetime | None
    signed_at: datetime


class PublicVerifyResponse(BaseModel):
    document_id: UUID
    doc_number: str
    doc_type: str
    title: str
    status: str
    sha256_hash: str
    signatures: list[PublicVerifySignatureOut]
