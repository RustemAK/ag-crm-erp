from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.types import INETType, JSONBType


class DocumentTemplate(Base):
    __tablename__ = "document_templates"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    html_template: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    doc_number: Mapped[str] = mapped_column(String(80), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(350), nullable=False)
    counterparty_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("counterparties.id")
    )
    deal_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("deals.id"))
    object_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("treatment_objects.id")
    )
    employee_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("employees.id")
    )
    parent_document_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id")
    )
    template_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_templates.id")
    )

    status: Mapped[str] = mapped_column(String(40), default="DRAFT", nullable=False)
    amount_kzt: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    issue_date: Mapped[date | None] = mapped_column(Date)
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_until: Mapped[date | None] = mapped_column(Date)
    requires_eds: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    current_version_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_versions.id", use_alter=True, name="fk_documents_current_version"),
    )
    verify_hash: Mapped[str | None] = mapped_column(String(64), unique=True)

    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))

    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document",
        foreign_keys="DocumentVersion.document_id",
        order_by="DocumentVersion.version_number.desc()",
        lazy="selectin",
    )
    approval_steps: Mapped[list["ApprovalStep"]] = relationship(
        order_by="ApprovalStep.step_order.asc()",
        lazy="selectin",
    )
    signatures: Mapped[list["EdsSignature"]] = relationship(
        order_by="EdsSignature.signed_at.asc()",
        lazy="selectin",
    )


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (UniqueConstraint("document_id", "version_number"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_s3_key: Mapped[str] = mapped_column(Text, nullable=False)
    stamped_s3_key: Mapped[str | None] = mapped_column(Text)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), default="application/pdf", nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped["Document"] = relationship(
        back_populates="versions", foreign_keys=[document_id]
    )


class ApprovalStep(Base):
    __tablename__ = "approval_steps"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    step_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    approver_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    approver_role_code: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    acted_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    acted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SigningSession(Base):
    __tablename__ = "signing_sessions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    signer_type: Mapped[str] = mapped_column(String(30), nullable=False)
    internal_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    expected_bin_iin: Mapped[str | None] = mapped_column(String(12))
    signer_name_hint: Mapped[str | None] = mapped_column(String(255))
    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    pin_code_hash: Mapped[str | None] = mapped_column(Text)
    sigex_doc_id: Mapped[str | None] = mapped_column(String(120))
    qr_payload_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class EdsSignature(Base):
    __tablename__ = "eds_signatures"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    version_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False
    )
    signing_session_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("signing_sessions.id")
    )
    signer_type: Mapped[str] = mapped_column(String(30), nullable=False)
    signature_format: Mapped[str] = mapped_column(String(10), nullable=False)
    signature_s3_key: Mapped[str] = mapped_column(Text, nullable=False)
    cert_subject_cn: Mapped[str] = mapped_column(String(255), nullable=False)
    cert_iin: Mapped[str | None] = mapped_column(String(12))
    cert_bin: Mapped[str | None] = mapped_column(String(12))
    cert_serial_number: Mapped[str] = mapped_column(String(128), nullable=False)
    cert_issuer: Mapped[str | None] = mapped_column(Text)
    cert_valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cert_valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ocsp_status: Mapped[str] = mapped_column(String(30), nullable=False)
    tsp_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ncanode_raw_response: Mapped[dict[str, Any]] = mapped_column(JSONBType, nullable=False)
    signed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    signer_ip: Mapped[str | None] = mapped_column(INETType)
