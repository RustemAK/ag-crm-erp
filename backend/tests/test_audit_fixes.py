from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.pdf import render_html
from app.modules.billing.models import Invoice
from tests.test_auth_rbac_audit import login_as


@pytest.mark.asyncio
async def test_c1_ssti_and_template_rbac(client: AsyncClient) -> None:
    # SandboxedEnvironment escapes HTML and blocks SSTI dunder access
    rendered = render_html("<p>{{ name }}</p>", {"name": "<script>alert(1)</script>"})
    assert "&lt;script&gt;" in rendered
    assert "<script>" not in rendered

    with pytest.raises(Exception):
        render_html("{{ ''.__class__.__mro__ }}", {})

    admin = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
    await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "mgr_tpl@ag.kz",
            "password": "Password123!",
            "full_name": "Менеджер",
            "role_codes": ["MANAGER"],
        },
    )
    mgr_headers = {
        "Authorization": f"Bearer {(await login_as(client, 'mgr_tpl@ag.kz', 'Password123!'))['access_token']}"
    }
    # Manager cannot create templates (requires settings.write / ADMIN)
    r = await client.post(
        "/api/v1/document-templates",
        headers=mgr_headers,
        json={
            "code": "EVIL",
            "doc_type": "CONTRACT",
            "name": "Evil",
            "html_template": "<html><body>{{ title }}</body></html>",
        },
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_c2_upload_magic_bytes_and_headers(client: AsyncClient) -> None:
    admin = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # Reject HTML/SVG XSS upload even with application/pdf mime spoof
    bad_upload = await client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"doc_type": "OTHER", "title": "XSS"},
        files={"file": ("evil.pdf", b"<svg onload=alert(1)>", "application/pdf")},
    )
    assert bad_upload.status_code == 400

    # Valid PNG downloads as attachment with nosniff
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    ok_png = await client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"doc_type": "OTHER", "title": "Scan PNG"},
        files={"file": ("scan.png", png_bytes, "image/png")},
    )
    assert ok_png.status_code == 201
    dl = await client.get(f"/api/v1/documents/{ok_png.json()['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers.get("x-content-type-options") == "nosniff"
    assert "attachment" in dl.headers.get("content-disposition", "")


def test_c3_production_config_validation() -> None:
    bad = Settings(
        APP_ENV="production",
        DATABASE_URL="postgresql+asyncpg://u:p@db:5432/crm",
        REDIS_URL="redis://:p@redis:6379/0",
        MINIO_ENDPOINT="http://minio:9000",
        MINIO_ROOT_PASSWORD="StrongPassword123",
    )
    with pytest.raises(RuntimeError):
        bad.validate_production_security()

    good = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="a" * 64,
        ONEC_SYNC_API_KEY="super-secret-1c-key-prod",
        DATABASE_URL="postgresql+asyncpg://u:p@db:5432/crm",
        REDIS_URL="redis://:p@redis:6379/0",
        MINIO_ENDPOINT="http://minio:9000",
        MINIO_ROOT_PASSWORD="StrongPassword123",
        OPENROUTER_API_KEY="sk-or-prod-test-key",
    )
    good.validate_production_security()


