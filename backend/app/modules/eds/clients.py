from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from fastapi import HTTPException, status

from app.core.config import settings


@dataclass
class VerifiedCertificate:
    valid: bool
    subject_cn: str
    iin: str | None
    bin: str | None
    serial_number: str
    issuer: str | None
    valid_from: datetime | None
    valid_to: datetime | None
    ocsp_status: str
    tsp_timestamp: datetime | None
    raw_response: dict[str, Any]


@dataclass
class SigexQrSession:
    sigex_doc_id: str
    qr_payload_url: str


@dataclass
class SigexStatusResult:
    signed: bool
    cms_base64: str | None = None


class NCANodeProtocol(Protocol):
    async def verify_cms(self, cms_base64: str, data_base64: str) -> VerifiedCertificate: ...


class SigexProtocol(Protocol):
    async def register_qr_signing(
        self, *, doc_title: str, data_base64: str
    ) -> SigexQrSession: ...
    async def check_qr_status(self, sigex_doc_id: str) -> SigexStatusResult: ...


class HttpNCANodeClient:
    async def verify_cms(self, cms_base64: str, data_base64: str) -> VerifiedCertificate:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    f"{settings.NCANODE_URL.rstrip('/')}/cms/verify",
                    json={
                        "cms": cms_base64,
                        "data": data_base64,
                        "revocationCheck": ["OCSP"],
                        "tsp": True,
                    },
                )
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"NCANode service unavailable or rejected request: {exc}",
            ) from exc

        signers = payload.get("signers")
        if not isinstance(signers, list) or not signers:
            return VerifiedCertificate(
                valid=False,
                subject_cn="Unknown",
                iin=None,
                bin=None,
                serial_number="UNKNOWN",
                issuer="",
                valid_from=None,
                valid_to=None,
                ocsp_status="UNKNOWN",
                tsp_timestamp=None,
                raw_response=payload,
            )
        first = signers[0] or {}
        cert = first.get("certificate") or first
        subject = cert.get("subject") or {}
        ocsp = first.get("ocsp") or {}
        tsp = first.get("tsp") or {}
        return VerifiedCertificate(
            valid=bool(payload.get("valid", False)),
            subject_cn=subject.get("commonName") or cert.get("subjectCn") or "Unknown",
            iin=subject.get("iin") or cert.get("iin"),
            bin=subject.get("bin") or cert.get("bin"),
            serial_number=str(cert.get("serialNumber") or "UNKNOWN"),
            issuer=str(cert.get("issuer") or ""),
            valid_from=_parse_dt(cert.get("validFrom")),
            valid_to=_parse_dt(cert.get("validTo")),
            ocsp_status=str(ocsp.get("status") or "UNKNOWN"),
            tsp_timestamp=_parse_dt(tsp.get("genTime")) or datetime.now(UTC),
            raw_response=payload,
        )


class HttpSigexClient:
    async def register_qr_signing(
        self, *, doc_title: str, data_base64: str
    ) -> SigexQrSession:
        if not settings.SIGEX_API_TOKEN and settings.is_dev_or_test:
            return SigexQrSession(
                sigex_doc_id="dev-sigex-preview",
                qr_payload_url=f"{settings.PUBLIC_BASE_URL.rstrip('/')}/sign-dev-preview",
            )
        headers = {}
        if settings.SIGEX_API_TOKEN:
            headers["Authorization"] = f"Bearer {settings.SIGEX_API_TOKEN}"
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    f"{settings.SIGEX_API_BASE_URL.rstrip('/')}/egovQr",
                    headers=headers,
                    json={"description": doc_title, "data": data_base64},
                )
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"SIGEX API unavailable or rejected request: {exc}",
            ) from exc
        doc_id = payload.get("documentId")
        if not doc_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"SIGEX API returned unexpected response: {payload}",
            )
        return SigexQrSession(
            sigex_doc_id=str(doc_id),
            qr_payload_url=str(payload.get("eGovMobileLaunchLink") or payload.get("qrUrl") or ""),
        )

    async def check_qr_status(self, sigex_doc_id: str) -> SigexStatusResult:
        if sigex_doc_id == "dev-sigex-preview" and settings.is_dev_or_test:
            return SigexStatusResult(signed=False)
        headers = {}
        if settings.SIGEX_API_TOKEN:
            headers["Authorization"] = f"Bearer {settings.SIGEX_API_TOKEN}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{settings.SIGEX_API_BASE_URL.rstrip('/')}/egovQr/{sigex_doc_id}",
                    headers=headers,
                )
                resp.raise_for_status()
                payload = resp.json()
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"SIGEX status check failed: {exc}",
            ) from exc
        signatures = payload.get("signatures") or []
        if signatures:
            return SigexStatusResult(signed=True, cms_base64=signatures[0].get("signature"))
        return SigexStatusResult(signed=False)


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


_ncanode_client: NCANodeProtocol = HttpNCANodeClient()
_sigex_client: SigexProtocol = HttpSigexClient()


def get_ncanode_client() -> NCANodeProtocol:
    return _ncanode_client


def set_ncanode_client(client: NCANodeProtocol) -> None:
    global _ncanode_client
    _ncanode_client = client


def get_sigex_client() -> SigexProtocol:
    return _sigex_client


def set_sigex_client(client: SigexProtocol) -> None:
    global _sigex_client
    _sigex_client = client
