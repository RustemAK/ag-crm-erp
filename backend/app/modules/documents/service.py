import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from pathlib import Path
from app.core.config import settings
from app.core.docx_converter import docx_bytes_to_html_template
from app.core.pdf import html_to_pdf_bytes, render_html, validate_template_syntax
from app.core.sequences import next_sequence_number
from app.core.storage import get_storage, sha256_hex
from app.modules.audit.service import record_audit
from app.modules.auth.models import User
from app.modules.crm.models import Counterparty
from app.modules.documents.models import (
    ApprovalStep,
    Document,
    DocumentTemplate,
    DocumentVersion,
)
from app.modules.documents.schemas import (
    ApprovalStepInput,
    DocumentCreateFromTemplate,
    TemplateCreate,
    TemplatePreviewRequest,
    TemplateUpdate,
)


async def list_templates(db: AsyncSession) -> list[DocumentTemplate]:
    res = await db.execute(
        select(DocumentTemplate).order_by(DocumentTemplate.doc_type, DocumentTemplate.name)
    )
    return list(res.scalars().all())


async def get_template(db: AsyncSession, template_id: UUID) -> DocumentTemplate:
    res = await db.execute(
        select(DocumentTemplate).where(DocumentTemplate.id == template_id)
    )
    tpl = res.scalar_one_or_none()
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return tpl


async def create_template(
    db: AsyncSession,
    *,
    data: TemplateCreate,
    actor: User | None = None,
    request: Request | None = None,
) -> DocumentTemplate:
    try:
        validate_template_syntax(data.html_template)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    dup = await db.execute(select(DocumentTemplate).where(DocumentTemplate.code == data.code))
    if dup.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Template code exists")
    tpl = DocumentTemplate(**data.model_dump())
    db.add(tpl)
    await db.flush()
    if actor is not None:
        await record_audit(
            db,
            action="TEMPLATE_CREATE",
            entity_type="document_template",
            entity_id=tpl.id,
            user_id=actor.id,
            request=request,
            details={"code": tpl.code, "doc_type": tpl.doc_type},
        )
    await db.commit()
    await db.refresh(tpl)
    return tpl


async def update_template(
    db: AsyncSession,
    *,
    template_id: UUID,
    data: TemplateUpdate,
    actor: User,
    request: Request | None = None,
) -> DocumentTemplate:
    tpl = await get_template(db, template_id)
    if data.html_template is not None:
        try:
            validate_template_syntax(data.html_template)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        tpl.html_template = data.html_template
    if data.doc_type is not None:
        tpl.doc_type = data.doc_type
    if data.name is not None:
        tpl.name = data.name
    if data.is_active is not None:
        tpl.is_active = data.is_active

    await record_audit(
        db,
        action="TEMPLATE_UPDATE",
        entity_type="document_template",
        entity_id=tpl.id,
        user_id=actor.id,
        request=request,
        details={"code": tpl.code, "name": tpl.name, "is_active": tpl.is_active},
    )
    await db.commit()
    await db.refresh(tpl)
    return tpl


async def preview_template_pdf(
    db: AsyncSession,
    *,
    data: TemplatePreviewRequest,
) -> bytes:
    try:
        validate_template_syntax(data.html_template)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Jinja2 syntax error: {exc}") from exc

    cp_ctx = {
        "counterparty_name": "ТОО «Пример Клиент»",
        "counterparty_bin": "210540012345",
        "counterparty_address": "г. Астана, пр. Мангилик Ел, 55",
        "counterparty_director": "Сериков А.М.",
        "counterparty_bank": "АО «Народный Банк Казахстана»",
        "counterparty_bik": "HSBKKZKX",
        "counterparty_iik": "KZ123456789012345678",
    }
    if data.counterparty_id:
        cp_res = await db.execute(
            select(Counterparty).where(
                Counterparty.id == data.counterparty_id,
                Counterparty.deleted_at.is_(None),
            )
        )
        cp = cp_res.scalar_one_or_none()
        if cp:
            cp_ctx = {
                "counterparty_name": cp.name,
                "counterparty_bin": cp.bin_iin,
                "counterparty_address": cp.legal_address or cp.actual_address or "",
                "counterparty_director": cp.director_name or "",
                "counterparty_bank": cp.bank_name or "",
                "counterparty_bik": cp.bik or "",
                "counterparty_iik": cp.iik or "",
            }

    context = {
        "company_name": settings.COMPANY_NAME,
        "company_bin": settings.COMPANY_BIN,
        "doc_number": "PREVIEW-001",
        "title": data.title,
        "amount_kzt": str(data.amount_kzt),
        "issue_date": date.today().isoformat(),
        "valid_from": date.today().isoformat(),
        "valid_until": (date.today() + timedelta(days=365)).isoformat(),
        **cp_ctx,
    }
    try:
        html = render_html(data.html_template, context)
        return html_to_pdf_bytes(html)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ошибка генерации PDF из шаблона: {exc}",
        ) from exc


