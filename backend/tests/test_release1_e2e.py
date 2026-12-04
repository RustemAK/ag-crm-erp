import base64
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from httpx import AsyncClient
from pypdf import PdfReader

from app.core.config import settings
from app.modules.eds.clients import (
    SigexQrSession,
    SigexStatusResult,
    VerifiedCertificate,
    set_ncanode_client,
    set_sigex_client,
)
from tests.test_auth_rbac_audit import login_as


class FakeNCANodeClient:
    def __init__(self, cert: VerifiedCertificate) -> None:
        self.cert = cert

    async def verify_cms(self, cms_base64: str, data_base64: str) -> VerifiedCertificate:
        return self.cert


class FakeSigexClient:
    def __init__(self) -> None:
        self.signed = False
        self.cms_base64 = base64.b64encode(b"FAKE_CMS_SIGEX").decode("ascii")

    async def register_qr_signing(self, *, doc_title: str, data_base64: str) -> SigexQrSession:
        return SigexQrSession(
            sigex_doc_id="sigex-doc-123",
            qr_payload_url="https://mgovsign.page.link/?link=sigex-doc-123",
        )

    async def check_qr_status(self, sigex_doc_id: str) -> SigexStatusResult:
        return SigexStatusResult(signed=self.signed, cms_base64=self.cms_base64 if self.signed else None)


