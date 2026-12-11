from datetime import date
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.storage import get_storage
from app.core.uploads import (
    MAX_DOCUMENT_BYTES,
    MAX_EXCEL_BYTES,
    read_upload_limited,
    validate_document_upload,
    validate_docx_upload,
)
from app.modules.auth.deps import require_any_permission, require_permissions
from app.modules.auth.models import User
from app.modules.documents.schemas import (
    ApprovalActionRequest,
    DocumentCreateFromTemplate,
    DocumentOut,
    DocxConvertResponse,
    SoftDeleteRequest,
    SubmitApprovalRequest,
    TemplateCreate,
    TemplateOut,
    TemplatePreviewRequest,
    TemplateUpdate,
)
from app.modules.documents.service import (
    add_document_version,
    approve_document_step,
    convert_docx_to_template_html,
    create_document_from_template,
    create_template,
    get_document,
    get_template,
    list_documents,
    list_templates,
    preview_template_pdf,
    request_document_changes,
    soft_delete_archive_document,
    submit_for_approval,
    update_template,
    upload_document_file,
)

router = APIRouter(tags=["documents"])


@router.get("/document-templates", response_model=list[TemplateOut])
async def get_templates_endpoint(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("documents.templates.read")),
) -> list[TemplateOut]:
    rows = await list_templates(db)
    return [TemplateOut.model_validate(r) for r in rows]


@router.get("/document-templates/{template_id}", response_model=TemplateOut)
async def get_template_endpoint(
    template_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("documents.templates.read")),
) -> TemplateOut:
    tpl = await get_template(db, template_id)
    return TemplateOut.model_validate(tpl)


@router.post("/document-templates", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
async def create_template_endpoint(
    body: TemplateCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.templates.write")),
) -> TemplateOut:
    tpl = await create_template(db, data=body, actor=actor, request=request)
    return TemplateOut.model_validate(tpl)


@router.patch("/document-templates/{template_id}", response_model=TemplateOut)
async def update_template_endpoint(
    template_id: UUID,
    body: TemplateUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.templates.write")),
) -> TemplateOut:
    tpl = await update_template(db, template_id=template_id, data=body, actor=actor, request=request)
    return TemplateOut.model_validate(tpl)


@router.post("/document-templates/preview")
async def preview_template_endpoint(
    body: TemplatePreviewRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("documents.templates.write")),
) -> Response:
    pdf_bytes = await preview_template_pdf(db, data=body)
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.post("/document-templates/convert-docx", response_model=DocxConvertResponse)
async def convert_docx_template_endpoint(
    file: UploadFile = File(...),
    _: User = Depends(require_permissions("documents.templates.write")),
) -> DocxConvertResponse:
    content = await read_upload_limited(file, MAX_EXCEL_BYTES)
    validate_docx_upload(content, file.filename)
    suggested_name, html_template = convert_docx_to_template_html(
        file_bytes=content,
        filename=file.filename,
    )
    return DocxConvertResponse(suggested_name=suggested_name, html_template=html_template)