def convert_docx_to_template_html(*, file_bytes: bytes, filename: str | None) -> tuple[str, str]:
    stem = Path(filename or "template.docx").stem.strip() or "Шаблон из Word"
    try:
        html_str = docx_bytes_to_html_template(file_bytes, fallback_title=stem)
        validate_template_syntax(html_str)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ошибка в структуре или переменных шаблона: {exc}",
        ) from exc
    return stem, html_str


async def _next_doc_number(db: AsyncSession, doc_type: str) -> str:
    prefixes = {
        "CONTRACT": "ДГ",
        "ADDENDUM": "ДС",
        "AVR": "АВР",
        "INVOICE": "СЧ",
        "HR_ORDER": "ПР",
        "WAREHOUSE_WAYBILL": "НК",
    }
    prefix = prefixes.get(doc_type, "ДОК")
    return await next_sequence_number(db, scope=f"doc:{doc_type}", prefix=prefix)


async def get_document(db: AsyncSession, doc_id: UUID) -> Document:
    res = await db.execute(
        select(Document).where(Document.id == doc_id, Document.deleted_at.is_(None))
    )
    doc = res.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return doc


async def create_document_from_template(
    db: AsyncSession,
    *,
    data: DocumentCreateFromTemplate,
    actor: User,
    request: Request | None = None,
) -> Document:
    tpl_res = await db.execute(
        select(DocumentTemplate).where(
            DocumentTemplate.id == data.template_id, DocumentTemplate.is_active.is_(True)
        )
    )
    tpl = tpl_res.scalar_one_or_none()
    if tpl is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")

    cp_ctx: dict[str, Any] = {}
    if data.counterparty_id:
        cp_res = await db.execute(
            select(Counterparty).where(
                Counterparty.id == data.counterparty_id,
                Counterparty.deleted_at.is_(None),
            )
        )
        cp = cp_res.scalar_one_or_none()
        if cp:
            cp_ctx = {
                "counterparty_name": cp.name,
                "counterparty_bin": cp.bin_iin,
                "counterparty_address": cp.legal_address or cp.actual_address or "",
                "counterparty_director": cp.director_name or "",
                "counterparty_bank": cp.bank_name or "",
                "counterparty_bik": cp.bik or "",
                "counterparty_iik": cp.iik or "",
            }

    doc_number = await _next_doc_number(db, data.doc_type)
    context = {
        "company_name": settings.COMPANY_NAME,
        "company_bin": settings.COMPANY_BIN,
        "doc_number": doc_number,
        "title": data.title,
        "amount_kzt": str(data.amount_kzt or "0.00"),
        "issue_date": (data.issue_date or date.today()).isoformat(),
        "valid_from": data.valid_from.isoformat() if data.valid_from else "",
        "valid_until": data.valid_until.isoformat() if data.valid_until else "",
        **cp_ctx,
        **data.context,
    }
    html = render_html(tpl.html_template, context)
    pdf_bytes = html_to_pdf_bytes(html)

    verify_hash = secrets.token_hex(24)
    doc = Document(
        doc_number=doc_number,
        doc_type=data.doc_type,
        title=data.title,
        counterparty_id=data.counterparty_id,
        deal_id=data.deal_id,
        object_id=data.object_id,
        employee_id=data.employee_id,
        parent_document_id=data.parent_document_id,
        template_id=tpl.id,
        status="DRAFT",
        amount_kzt=data.amount_kzt,
        issue_date=data.issue_date or date.today(),
        valid_from=data.valid_from,
        valid_until=data.valid_until,
        requires_eds=data.requires_eds,
        verify_hash=verify_hash,
        created_by=actor.id,
    )
    db.add(doc)
    await db.flush()

    s3_key = f"documents/{doc.id}/v1.pdf"
    storage = get_storage()
    await storage.put_bytes(s3_key, pdf_bytes, "application/pdf")

    ver = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        source_s3_key=s3_key,
        sha256_hash=sha256_hex(pdf_bytes),
        file_size_bytes=len(pdf_bytes),
        mime_type="application/pdf",
        comment="Generated from template",
        created_by=actor.id,
    )
    db.add(ver)
    await db.flush()
    doc.current_version_id = ver.id

    await record_audit(
        db,
        action="DOCUMENT_CREATE",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"doc_number": doc.doc_number, "doc_type": doc.doc_type},
    )
    doc_id = doc.id
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


