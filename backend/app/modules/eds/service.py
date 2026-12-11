import base64
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.pdf import StampSignerInfo, stamp_pdf_with_eds
from app.core.redis import get_redis
from app.core.security import generate_opaque_token, hash_password, hash_token, verify_password
from app.core.storage import get_storage
from app.modules.audit.service import get_client_ip, record_audit
from app.modules.auth.deps import ensure_utc
from app.modules.auth.models import User
from app.modules.crm.models import Counterparty
from app.modules.documents.models import Document, DocumentVersion, EdsSignature, SigningSession
from app.modules.documents.service import get_document
from app.modules.eds.clients import VerifiedCertificate, get_ncanode_client, get_sigex_client

BILATERAL_DOC_TYPES = {"CONTRACT", "ADDENDUM", "AVR", "WAREHOUSE_WAYBILL"}


COUNTERPARTY_BILATERAL_TYPES = {"CONTRACT", "ADDENDUM", "AVR"}


def _update_document_status_after_sign(doc: Document, sigs: list[EdsSignature]) -> str:
    if doc.doc_type not in BILATERAL_DOC_TYPES:
        return "SIGNED"
    signer_types = {s.signer_type for s in sigs}
    if doc.doc_type in COUNTERPARTY_BILATERAL_TYPES:
        if "INTERNAL_USER" in signer_types and "COUNTERPARTY" in signer_types:
            return "SIGNED"
        return "PARTIALLY_SIGNED"
    if "INTERNAL_USER" in signer_types and (
        "COUNTERPARTY" in signer_types or "FIELD_EMPLOYEE" in signer_types
    ):
        return "SIGNED"
    return "PARTIALLY_SIGNED"


def _is_cert_time_valid(cert: VerifiedCertificate, now: datetime) -> bool:
    vf = ensure_utc(cert.valid_from)
    vt = ensure_utc(cert.valid_to)
    if vf is not None and now < vf:
        return False
    if vt is not None and now > vt:
        return False
    return True


def _verify_pin_code(pin_code: str, stored_hash: str) -> bool:
    if stored_hash.startswith("$"):
        return verify_password(pin_code, stored_hash)
    return secrets.compare_digest(hash_token(pin_code), stored_hash)


async def _rebuild_stamped_pdf(
    db: AsyncSession, doc: Document, version: DocumentVersion
) -> None:
    storage = get_storage()
    source_bytes = await storage.get_bytes(version.source_s3_key)
    sigs_res = await db.execute(
        select(EdsSignature)
        .where(EdsSignature.version_id == version.id)
        .order_by(EdsSignature.signed_at.asc())
    )
    sigs = list(sigs_res.scalars().all())
    signer_infos = [
        StampSignerInfo(
            subject_cn=s.cert_subject_cn,
            bin_iin=s.cert_bin or s.cert_iin or "—",
            serial_number=s.cert_serial_number,
            signed_at=s.signed_at,
            ocsp_status=s.ocsp_status,
        )
        for s in sigs
    ]
    verify_url = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/verify/{doc.verify_hash}"
    stamped_bytes = stamp_pdf_with_eds(
        source_bytes,
        verify_url=verify_url,
        doc_number=doc.doc_number,
        signers=signer_infos,
    )
    stamped_key = f"documents/{doc.id}/v{version.version_number}_stamped.pdf"
    await storage.put_bytes(stamped_key, stamped_bytes, "application/pdf")
    version.stamped_s3_key = stamped_key
    doc.status = _update_document_status_after_sign(doc, sigs)