@pytest.mark.asyncio
async def test_release1_full_e2e_flow(client: AsyncClient) -> None:
    admin = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # Create Accountant/Lawyer, Manager, and Director users
    for email, name, iin, role in [
        ("manager@ag.kz", "Менеджер Алия", "920202400111", "MANAGER"),
        ("lawyer@ag.kz", "Юрист Марат", "880303300222", "ACCOUNTANT_LAWYER"),
        ("director@ag.kz", "Директор Ерлан", "800101300333", "DIRECTOR"),
    ]:
        r = await client.post(
            "/api/v1/users",
            headers=admin_headers,
            json={
                "email": email,
                "password": "Password123!",
                "full_name": name,
                "iin": iin,
                "role_codes": [role],
            },
        )
        assert r.status_code == 201, r.text

    mgr_headers = {"Authorization": f"Bearer {(await login_as(client, 'manager@ag.kz', 'Password123!'))['access_token']}"}
    law_headers = {"Authorization": f"Bearer {(await login_as(client, 'lawyer@ag.kz', 'Password123!'))['access_token']}"}
    dir_headers = {"Authorization": f"Bearer {(await login_as(client, 'director@ag.kz', 'Password123!'))['access_token']}"}

    # 1. Manager creates counterparty, object, and deal
    cp = (
        await client.post(
            "/api/v1/counterparties",
            headers=mgr_headers,
            json={"type": "LEGAL", "name": "ТОО «МегаМолл»", "bin_iin": "160840005555"},
        )
    ).json()
    obj = (
        await client.post(
            "/api/v1/objects",
            headers=mgr_headers,
            json={
                "counterparty_id": cp["id"],
                "name": "ТРЦ МегаМолл",
                "address": "г. Алматы",
                "object_type": "HORECA",
                "area_sqm": "5000",
                "frequency": "MONTHLY",
            },
        )
    ).json()
    deal = (
        await client.post(
            "/api/v1/deals",
            headers=mgr_headers,
            json={
                "title": "Договор дератизации ТРЦ",
                "counterparty_id": cp["id"],
                "budget_kzt": "600000",
                "object_ids": [obj["id"]],
            },
        )
    ).json()

    # 2. Manager creates CONTRACT from seeded template
    templates = (await client.get("/api/v1/document-templates", headers=mgr_headers)).json()
    contract_tpl = next(t for t in templates if t["code"] == "CONTRACT_DEFAULT")
    doc = (
        await client.post(
            "/api/v1/documents",
            headers=mgr_headers,
            json={
                "doc_type": "CONTRACT",
                "title": "Договор на дератизацию и дезинсекцию",
                "template_id": contract_tpl["id"],
                "counterparty_id": cp["id"],
                "deal_id": deal["id"],
                "object_id": obj["id"],
                "amount_kzt": "600000",
                "valid_until": (datetime.now(UTC).date() + timedelta(days=10)).isoformat(),
            },
        )
    ).json()
    assert doc["status"] == "DRAFT"
    assert len(doc["versions"]) == 1

    # 3. Submit for approval -> Lawyer requests changes -> v2 uploaded -> Approved by Lawyer & Director
    sub = await client.post(f"/api/v1/documents/{doc['id']}/submit-approval", headers=mgr_headers)
    assert sub.status_code == 200
    assert sub.json()["status"] == "IN_APPROVAL"

    chg = await client.post(
        f"/api/v1/documents/{doc['id']}/request-changes",
        headers=law_headers,
        json={"comment": "Уточнить периодичность"},
    )
    assert chg.status_code == 200
    assert chg.json()["status"] == "CHANGES_REQUESTED"

    # Upload v2 using v1 bytes
    v1_bytes = (await client.get(f"/api/v1/documents/{doc['id']}/download?stamped=false", headers=mgr_headers)).content
    v2_resp = await client.post(
        f"/api/v1/documents/{doc['id']}/versions",
        headers=mgr_headers,
        data={"comment": "Исправлено"},
        files={"file": ("v2.pdf", v1_bytes, "application/pdf")},
    )
    assert v2_resp.status_code == 200
    assert len(v2_resp.json()["versions"]) == 2

    assert (await client.post(f"/api/v1/documents/{doc['id']}/submit-approval", headers=mgr_headers)).json()["status"] == "IN_APPROVAL"
    assert (await client.post(f"/api/v1/documents/{doc['id']}/approve", headers=law_headers)).json()["status"] == "IN_APPROVAL"
    approved = (await client.post(f"/api/v1/documents/{doc['id']}/approve", headers=dir_headers)).json()
    assert approved["status"] == "APPROVED_FOR_SIGN"

    # 4. Director signs via NCALayer; verify BIN mismatch check first
    payload = (await client.get(f"/api/v1/documents/{doc['id']}/sign-payload", headers=dir_headers)).json()
    set_ncanode_client(
        FakeNCANodeClient(
            VerifiedCertificate(
                valid=True,
                subject_cn="Чужой Директор",
                iin="999999999999",
                bin="000000000000",
                serial_number="BAD-SERIAL",
                issuer="НУЦ РК",
                valid_from=datetime.now(UTC) - timedelta(days=10),
                valid_to=datetime.now(UTC) + timedelta(days=300),
                ocsp_status="GOOD",
                tsp_timestamp=datetime.now(UTC),
                raw_response={"valid": True},
            )
        )
    )
    bad_sign = await client.post(
        "/api/v1/eds/ncalayer/verify",
        headers=dir_headers,
        json={"session_id": payload["signing_session_id"], "cms_base64": base64.b64encode(b"FAKE_BAD_CMS").decode()},
    )
    assert bad_sign.status_code == 403

    # Valid Director certificate
    set_ncanode_client(
        FakeNCANodeClient(
            VerifiedCertificate(
                valid=True,
                subject_cn="Директор Ерлан",
                iin="800101300333",
                bin=settings.COMPANY_BIN,
                serial_number="DIR-CERT-001",
                issuer="НУЦ РК",
                valid_from=datetime.now(UTC) - timedelta(days=10),
                valid_to=datetime.now(UTC) + timedelta(days=300),
                ocsp_status="GOOD",
                tsp_timestamp=datetime.now(UTC),
                raw_response={"valid": True},
            )
        )
    )
    dir_signed = await client.post(
        "/api/v1/eds/ncalayer/verify",
        headers=dir_headers,
        json={"session_id": payload["signing_session_id"], "cms_base64": base64.b64encode(b"DIR_CMS").decode()},
    )
    assert dir_signed.status_code == 200, dir_signed.text
    assert dir_signed.json()["status"] == "PARTIALLY_SIGNED"

    # 5. Manager issues external sign link with PIN -> Counterparty signs via SIGEX QR
    ext_link = (
        await client.post(
            f"/api/v1/documents/{doc['id']}/external-sign-link",
            headers=mgr_headers,
            json={
                "signer_type": "COUNTERPARTY",
                "expected_bin_iin": "160840005555",
                "signer_name_hint": "Директор ТОО МегаМолл",
                "pin_code": "5555",
            },
        )
    ).json()
    token = ext_link["token"]

    sigex_fake = FakeSigexClient()
    set_sigex_client(sigex_fake)

    # PIN required on GET (hides PDF/QR), wrong PIN rejected on POST /unlock, valid PIN unlocks
    locked_info = (await client.get(f"/api/v1/public/sign/{token}")).json()
    assert locked_info["pin_required"] is True
    assert locked_info["pdf_base64"] is None

    bad_unlock = await client.post(
        f"/api/v1/public/sign/{token}/unlock", json={"pin_code": "0000"}
    )
    assert bad_unlock.status_code == 403

    pub_info = await client.post(
        f"/api/v1/public/sign/{token}/unlock", json={"pin_code": "5555"}
    )
    assert pub_info.status_code == 200
    assert pub_info.json()["pin_required"] is False
    assert pub_info.json()["sigex_doc_id"] == "sigex-doc-123"

    # Counterparty completes signing in eGov Mobile
    sigex_fake.signed = True
    set_ncanode_client(
        FakeNCANodeClient(
            VerifiedCertificate(
                valid=True,
                subject_cn="Иванов И.И.",
                iin="850505300444",
                bin="160840005555",
                serial_number="CP-CERT-002",
                issuer="НУЦ РК",
                valid_from=datetime.now(UTC) - timedelta(days=10),
                valid_to=datetime.now(UTC) + timedelta(days=300),
                ocsp_status="GOOD",
                tsp_timestamp=datetime.now(UTC),
                raw_response={"valid": True},
            )
        )
    )
    poll = await client.get(f"/api/v1/public/sign/{token}/status")
    assert poll.status_code == 200
    assert poll.json()["signed"] is True
    assert poll.json()["document_status"] == "SIGNED"

    # 6. Public QR verification & stamped PDF download
    verify = (await client.get(f"/api/v1/public/verify/{doc['verify_hash']}")).json()
    assert verify["status"] == "SIGNED"
    assert len(verify["signatures"]) == 2
    assert verify["signatures"][1]["cert_iin"] == "8505******44"

    stamped_pdf = (await client.get(f"/api/v1/documents/{doc['id']}/download?stamped=true", headers=mgr_headers)).content
    reader = PdfReader(BytesIO(stamped_pdf))
    assert len(reader.pages) >= 2  # Original + EDS Verification Sheet

    # 7. Archive search & Soft Delete (Admin only)
    arch = (await client.get("/api/v1/archive?expiring_in_days=30", headers=mgr_headers)).json()
    assert arch["total"] >= 1

    assert (
        await client.request(
            "DELETE",
            f"/api/v1/archive/{doc['id']}",
            headers=mgr_headers,
            json={"reason": "Попытка менеджера"},
        )
    ).status_code == 403

    # 8. Billing: Invoice + Partial & Full Payment
    inv = (
        await client.post(
            "/api/v1/invoices",
            headers=mgr_headers,
            json={
                "counterparty_id": cp["id"],
                "deal_id": deal["id"],
                "contract_doc_id": doc["id"],
                "due_date": (datetime.now(UTC).date() + timedelta(days=5)).isoformat(),
                "amount_kzt": "600000",
            },
        )
    ).json()
    assert inv["payment_status"] == "UNPAID"

    p1 = (
        await client.post(
            f"/api/v1/invoices/{inv['id']}/payments",
            headers=law_headers,
            json={"payment_date": datetime.now(UTC).date().isoformat(), "amount_kzt": "200000"},
        )
    ).json()
    assert p1["payment_status"] == "PARTIALLY_PAID"

    p2 = (
        await client.post(
            f"/api/v1/invoices/{inv['id']}/payments",
            headers=law_headers,
            json={"payment_date": datetime.now(UTC).date().isoformat(), "amount_kzt": "400000"},
        )
    ).json()
    assert p2["payment_status"] == "PAID"

    # 9. Tasks + Checklist + Executive Dashboard
    task = (
        await client.post(
            "/api/v1/tasks",
            headers=dir_headers,
            json={
                "title": "Проконтролировать первый выезд",
                "priority": "HIGH",
                "checklist": [{"title": "Проверить пропуск"}],
            },
        )
    ).json()
    assert len(task["checklist"]) == 1
    t_done = (
        await client.patch(
            f"/api/v1/tasks/{task['id']}",
            headers=dir_headers,
            json={"status": "DONE"},
        )
    ).json()
    assert t_done["status"] == "DONE"

    dash = (await client.get("/api/v1/dashboard/executive", headers=dir_headers)).json()
    assert dash["expiring_contracts_14d"] >= 1
    assert float(dash["active_pipeline_budget_kzt"]) >= 600000