async def upload_document_file(
    db: AsyncSession,
    *,
    doc_type: str,
    title: str,
    file_bytes: bytes,
    mime_type: str,
    counterparty_id: UUID | None,
    deal_id: UUID | None,
    valid_until: date | None,
    requires_eds: bool,
    actor: User,
    request: Request | None = None,
) -> Document:
    doc_number = await _next_doc_number(db, doc_type)
    doc = Document(
        doc_number=doc_number,
        doc_type=doc_type,
        title=title,
        counterparty_id=counterparty_id,
        deal_id=deal_id,
        status="DRAFT",
        issue_date=date.today(),
        valid_until=valid_until,
        requires_eds=requires_eds,
        verify_hash=secrets.token_hex(24),
        created_by=actor.id,
    )
    db.add(doc)
    await db.flush()

    ext = "pdf" if "pdf" in mime_type else "bin"
    s3_key = f"documents/{doc.id}/v1.{ext}"
    await get_storage().put_bytes(s3_key, file_bytes, mime_type)

    ver = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        source_s3_key=s3_key,
        sha256_hash=sha256_hex(file_bytes),
        file_size_bytes=len(file_bytes),
        mime_type=mime_type,
        comment="Uploaded file",
        created_by=actor.id,
    )
    db.add(ver)
    await db.flush()
    doc.current_version_id = ver.id

    await record_audit(
        db,
        action="DOCUMENT_UPLOAD",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"doc_number": doc.doc_number, "size": len(file_bytes)},
    )
    doc_id = doc.id
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


async def add_document_version(
    db: AsyncSession,
    *,
    doc_id: UUID,
    file_bytes: bytes,
    mime_type: str,
    comment: str | None,
    actor: User,
    request: Request | None = None,
) -> Document:
    doc = await get_document(db, doc_id)
    if doc.status not in {"DRAFT", "CHANGES_REQUESTED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot add a new version to document in status {doc.status}",
        )

    max_ver = max((v.version_number for v in doc.versions), default=0)
    next_ver = max_ver + 1
    s3_key = f"documents/{doc.id}/v{next_ver}.pdf"
    await get_storage().put_bytes(s3_key, file_bytes, mime_type)

    ver = DocumentVersion(
        document_id=doc.id,
        version_number=next_ver,
        source_s3_key=s3_key,
        sha256_hash=sha256_hex(file_bytes),
        file_size_bytes=len(file_bytes),
        mime_type=mime_type,
        comment=comment,
        created_by=actor.id,
    )
    db.add(ver)
    await db.flush()
    doc.current_version_id = ver.id
    if doc.status == "CHANGES_REQUESTED":
        doc.status = "DRAFT"

    await record_audit(
        db,
        action="DOCUMENT_NEW_VERSION",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"version": next_ver},
    )
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


async def submit_for_approval(
    db: AsyncSession,
    *,
    doc_id: UUID,
    steps: list[ApprovalStepInput] | None,
    actor: User,
    request: Request | None = None,
) -> Document:
    doc = await get_document(db, doc_id)
    if doc.status not in {"DRAFT", "CHANGES_REQUESTED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot submit document in status {doc.status}",
        )
    if doc.current_version_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No document version")

    route = steps or [
        ApprovalStepInput(step_order=1, approver_role_code="ACCOUNTANT_LAWYER"),
        ApprovalStepInput(step_order=2, approver_role_code="DIRECTOR"),
    ]
    actor_roles = set(actor.get_role_codes())
    if steps and "ADMIN" not in actor_roles and doc.doc_type in {"CONTRACT", "ADDENDUM", "AVR", "HR_ORDER"}:
        role_codes_in_route = {s.approver_role_code for s in route if s.approver_role_code}
        if "DIRECTOR" not in role_codes_in_route:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Approval route for this document type must include DIRECTOR step",
            )

    # Cancel any stale PENDING approval steps from previous submissions
    for old_step in doc.approval_steps:
        if old_step.status == "PENDING":
            old_step.status = "CANCELLED"

    for s in sorted(route, key=lambda x: x.step_order):
        db.add(
            ApprovalStep(
                document_id=doc.id,
                version_id=doc.current_version_id,
                step_order=s.step_order,
                approver_role_code=s.approver_role_code,
                approver_user_id=s.approver_user_id,
                status="PENDING",
            )
        )

    doc.status = "IN_APPROVAL"
    await record_audit(
        db,
        action="DOCUMENT_SUBMIT_APPROVAL",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"version_id": str(doc.current_version_id), "steps": len(route)},
    )
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