async def _persist_verified_signature(
    db: AsyncSession,
    *,
    doc: Document,
    version: DocumentVersion,
    session: SigningSession,
    cert: VerifiedCertificate,
    cms_base64: str,
    request: Request | None = None,
) -> EdsSignature:
    existing = (
        await db.execute(
            select(EdsSignature).where(EdsSignature.signing_session_id == session.id)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    sig_id = uuid4()
    sig_key = f"signatures/{doc.id}/{sig_id}.cms"
    await get_storage().put_bytes(sig_key, cms_base64.encode("utf-8"), "application/pkcs7-signature")

    sig = EdsSignature(
        id=sig_id,
        document_id=doc.id,
        version_id=version.id,
        signing_session_id=session.id,
        signer_type=session.signer_type,
        signature_format="CMS",
        signature_s3_key=sig_key,
        cert_subject_cn=cert.subject_cn,
        cert_iin=cert.iin,
        cert_bin=cert.bin,
        cert_serial_number=cert.serial_number,
        cert_issuer=cert.issuer,
        cert_valid_from=cert.valid_from,
        cert_valid_to=cert.valid_to,
        ocsp_status=cert.ocsp_status,
        tsp_timestamp=cert.tsp_timestamp,
        ncanode_raw_response=cert.raw_response,
        signed_at=datetime.now(UTC),
        signer_ip=get_client_ip(request),
    )
    db.add(sig)
    session.status = "SIGNED"
    session.completed_at = datetime.now(UTC)
    await db.flush()
    await _rebuild_stamped_pdf(db, doc, version)
    return sig


async def prepare_ncalayer_payload(
    db: AsyncSession, *, doc_id: UUID, actor: User
) -> tuple[SigningSession, Document, DocumentVersion, str]:
    doc = await get_document(db, doc_id)
    if doc.status not in {"APPROVED_FOR_SIGN", "PARTIALLY_SIGNED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document must be APPROVED_FOR_SIGN or PARTIALLY_SIGNED (got {doc.status})",
        )
    ver = next((v for v in doc.versions if v.id == doc.current_version_id), None)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document version missing")

    pdf_bytes = await get_storage().get_bytes(ver.source_s3_key)
    pdf_b64 = base64.b64encode(pdf_bytes).decode("ascii")

    session = SigningSession(
        document_id=doc.id,
        version_id=ver.id,
        signer_type="INTERNAL_USER",
        internal_user_id=actor.id,
        expected_bin_iin=settings.COMPANY_BIN,
        signer_name_hint=actor.full_name,
        channel="NCALAYER",
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(hours=2),
        created_by=actor.id,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session, doc, ver, pdf_b64


async def verify_ncalayer_signature(
    db: AsyncSession,
    *,
    session_id: UUID,
    cms_base64: str,
    actor: User,
    request: Request | None = None,
) -> Document:
    # Step 1: Read session & document without holding DB locks during external NCANode HTTP call
    res = await db.execute(select(SigningSession).where(SigningSession.id == session_id))
    session = res.scalar_one_or_none()
    if session is None or session.channel != "NCALAYER":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signing session not found")
    if session.internal_user_id != actor.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Signing session belongs to another user",
        )
    if session.status != "PENDING" or ensure_utc(session.expires_at) <= datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Signing session expired or closed")

    doc = await get_document(db, session.document_id)
    if doc.status not in {"APPROVED_FOR_SIGN", "PARTIALLY_SIGNED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document status {doc.status} is not ready for signing",
        )
    if doc.current_version_id != session.version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document version changed since signing session was created",
        )
    if doc.doc_type == "HR_ORDER":
        perms = set(actor.get_permission_codes())
        if "hr.orders.sign" not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing required permissions: hr.orders.sign",
            )
    ver = next((v for v in doc.versions if v.id == session.version_id), None)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")

    pdf_bytes = await get_storage().get_bytes(ver.source_s3_key)
    pdf_b64 = base64.b64encode(pdf_bytes).decode("ascii")

    cert = await get_ncanode_client().verify_cms(cms_base64, pdf_b64)
    now = datetime.now(UTC)
    if not cert.valid or cert.ocsp_status != "GOOD" or not _is_cert_time_valid(cert, now):
        await record_audit(
            db,
            action="EDS_VERIFICATION_FAILED",
            entity_type="document",
            entity_id=doc.id,
            user_id=actor.id,
            request=request,
            details={"ocsp_status": cert.ocsp_status, "valid": cert.valid},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Certificate verification failed (OCSP: {cert.ocsp_status})",
        )

    # Check BIN matches our company and optional actor IIN; fail-closed if certificate has neither
    has_identity = bool(cert.bin or cert.iin)
    bin_mismatch = bool(settings.COMPANY_BIN and cert.bin and cert.bin != settings.COMPANY_BIN)
    iin_mismatch = bool(actor.iin and cert.iin and cert.iin != actor.iin)
    no_company_or_actor_match = bool(
        settings.COMPANY_BIN and not cert.bin and (not actor.iin or cert.iin != actor.iin)
    )
    if not has_identity or bin_mismatch or iin_mismatch or no_company_or_actor_match:
        await record_audit(
            db,
            action="EDS_BIN_IIN_MISMATCH",
            entity_type="document",
            entity_id=doc.id,
            user_id=actor.id,
            request=request,
            details={
                "expected_bin": settings.COMPANY_BIN,
                "expected_iin": actor.iin,
                "cert_bin": cert.bin,
                "cert_iin": cert.iin,
            },
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Certificate BIN/IIN does not match company or signer IIN",
        )

    # Step 2: Acquire row locks in consistent order (Document -> SigningSession) for atomic write
    locked_doc_res = await db.execute(
        select(Document).where(Document.id == doc.id).with_for_update()
    )
    doc = locked_doc_res.scalar_one()
    locked_sess_res = await db.execute(
        select(SigningSession).where(SigningSession.id == session_id).with_for_update()
    )
    session = locked_sess_res.scalar_one()
    if session.status != "PENDING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Signing session already processed")
    if doc.current_version_id != session.version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document version changed during signing",
        )
    dup_sig = (
        await db.execute(
            select(EdsSignature.id).where(
                EdsSignature.version_id == ver.id,
                EdsSignature.signer_type == session.signer_type,
            )
        )
    ).scalar_one_or_none()
    if dup_sig is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document version is already signed by this signer type",
        )

    await _persist_verified_signature(
        db,
        doc=doc,
        version=ver,
        session=session,
        cert=cert,
        cms_base64=cms_base64,
        request=request,
    )
    await record_audit(
        db,
        action="DOCUMENT_SIGNED_NCALAYER",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"cert_cn": cert.subject_cn, "serial": cert.serial_number, "doc_status": doc.status},
    )
    doc_id = doc.id
    await db.commit()
    db.expire(doc)
    return await get_document(db, doc_id)