@router.get("/documents", response_model=dict)
async def list_documents_endpoint(
    doc_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    counterparty_id: UUID | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("documents.read")),
) -> dict:
    items, total = await list_documents(
        db,
        doc_type=doc_type,
        status_filter=status_filter,
        counterparty_id=counterparty_id,
        q=q,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [DocumentOut.model_validate(i) for i in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def create_document_endpoint(
    body: DocumentCreateFromTemplate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.write")),
) -> DocumentOut:
    doc = await create_document_from_template(db, data=body, actor=actor, request=request)
    return DocumentOut.model_validate(doc)


@router.post("/documents/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document_endpoint(
    request: Request,
    doc_type: str = Form(...),
    title: str = Form(...),
    counterparty_id: UUID | None = Form(default=None),
    deal_id: UUID | None = Form(default=None),
    valid_until: date | None = Form(default=None),
    requires_eds: bool = Form(default=False),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.write")),
) -> DocumentOut:
    content = await read_upload_limited(file, MAX_DOCUMENT_BYTES)
    verified_mime = validate_document_upload(content)
    doc = await upload_document_file(
        db,
        doc_type=doc_type,
        title=title,
        file_bytes=content,
        mime_type=verified_mime,
        counterparty_id=counterparty_id,
        deal_id=deal_id,
        valid_until=valid_until,
        requires_eds=requires_eds,
        actor=actor,
        request=request,
    )
    return DocumentOut.model_validate(doc)


@router.get("/documents/{doc_id}", response_model=DocumentOut)
async def get_document_endpoint(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_permissions("documents.read")),
) -> DocumentOut:
    doc = await get_document(db, doc_id)
    return DocumentOut.model_validate(doc)


ARCHIVED_DOC_STATUSES = {"SIGNED", "PARTIALLY_SIGNED", "EXPIRED"}


@router.get("/documents/{doc_id}/download")
async def download_document_endpoint(
    doc_id: UUID,
    stamped: bool = Query(default=True),
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_any_permission("documents.read", "archive.read")),
) -> Response:
    doc = await get_document(db, doc_id)
    perms = set(actor.get_permission_codes())
    if "documents.read" not in perms and doc.status not in ARCHIVED_DOC_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing required permissions: documents.read",
        )
    ver = next((v for v in doc.versions if v.id == doc.current_version_id), None)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No version found")
    key = ver.stamped_s3_key if (stamped and ver.stamped_s3_key) else ver.source_s3_key
    try:
        data = await get_storage().get_bytes(key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file not found") from exc
    ext = "pdf" if ver.mime_type == "application/pdf" else ("png" if ver.mime_type == "image/png" else "jpg")
    disposition = "inline" if ver.mime_type == "application/pdf" else "attachment"
    encoded_name = quote(f"{doc.doc_number}.{ext}")
    return Response(
        content=data,
        media_type=ver.mime_type,
        headers={
            "Content-Disposition": f"{disposition}; filename=\"document.{ext}\"; filename*=UTF-8''{encoded_name}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/documents/{doc_id}/versions", response_model=DocumentOut)
async def add_version_endpoint(
    doc_id: UUID,
    request: Request,
    comment: str | None = Form(default=None),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.write")),
) -> DocumentOut:
    content = await read_upload_limited(file, MAX_DOCUMENT_BYTES)
    verified_mime = validate_document_upload(content)
    doc = await add_document_version(
        db,
        doc_id=doc_id,
        file_bytes=content,
        mime_type=verified_mime,
        comment=comment,
        actor=actor,
        request=request,
    )
    return DocumentOut.model_validate(doc)


@router.post("/documents/{doc_id}/submit-approval", response_model=DocumentOut)
async def submit_approval_endpoint(
    doc_id: UUID,
    request: Request,
    body: SubmitApprovalRequest | None = None,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.submit_approval")),
) -> DocumentOut:
    doc = await submit_for_approval(
        db, doc_id=doc_id, steps=body.steps if body else None, actor=actor, request=request
    )
    return DocumentOut.model_validate(doc)


@router.post("/documents/{doc_id}/approve", response_model=DocumentOut)
async def approve_endpoint(
    doc_id: UUID,
    request: Request,
    body: ApprovalActionRequest | None = None,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.approve")),
) -> DocumentOut:
    doc = await approve_document_step(
        db, doc_id=doc_id, comment=body.comment if body else None, actor=actor, request=request
    )
    return DocumentOut.model_validate(doc)


@router.post("/documents/{doc_id}/request-changes", response_model=DocumentOut)
async def request_changes_endpoint(
    doc_id: UUID,
    request: Request,
    body: ApprovalActionRequest | None = None,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.approve")),
) -> DocumentOut:
    doc = await request_document_changes(
        db, doc_id=doc_id, comment=body.comment if body else None, actor=actor, request=request
    )
    return DocumentOut.model_validate(doc)


@router.get("/archive", response_model=dict)
async def search_archive_endpoint(
    doc_type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    counterparty_id: UUID | None = Query(default=None),
    q: str | None = Query(default=None),
    expiring_in_days: int | None = Query(default=None, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("archive.read")),
) -> dict:
    perms = set(actor.get_permission_codes())
    effective_status = status_filter
    if "documents.read" not in perms:
        if effective_status and effective_status not in ARCHIVED_DOC_STATUSES:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        if not effective_status:
            effective_status = "SIGNED"
    items, total = await list_documents(
        db,
        doc_type=doc_type,
        status_filter=effective_status,
        counterparty_id=counterparty_id,
        q=q,
        expiring_in_days=expiring_in_days,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [DocumentOut.model_validate(i) for i in items],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.delete("/archive/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def soft_delete_archive_endpoint(
    doc_id: UUID,
    body: SoftDeleteRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("archive.soft_delete")),
) -> None:
    await soft_delete_archive_document(
        db, doc_id=doc_id, reason=body.reason, actor=actor, request=request
    )