@pytest.mark.asyncio
async def test_c4_h1_h2_h4_h5_h7_and_medium_fixes(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    admin = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # C-4: Telegram link + webhook binding
    tg_code = (await client.post("/api/v1/auth/telegram-link", headers=admin_headers)).json()["code"]
    wh = await client.post(
        "/api/v1/notifications/telegram/webhook",
        json={"message": {"text": f"/start {tg_code}", "chat": {"id": 123456789}, "from": {"username": "ag_admin"}}},
    )
    assert wh.status_code == 200
    assert wh.json()["status"] == "linked"
    me = (await client.get("/api/v1/auth/me", headers=admin_headers)).json()
    assert me["telegram_linked"] is True

    # H-1: Spoofed leftmost X-Forwarded-For is ignored; rightmost valid IP is recorded
    await client.post(
        "/api/v1/auth/login",
        headers={"X-Forwarded-For": "evil-ip, 198.51.100.77"},
        json={"email": "admin@ag-disinfection.kz", "password": "Admin12345!"},
    )
    logs = (await client.get("/api/v1/audit-logs?action=LOGIN&limit=1", headers=admin_headers)).json()
    assert logs["items"][0]["ip_address"] == "198.51.100.77"

    # H-2: Tasks IDOR + Counterparty requisites RBAC
    await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"email": "m1@ag.kz", "password": "Password123!", "full_name": "M1", "role_codes": ["MANAGER"]},
    )
    await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"email": "acc1@ag.kz", "password": "Password123!", "full_name": "Acc1", "role_codes": ["ACCOUNTANT_LAWYER"]},
    )
    m1_h = {"Authorization": f"Bearer {(await login_as(client, 'm1@ag.kz', 'Password123!'))['access_token']}"}
    acc_h = {"Authorization": f"Bearer {(await login_as(client, 'acc1@ag.kz', 'Password123!'))['access_token']}"}

    admin_task = (
        await client.post("/api/v1/tasks", headers=admin_headers, json={"title": "Задача директора"})
    ).json()
    assert (
        await client.patch(f"/api/v1/tasks/{admin_task['id']}", headers=m1_h, json={"status": "DONE"})
    ).status_code == 403

    cp = (
        await client.post(
            "/api/v1/counterparties",
            headers=m1_h,
            json={"type": "LEGAL", "name": "ТОО Тест", "bin_iin": "200140001111"},
        )
    ).json()
    assert (
        await client.patch(f"/api/v1/counterparties/{cp['id']}", headers=m1_h, json={"bik": "CASPKZKA"})
    ).status_code == 403
    assert (
        await client.patch(f"/api/v1/counterparties/{cp['id']}", headers=acc_h, json={"name": "Хак"})
    ).status_code == 403
    assert (
        await client.patch(f"/api/v1/counterparties/{cp['id']}", headers=acc_h, json={"bik": "CASPKZKA"})
    ).status_code == 200

    # H-4: Expired warehouse batch cannot be issued/written off for treatment
    nom = (
        await client.post(
            "/api/v1/warehouse/nomenclature",
            headers=admin_headers,
            json={
                "sku": "EXP-001",
                "name": "Просроченный реагент",
                "category": "DISINFECTANT",
                "base_unit": "мл",
                "pack_unit": "флакон",
                "pack_to_base_ratio": "1000",
            },
        )
    ).json()
    await client.post(
        "/api/v1/warehouse/batches",
        headers=admin_headers,
        json={
            "nomenclature_id": nom["id"],
            "batch_number": "OLD-BATCH",
            "expiry_date": (date.today() - timedelta(days=2)).isoformat(),
            "pack_qty": "1",
        },
    )
    assert (
        await client.post(
            "/api/v1/warehouse/movements/issue",
            headers=admin_headers,
            json={"nomenclature_id": nom["id"], "qty_base": "100"},
        )
    ).status_code == 400
    assert (
        await client.post(
            "/api/v1/warehouse/movements/write-off",
            headers=admin_headers,
            json={"nomenclature_id": nom["id"], "qty_base": "1000", "movement_type": "WRITE_OFF_EXPIRED"},
        )
    ).status_code == 200

    # H-5: PIN brute-force lockout (5 attempts revokes external sign link)
    tpl_id = (await client.get("/api/v1/document-templates", headers=admin_headers)).json()[0]["id"]
    doc = (
        await client.post(
            "/api/v1/documents",
            headers=admin_headers,
            json={"doc_type": "HR_ORDER", "title": "Приказ", "template_id": tpl_id},
        )
    ).json()
    await client.post(f"/api/v1/documents/{doc['id']}/submit-approval", headers=admin_headers)
    await client.post(f"/api/v1/documents/{doc['id']}/approve", headers=admin_headers)
    await client.post(f"/api/v1/documents/{doc['id']}/approve", headers=admin_headers)
    ext = (
        await client.post(
            f"/api/v1/documents/{doc['id']}/external-sign-link",
            headers=admin_headers,
            json={"signer_type": "FIELD_EMPLOYEE", "expected_bin_iin": "900101300123", "pin_code": "1234"},
        )
    ).json()
    for i in range(4):
        assert (
            await client.post(f"/api/v1/public/sign/{ext['token']}/unlock", json={"pin_code": "9999"})
        ).status_code == 403
    assert (
        await client.post(f"/api/v1/public/sign/{ext['token']}/unlock", json={"pin_code": "9999"})
    ).status_code == 423
    assert (
        await client.post(f"/api/v1/public/sign/{ext['token']}/unlock", json={"pin_code": "1234"})
    ).status_code == 410

    # H-7 & Billing CANCELLED guard
    inv = (
        await client.post(
            "/api/v1/invoices",
            headers=admin_headers,
            json={"counterparty_id": cp["id"], "due_date": date.today().isoformat(), "amount_kzt": "50000"},
        )
    ).json()
    pay_res = await client.post(
        "/api/v1/integrations/1c/payments/sync",
        headers={"X-1C-API-Key": "dev-1c-key"},
        json=[
            {"ref_key": "bad-1", "invoice_number": "NON-EXISTENT", "payment_date": date.today().isoformat(), "amount_kzt": "100"},
            {"ref_key": "ok-1", "invoice_number": inv["invoice_number"], "payment_date": date.today().isoformat(), "amount_kzt": "50000"},
        ],
    )
    assert pay_res.status_code == 200
    assert pay_res.json()["status"] == "PARTIAL"
    assert pay_res.json()["success"] == 1
    assert pay_res.json()["failed"] == 1

    inv_obj = (await db_session.execute(select(Invoice).where(Invoice.invoice_number == inv["invoice_number"]))).scalar_one()
    inv_obj.payment_status = "CANCELLED"
    await db_session.commit()
    assert (
        await client.post(
            f"/api/v1/invoices/{inv['id']}/payments",
            headers=admin_headers,
            json={"payment_date": date.today().isoformat(), "amount_kzt": "100"},
        )
    ).status_code == 400

    # Medium: Admin cannot self-deactivate; changing roles revokes target user's sessions
    assert (
        await client.patch(
            f"/api/v1/users/{admin['user']['id']}",
            headers=admin_headers,
            json={"is_active": False},
        )
    ).status_code == 400

    m1_info = await client.get("/api/v1/auth/me", headers=m1_h)
    m1_id = m1_info.json()["id"]
    await client.patch(
        f"/api/v1/users/{m1_id}",
        headers=admin_headers,
        json={"role_codes": ["MANAGER", "HR"]},
    )
    assert (await client.get("/api/v1/auth/me", headers=m1_h)).status_code == 401