async def create_external_sign_link(
    db: AsyncSession,
    *,
    doc_id: UUID,
    signer_type: str,
    expected_bin_iin: str,
    signer_name_hint: str | None,
    pin_code: str | None,
    ttl_hours: int | None,
    actor: User,
    request: Request | None = None,
) -> tuple[SigningSession, str]:
    doc = await get_document(db, doc_id)
    if doc.status not in {"APPROVED_FOR_SIGN", "PARTIALLY_SIGNED"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document status {doc.status} is not ready for signing",
        )
    if doc.current_version_id is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No document version")

    if signer_type == "COUNTERPARTY" and doc.counterparty_id is not None:
        cp_res = await db.execute(
            select(Counterparty.bin_iin).where(Counterparty.id == doc.counterparty_id)
        )
        cp_bin = cp_res.scalar_one_or_none()
        if cp_bin and cp_bin != expected_bin_iin:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="expected_bin_iin must match the document counterparty BIN/IIN",
            )

    raw_token = generate_opaque_token(32)
    hours = ttl_hours or settings.EXTERNAL_SIGN_LINK_TTL_HOURS
    session = SigningSession(
        document_id=doc.id,
        version_id=doc.current_version_id,
        signer_type=signer_type,
        expected_bin_iin=expected_bin_iin,
        signer_name_hint=signer_name_hint,
        channel="EGOV_MOBILE_QR",
        token_hash=hash_token(raw_token),
        pin_code_hash=hash_password(pin_code) if pin_code else None,
        status="PENDING",
        expires_at=datetime.now(UTC) + timedelta(hours=hours),
        created_by=actor.id,
    )
    db.add(session)
    await db.flush()
    await record_audit(
        db,
        action="EXTERNAL_SIGN_LINK_CREATED",
        entity_type="document",
        entity_id=doc.id,
        user_id=actor.id,
        request=request,
        details={"expected_bin_iin": expected_bin_iin, "signer_type": signer_type},
    )
    await db.commit()
    await db.refresh(session)
    return session, raw_token


