from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pdf import _safe_weasyprint_url_fetcher
from app.core.storage import LocalStorageBackend
from app.modules.auth.models import User
from app.modules.billing.models import Invoice
from app.modules.crm.models import Counterparty
from app.modules.eds.clients import HttpNCANodeClient


async def _login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _fake_completion(text: str = "OK"):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text, tool_calls=[]))])


class _StubClient:
    def __init__(self, text: str = "OK") -> None:
        self._text = text
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        return _fake_completion(self._text)


@pytest.mark.asyncio
async def test_ai_idor_and_chat_rbac_blocked(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    # Create HR user (no CRM write, no billing/docs read)
    r = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "hr_sec@ag-disinfection.kz",
            "password": "Password123!",
            "full_name": "HR Security Test",
            "role_codes": ["HR"],
        },
    )
    assert r.status_code == 201
    hr_headers = await _login(client, "hr_sec@ag-disinfection.kz", "Password123!")

    # 1) HR cannot call /ai/chat (creates CRM leads)
    chat_resp = await client.post(
        "/api/v1/ai/chat",
        headers=hr_headers,
        json={"message": "Создай лид"},
    )
    assert chat_resp.status_code == 403

    # 2) Forging foreign session_id with colon (e.g. staff:<admin_id> or tg:123) is rejected with 400
    monkeypatch.setattr("app.modules.ai.service.create_openrouter_client", lambda: _StubClient())
    idor_resp = await client.post(
        "/api/v1/ai/assistant",
        headers=hr_headers,
        json={"message": "Повтори историю", "session_id": "staff:00000000-0000-0000-0000-000000000001"},
    )
    assert idor_resp.status_code == 400

    idor_reset = await client.post(
        "/api/v1/ai/reset",
        headers=hr_headers,
        json={"session_id": "tg:123456"},
    )
    assert idor_reset.status_code == 400


@pytest.mark.asyncio
async def test_document_version_locked_after_approval_and_route_validated(
    client: AsyncClient,
) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")
    await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "mgr_sec@ag-disinfection.kz",
            "password": "Password123!",
            "full_name": "Manager Sec",
            "role_codes": ["MANAGER"],
        },
    )
    await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "wh_sec@ag-disinfection.kz",
            "password": "Password123!",
            "full_name": "Warehouse Sec",
            "role_codes": ["WAREHOUSE"],
        },
    )
    mgr_headers = await _login(client, "mgr_sec@ag-disinfection.kz", "Password123!")
    wh_headers = await _login(client, "wh_sec@ag-disinfection.kz", "Password123!")

    # Create a DRAFT contract
    tpls = (await client.get("/api/v1/document-templates", headers=admin_headers)).json()
    contract_tpl = next(t for t in tpls if t["doc_type"] == "CONTRACT")
    doc_resp = await client.post(
        "/api/v1/documents",
        headers=mgr_headers,
        json={
            "template_id": contract_tpl["id"],
            "doc_type": "CONTRACT",
            "title": "Секретный черновик договора",
            "amount_kzt": "100000",
        },
    )
    assert doc_resp.status_code == 201, doc_resp.text
    doc_id = doc_resp.json()["id"]

    # WAREHOUSE cannot see DRAFT in /archive or download it
    arch = await client.get("/api/v1/archive", headers=wh_headers)
    assert arch.status_code == 200
    assert all(item["id"] != doc_id for item in arch.json()["items"])
    dl = await client.get(f"/api/v1/documents/{doc_id}/download", headers=wh_headers)
    assert dl.status_code == 403

    # Empty ApprovalStepInput rejected with 422
    bad_step = await client.post(
        f"/api/v1/documents/{doc_id}/submit-approval",
        headers=mgr_headers,
        json={"steps": [{"step_order": 1}]},
    )
    assert bad_step.status_code == 422

    # Manager cannot submit a CONTRACT route omitting DIRECTOR
    bypass_route = await client.post(
        f"/api/v1/documents/{doc_id}/submit-approval",
        headers=mgr_headers,
        json={"steps": [{"step_order": 1, "approver_role_code": "ACCOUNTANT_LAWYER"}]},
    )
    assert bypass_route.status_code == 400

    # Valid submit -> IN_APPROVAL -> uploading new version must be blocked
    ok_submit = await client.post(
        f"/api/v1/documents/{doc_id}/submit-approval",
        headers=mgr_headers,
    )
    assert ok_submit.status_code == 200

    tamper = await client.post(
        f"/api/v1/documents/{doc_id}/versions",
        headers=mgr_headers,
        files={"file": ("tampered.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF", "application/pdf")},
    )
    assert tamper.status_code == 400


@pytest.mark.asyncio
async def test_cancelled_invoice_can_be_viewed_and_storage_blocks_traversal(
    client: AsyncClient, db_session: AsyncSession, tmp_path: Path
) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    admin_user = (
        await db_session.execute(select(User).where(User.email == "admin@ag-disinfection.kz"))
    ).scalar_one()
    cp = Counterparty(type="LEGAL", name="ТОО Тест Отмена", bin_iin="250140009999")
    db_session.add(cp)
    await db_session.flush()
    inv = Invoice(
        invoice_number="INV-CANCEL-1",
        counterparty_id=cp.id,
        issue_date=date.today(),
        due_date=date.today() + timedelta(days=5),
        amount_kzt=Decimal("50000.00"),
        paid_amount_kzt=Decimal("0.00"),
        payment_status="CANCELLED",
        created_by=admin_user.id,
    )
    db_session.add(inv)
    await db_session.commit()

    # GET /invoices/{id} must succeed for CANCELLED invoice
    get_resp = await client.get(f"/api/v1/invoices/{inv.id}", headers=admin_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["payment_status"] == "CANCELLED"

    # Storage path traversal checks
    storage = LocalStorageBackend(base_dir=tmp_path)
    with pytest.raises(ValueError):
        await storage.get_bytes("..\\secret.txt")
    with pytest.raises(ValueError):
        await storage.get_bytes("C:\\Windows\\win.ini")

    # WeasyPrint URL fetcher blocks file:// and http://
    with pytest.raises(ValueError):
        _safe_weasyprint_url_fetcher("file:///etc/passwd")
    with pytest.raises(ValueError):
        _safe_weasyprint_url_fetcher("http://169.254.169.254/latest/meta-data/")


@pytest.mark.asyncio
async def test_ncanode_fail_closed_without_ocsp(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeResp:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"valid": True, "signers": [{"certificate": {"subject": {"commonName": "Test"}}}]}

    class _FakeHttp:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, *args, **kwargs):
            return _FakeResp()

    monkeypatch.setattr("app.modules.eds.clients.httpx.AsyncClient", lambda **kw: _FakeHttp())
    cert = await HttpNCANodeClient().verify_cms("Y21z", "ZGF0YQ==")
    assert cert.ocsp_status == "UNKNOWN"
