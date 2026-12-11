from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.modules.auth.deps import require_permissions
from app.modules.auth.models import User
from app.modules.documents.schemas import DocumentOut
from app.modules.eds.schemas import (
    ExternalSignLinkRequest,
    ExternalSignLinkResponse,
    NcaLayerSignPayloadResponse,
    NcaLayerVerifyRequest,
    PublicSignInfoResponse,
    PublicSignStatusResponse,
    PublicSignUnlockRequest,
    PublicVerifyResponse,
    PublicVerifySignatureOut,
)
from app.modules.eds.service import (
    check_public_sign_status,
    create_external_sign_link,
    get_public_sign_payload,
    prepare_ncalayer_payload,
    unlock_public_sign_payload,
    verify_document_by_hash,
    verify_ncalayer_signature,
)


def _mask_iin(iin: str | None) -> str | None:
    if not iin or len(iin) != 12:
        return iin
    return f"{iin[:4]}******{iin[-2:]}"

router = APIRouter(tags=["eds"])


@router.get("/documents/{doc_id}/sign-payload", response_model=NcaLayerSignPayloadResponse)
async def get_sign_payload_endpoint(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.sign_internal")),
) -> NcaLayerSignPayloadResponse:
    session, doc, ver, pdf_b64 = await prepare_ncalayer_payload(db, doc_id=doc_id, actor=actor)
    return NcaLayerSignPayloadResponse(
        signing_session_id=session.id,
        document_id=doc.id,
        doc_number=doc.doc_number,
        sha256_hash=ver.sha256_hash,
        pdf_base64=pdf_b64,
    )


@router.post("/eds/ncalayer/verify", response_model=DocumentOut)
async def verify_ncalayer_endpoint(
    body: NcaLayerVerifyRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.sign_internal")),
) -> DocumentOut:
    doc = await verify_ncalayer_signature(
        db,
        session_id=body.session_id,
        cms_base64=body.cms_base64,
        actor=actor,
        request=request,
    )
    return DocumentOut.model_validate(doc)


@router.post("/documents/{doc_id}/external-sign-link", response_model=ExternalSignLinkResponse)
async def create_external_sign_link_endpoint(
    doc_id: UUID,
    body: ExternalSignLinkRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permissions("documents.external_sign_link")),
) -> ExternalSignLinkResponse:
    session, raw_token = await create_external_sign_link(
        db,
        doc_id=doc_id,
        signer_type=body.signer_type,
        expected_bin_iin=body.expected_bin_iin,
        signer_name_hint=body.signer_name_hint,
        pin_code=body.pin_code,
        ttl_hours=body.ttl_hours,
        actor=actor,
        request=request,
    )
    return ExternalSignLinkResponse(
        signing_session_id=session.id,
        sign_url=f"{settings.PUBLIC_BASE_URL.rstrip('/')}/sign/{raw_token}",
        token=raw_token,
        expected_bin_iin=body.expected_bin_iin,
        expires_at=session.expires_at,
    )


@router.get("/public/sign/{token}", response_model=PublicSignInfoResponse)
async def public_sign_info_endpoint(
    token: str,
    db: AsyncSession = Depends(get_db),
) -> PublicSignInfoResponse:
    session, doc, pdf_b64, pin_required = await get_public_sign_payload(db, token=token)
    if pin_required:
        return PublicSignInfoResponse(
            pin_required=True,
            document_id=doc.id,
            doc_number=doc.doc_number,
            title="Документ защищён PIN-кодом",
            status=doc.status,
            signer_name_hint=None,
            expires_at=session.expires_at,
        )
    return PublicSignInfoResponse(
        pin_required=False,
        document_id=doc.id,
        doc_number=doc.doc_number,
        title=doc.title,
        status=doc.status,
        signer_name_hint=session.signer_name_hint,
        expected_bin_iin=session.expected_bin_iin,
        sigex_doc_id=session.sigex_doc_id,
        qr_payload_url=session.qr_payload_url,
        pdf_base64=pdf_b64,
        expires_at=session.expires_at,
    )


@router.post("/public/sign/{token}/unlock", response_model=PublicSignInfoResponse)
async def public_sign_unlock_endpoint(
    token: str,
    body: PublicSignUnlockRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PublicSignInfoResponse:
    session, doc, pdf_b64 = await unlock_public_sign_payload(
        db, token=token, pin_code=body.pin_code, request=request
    )
    return PublicSignInfoResponse(
        pin_required=False,
        document_id=doc.id,
        doc_number=doc.doc_number,
        title=doc.title,
        status=doc.status,
        signer_name_hint=session.signer_name_hint,
        expected_bin_iin=session.expected_bin_iin,
        sigex_doc_id=session.sigex_doc_id,
        qr_payload_url=session.qr_payload_url,
        pdf_base64=pdf_b64,
        expires_at=session.expires_at,
    )


@router.get("/public/sign/{token}/status", response_model=PublicSignStatusResponse)
async def public_sign_status_endpoint(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PublicSignStatusResponse:
    session, doc, error = await check_public_sign_status(db, token=token, request=request)
    return PublicSignStatusResponse(
        session_status=session.status,
        document_status=doc.status,
        signed=session.status == "SIGNED",
        verify_hash=doc.verify_hash if session.status == "SIGNED" else None,
        error=error,
    )


@router.get("/public/verify/{verify_hash}", response_model=PublicVerifyResponse)
async def public_verify_endpoint(
    verify_hash: str,
    db: AsyncSession = Depends(get_db),
) -> PublicVerifyResponse:
    doc, ver = await verify_document_by_hash(db, verify_hash=verify_hash)
    return PublicVerifyResponse(
        document_id=doc.id,
        doc_number=doc.doc_number,
        doc_type=doc.doc_type,
        title=doc.title,
        status=doc.status,
        sha256_hash=ver.sha256_hash,
        signatures=[
            PublicVerifySignatureOut(
                signer_type=s.signer_type,
                cert_subject_cn=s.cert_subject_cn,
                cert_iin=_mask_iin(s.cert_iin),
                cert_bin=s.cert_bin,
                cert_serial_number=s.cert_serial_number,
                ocsp_status=s.ocsp_status,
                tsp_timestamp=s.tsp_timestamp,
                signed_at=s.signed_at,
            )
            for s in doc.signatures
            if s.version_id == ver.id
        ],
    )