def _ensure_step_approver(step: ApprovalStep, actor: User) -> None:
    actor_roles = set(actor.get_role_codes())
    if "ADMIN" in actor_roles:
        return
    if step.approver_user_id and step.approver_user_id != actor.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not assigned approver")
    if step.approver_role_code and step.approver_role_code not in actor_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Requires role {step.approver_role_code} for this approval step",
        )


async def approve_document_step(
    db: AsyncSession,
    *,
    doc_id: UUID,
    comment: str | None,
    actor: User,
    request: Request | None = None,
) -> Document:
    doc = await get_document(db, doc_id)
    if doc.status != "IN_APPROVAL":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document is not IN_APPROVAL (current: {doc.status})",
        )

    pending_steps = [
        s
        for s in doc.approval_steps
        if s.version_id == doc.current_version_id and s.status == "PENDING"
    ]
    if not pending_steps:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending approval step")

    current_step = min(pending_steps, key=lambda s: s.step_order)
    _ensure_step_approver(current_step, actor)

    current_step.status = "APPROVED"
    current_step.comment = comment
    current_step.acted_by = actor.id
    current_step.acted_at = datetime.now(UTC)

    remaining = [s for s in pending_steps if s.id != current_step.id]
    if not remaining:
        doc.status = "APPROVED_FOR_SIGN" if doc.requires_eds else "SIGNED"

    await record_audit(
        db,
        action="DOCUMENT_APPROVE_STEP",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"step_order": current_step.step_order, "new_status": doc.status},
    )
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


async def request_document_changes(
    db: AsyncSession,
    *,
    doc_id: UUID,
    comment: str | None,
    actor: User,
    request: Request | None = None,
) -> Document:
    doc = await get_document(db, doc_id)
    if doc.status != "IN_APPROVAL":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document is not IN_APPROVAL",
        )
    pending_steps = [
        s
        for s in doc.approval_steps
        if s.version_id == doc.current_version_id and s.status == "PENDING"
    ]
    if not pending_steps:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending approval step")
    step = min(pending_steps, key=lambda s: s.step_order)
    _ensure_step_approver(step, actor)
    step.status = "CHANGES_REQUESTED"
    step.comment = comment
    step.acted_by = actor.id
    step.acted_at = datetime.now(UTC)

    doc.status = "CHANGES_REQUESTED"
    await record_audit(
        db,
        action="DOCUMENT_REQUEST_CHANGES",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"comment": comment or ""},
    )
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


async def list_documents(
    db: AsyncSession,
    *,
    doc_type: str | None = None,
    status_filter: str | None = None,
    counterparty_id: UUID | None = None,
    q: str | None = None,
    expiring_in_days: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Document], int]:
    stmt = select(Document).where(Document.deleted_at.is_(None))
    count_stmt = select(func.count()).select_from(Document).where(Document.deleted_at.is_(None))

    filters = []
    if doc_type:
        filters.append(Document.doc_type == doc_type)
    if status_filter:
        filters.append(Document.status == status_filter)
    if counterparty_id:
        filters.append(Document.counterparty_id == counterparty_id)
    if q:
        pattern = f"%{q.strip()}%"
        filters.append(or_(Document.title.ilike(pattern), Document.doc_number.ilike(pattern)))
    if expiring_in_days is not None:
        cutoff = date.today() + timedelta(days=expiring_in_days)
        filters.append(Document.valid_until.is_not(None))
        filters.append(Document.valid_until <= cutoff)

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = (await db.execute(count_stmt)).scalar_one()
    rows = (
        await db.execute(stmt.order_by(Document.created_at.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return list(rows), total


async def soft_delete_archive_document(
    db: AsyncSession,
    *,
    doc_id: UUID,
    reason: str,
    actor: User,
    request: Request | None = None,
) -> None:
    doc = await get_document(db, doc_id)
    doc.deleted_at = datetime.now(UTC)
    doc.deleted_by = actor.id
    await record_audit(
        db,
        action="ARCHIVE_SOFT_DELETE",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"doc_number": doc.doc_number, "reason": reason},
    )
    await db.commit()