async def _get_public_session(
    db: AsyncSession, token: str, *, for_update: bool = False
) -> SigningSession:
    stmt = select(SigningSession).where(SigningSession.token_hash == hash_token(token))
    if for_update:
        stmt = stmt.with_for_update()
    res = await db.execute(stmt)
    session = res.scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signing link not found")
    if ensure_utc(session.expires_at) <= datetime.now(UTC) and session.status in {"PENDING", "IN_PROGRESS"}:
        session.status = "EXPIRED"
        await db.commit()
    if session.status in {"EXPIRED", "REVOKED"}:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=f"Signing link is {session.status}")
    return session


async def _prepare_unlocked_public_payload(
    db: AsyncSession, session: SigningSession, doc: Document
) -> str:
    ver = next((v for v in doc.versions if v.id == session.version_id), None)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")

    key = ver.stamped_s3_key or ver.source_s3_key
    pdf_bytes = await get_storage().get_bytes(key)
    pdf_b64 = base64.b64encode(pdf_bytes).decode("ascii")

    if not session.sigex_doc_id and session.status == "PENDING":
        qr_res = await get_sigex_client().register_qr_signing(
            doc_title=f"{doc.doc_number}: {doc.title}",
            data_base64=base64.b64encode(await get_storage().get_bytes(ver.source_s3_key)).decode("ascii"),
        )
        session.sigex_doc_id = qr_res.sigex_doc_id
        session.qr_payload_url = qr_res.qr_payload_url
        session.status = "IN_PROGRESS"
        await db.commit()
        await db.refresh(session)

    return pdf_b64


async def get_public_sign_payload(
    db: AsyncSession, *, token: str
) -> tuple[SigningSession, Document, str | None, bool]:
    session = await _get_public_session(db, token, for_update=True)
    doc = await get_document(db, session.document_id)
    if session.pin_code_hash:
        return session, doc, None, True

    pdf_b64 = await _prepare_unlocked_public_payload(db, session, doc)
    return session, doc, pdf_b64, False


async def unlock_public_sign_payload(
    db: AsyncSession, *, token: str, pin_code: str, request: Request | None = None
) -> tuple[SigningSession, Document, str]:
    session = await _get_public_session(db, token, for_update=True)
    doc = await get_document(db, session.document_id)

    if session.pin_code_hash:
        redis = await get_redis()
        fail_key = f"sign:pin_fail:{session.id}"
        if not _verify_pin_code(pin_code, session.pin_code_hash):
            fails = await redis.incr(fail_key)
            await redis.expire(fail_key, 3600)
            if fails >= 5:
                session.status = "REVOKED"
                await record_audit(
                    db,
                    action="EXTERNAL_SIGN_PIN_LOCKED",
                    entity_type="signing_session",
                    entity_id=session.id,
                    actor_type="EXTERNAL_SIGNER",
                    request=request,
                    details={"attempts": fails},
                )
                await db.commit()
                raise HTTPException(
                    status_code=status.HTTP_423_LOCKED,
                    detail="Signing link revoked due to too many invalid PIN attempts",
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid PIN code",
            )
        await redis.delete(fail_key)

    pdf_b64 = await _prepare_unlocked_public_payload(db, session, doc)
    return session, doc, pdf_b64


