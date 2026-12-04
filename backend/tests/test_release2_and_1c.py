from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient

from tests.test_auth_rbac_audit import login_as


@pytest.mark.asyncio
async def test_warehouse_fefo_and_hr_and_1c_sync(client: AsyncClient) -> None:
    admin = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # 1. Warehouse: Nomenclature (canister = 5000 ml), two batches, FEFO deduction, auto purchase request
    nom = (
        await client.post(
            "/api/v1/warehouse/nomenclature",
            headers=headers,
            json={
                "sku": "CHEM-001",
                "name": "Дезинфектант Альфа 5л",
                "category": "DISINFECTANT",
                "base_unit": "мл",
                "pack_unit": "канистра",
                "pack_to_base_ratio": "5000",
                "min_stock_base": "4000",
                "default_norm_per_sqm": "10",
            },
        )
    ).json()

    today = date.today()
    b_early = (
        await client.post(
            "/api/v1/warehouse/batches",
            headers=headers,
            json={
                "nomenclature_id": nom["id"],
                "batch_number": "BATCH-EARLY",
                "expiry_date": (today + timedelta(days=20)).isoformat(),
                "pack_qty": "1",
            },
        )
    ).json()
    assert b_early["expiry_status"] == "CRITICAL_30D"
    assert Decimal(b_early["current_qty_base"]) == Decimal("5000")

    b_later = (
        await client.post(
            "/api/v1/warehouse/batches",
            headers=headers,
            json={
                "nomenclature_id": nom["id"],
                "batch_number": "BATCH-LATER",
                "expiry_date": (today + timedelta(days=50)).isoformat(),
                "pack_qty": "1",
            },
        )
    ).json()
    assert b_later["expiry_status"] == "WARNING_60D"

    # Write off 6500 ml -> should exhaust BATCH-EARLY (5000) and take 1500 from BATCH-LATER -> leaving 3500 (< min_stock 4000)
    mvs = (
        await client.post(
            "/api/v1/warehouse/movements/write-off",
            headers=headers,
            json={"nomenclature_id": nom["id"], "qty_base": "6500", "comment": "Обработка объекта"},
        )
    ).json()
    assert len(mvs) == 2

    batches = (await client.get("/api/v1/warehouse/batches", headers=headers)).json()
    early_after = next(b for b in batches if b["batch_number"] == "BATCH-EARLY")
    later_after = next(b for b in batches if b["batch_number"] == "BATCH-LATER")
    assert Decimal(early_after["current_qty_base"]) == Decimal("0")
    assert Decimal(later_after["current_qty_base"]) == Decimal("3500")

    # Auto purchase request was created because 3500 < 4000
    prs = (await client.get("/api/v1/purchase-requests", headers=headers)).json()
    assert len(prs) == 1
    assert prs[0]["trigger_type"] == "AUTO_MIN_STOCK"
    approved_pr = (
        await client.post(f"/api/v1/purchase-requests/{prs[0]['id']}/approve", headers=headers)
    ).json()
    assert approved_pr["status"] == "APPROVED"

    # 2. HR: Field worker + Brigade + Medical record traffic light
    emp = (
        await client.post(
            "/api/v1/hr/employees",
            headers=headers,
            json={
                "employee_category": "FIELD_WORKER",
                "full_name": "Нурлан Беков",
                "iin": "930404300555",
                "phone": "+77021112233",
                "position": "Дезинфектор",
                "hire_date": "2025-01-15",
            },
        )
    ).json()
    brigade = (
        await client.post(
            "/api/v1/hr/brigades",
            headers=headers,
            json={
                "name": "Бригада №1",
                "leader_employee_id": emp["id"],
                "member_employee_ids": [emp["id"]],
            },
        )
    ).json()
    assert len(brigade["member_ids"]) == 1

    med = (
        await client.post(
            "/api/v1/hr/medical-records",
            headers=headers,
            json={
                "employee_id": emp["id"],
                "record_type": "SANITARY_BOOK",
                "document_number": "МК-7788",
                "issued_date": (today - timedelta(days=340)).isoformat(),
                "expiry_date": (today + timedelta(days=25)).isoformat(),
            },
        )
    ).json()
    assert med["expiry_status"] == "CRITICAL_30D"

    # 3. 1C Integration: Counterparties sync + Invoice + Payment sync + Sync logs
    sync_headers = {"X-1C-API-Key": "dev-1c-key"}
    assert (await client.post("/api/v1/integrations/1c/counterparties/sync", json=[])).status_code == 401

    cp_sync = await client.post(
        "/api/v1/integrations/1c/counterparties/sync",
        headers=sync_headers,
        json=[
            {
                "ref_key": "1c-guid-cp-1",
                "code": "00001",
                "type": "LEGAL",
                "name": "ТОО «1С Клиент»",
                "bin_iin": "190940007777",
                "bank_name": "Kaspi Bank",
            }
        ],
    )
    assert cp_sync.status_code == 200
    assert cp_sync.json()["success"] == 1

    # Re-sync same ref_key -> idempotent update, no duplicate
    cp_sync2 = await client.post(
        "/api/v1/integrations/1c/counterparties/sync",
        headers=sync_headers,
        json=[
            {
                "ref_key": "1c-guid-cp-1",
                "code": "00001",
                "type": "LEGAL",
                "name": "ТОО «1С Клиент» (обн.)",
                "bin_iin": "190940007777",
            }
        ],
    )
    assert cp_sync2.status_code == 200
    cps = (await client.get("/api/v1/counterparties?q=190940007777", headers=headers)).json()
    assert cps["total"] == 1
    assert cps["items"][0]["name"] == "ТОО «1С Клиент» (обн.)"

    # Create invoice and pay via 1C sync
    inv = (
        await client.post(
            "/api/v1/invoices",
            headers=headers,
            json={
                "counterparty_id": cps["items"][0]["id"],
                "due_date": (today + timedelta(days=7)).isoformat(),
                "amount_kzt": "150000",
            },
        )
    ).json()

    pay_sync = await client.post(
        "/api/v1/integrations/1c/payments/sync",
        headers=sync_headers,
        json=[
            {
                "ref_key": "1c-guid-pay-1",
                "invoice_number": inv["invoice_number"],
                "payment_date": today.isoformat(),
                "amount_kzt": "150000",
                "reference_number": "ПП-102",
            }
        ],
    )
    assert pay_sync.status_code == 200
    assert pay_sync.json()["success"] == 1

    inv_after = (await client.get(f"/api/v1/invoices/{inv['id']}", headers=headers)).json()
    assert inv_after["payment_status"] == "PAID"

    logs = (await client.get("/api/v1/integrations/1c/sync-logs", headers=headers)).json()
    assert len(logs) >= 3