async def check_public_sign_status(
    db: AsyncSession, *, token: str, request: Request | None = None
) -> tuple[SigningSession, Document, str | None]:
    # Read without holding locks during external SIGEX / NCANode HTTP calls
    session = await _get_public_session(db, token, for_update=False)
    doc = await get_document(db, session.document_id)

    if session.status == "SIGNED":
        return session, doc, None
    if session.status == "REJECTED":
        return session, doc, "Certificate BIN/IIN mismatch"
    if not session.sigex_doc_id:
        return session, doc, None

    sigex_status = await get_sigex_client().check_qr_status(session.sigex_doc_id)
    if not sigex_status.signed or not sigex_status.cms_base64:
        return session, doc, None

    ver = next((v for v in doc.versions if v.id == session.version_id), None)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version missing")

    source_bytes = await get_storage().get_bytes(ver.source_s3_key)
    source_b64 = base64.b64encode(source_bytes).decode("ascii")
    cert = await get_ncanode_client().verify_cms(sigex_status.cms_base64, source_b64)

    now = datetime.now(UTC)
    if not cert.valid or cert.ocsp_status != "GOOD" or not _is_cert_time_valid(cert, now):
        session.status = "REJECTED"
        await record_audit(
            db,
            action="EDS_SIGEX_VERIFY_FAILED",
            entity_type="document",
            entity_id=doc.id,
            actor_type="EXTERNAL_SIGNER",
            request=request,
            details={"ocsp_status": cert.ocsp_status},
        )
        await db.commit()
        return session, doc, f"Certificate invalid ({cert.ocsp_status})"

    expected = session.expected_bin_iin
    if expected and cert.bin != expected and cert.iin != expected:
        session.status = "REJECTED"
        await record_audit(
            db,
            action="EDS_SIGEX_BIN_IIN_MISMATCH",
            entity_type="document",
            entity_id=doc.id,
            actor_type="EXTERNAL_SIGNER",
            request=request,
            details={"expected": expected, "cert_bin": cert.bin, "cert_iin": cert.iin},
        )
        await db.commit()
        return session, doc, f"Document must be signed with BIN/IIN {expected}"

    # Lock Document -> SigningSession before persisting verified external signature
    doc = (
        await db.execute(select(Document).where(Document.id == doc.id).with_for_update())
    ).scalar_one()
    session = await _get_public_session(db, token, for_update=True)
    if session.status == "SIGNED":
        return session, doc, None

    await _persist_verified_signature(
        db,
        doc=doc,
        version=ver,
        session=session,
        cert=cert,
        cms_base64=sigex_status.cms_base64,
        request=request,
    )
    await record_audit(
        db,
        action="DOCUMENT_SIGNED_SIGEX",
        entity_type="document",
        entity_id=doc.id,
        actor_type="EXTERNAL_SIGNER",
        request=request,
        details={"cert_cn": cert.subject_cn, "cert_bin": cert.bin, "cert_iin": cert.iin},
    )
    doc_id = doc.id
    await db.commit()
    db.expire(doc)
    refreshed_doc = await get_document(db, doc_id)
    return session, refreshed_doc, None


async def verify_document_by_hash(
    db: AsyncSession, *, verify_hash: str
) -> tuple[Document, DocumentVersion]:
    res = await db.execute(
        select(Document).where(Document.verify_hash == verify_hash, Document.deleted_at.is_(None))
    )
    doc = res.scalar_one_or_none()
    if doc is None or doc.status not in {"PARTIALLY_SIGNED", "SIGNED", "EXPIRED"}:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    ver = next((v for v in doc.versions if v.id == doc.current_version_id), None)
    if ver is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")
    return doc, ver
