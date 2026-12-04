from io import BytesIO

import pytest
from httpx import AsyncClient
from openpyxl import Workbook

from tests.test_auth_rbac_audit import login_as


def _build_excel_bytes(rows: list[list[object]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["name", "bin_iin", "type", "phone", "email", "address"])
    for r in rows:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_crm_counterparty_objects_deals_and_schedule(client: AsyncClient) -> None:
    admin_data = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

    # Create counterparty
    cp_resp = await client.post(
        "/api/v1/counterparties",
        headers=headers,
        json={
            "type": "LEGAL",
            "name": "ТОО «Астана МедЦентр»",
            "bin_iin": "150540001234",
            "phone": "+77172554433",
            "email": "info@astana-med.kz",
        },
    )
    assert cp_resp.status_code == 201, cp_resp.text
    cp_id = cp_resp.json()["id"]

    # Duplicate BIN fails with 409
    dup_resp = await client.post(
        "/api/v1/counterparties",
        headers=headers,
        json={
            "type": "LEGAL",
            "name": "Дубликат",
            "bin_iin": "150540001234",
        },
    )
    assert dup_resp.status_code == 409

    # Excel import dry_run=True then dry_run=False
    xlsx = _build_excel_bytes(
        [
            ["ТОО «Шымкент Логистик»", "180140009999", "LEGAL", "+77252000111", None, "г. Шымкент"],
            ["ТОО «Дубль»", "150540001234", "LEGAL", None, None, None],
            ["Битый БИН", "123", "LEGAL", None, None, None],
        ]
    )
    preview = await client.post(
        "/api/v1/counterparties/import-excel?dry_run=true",
        headers=headers,
        files={"file": ("clients.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert preview.status_code == 200, preview.text
    pdata = preview.json()
    assert pdata["dry_run"] is True
    assert pdata["imported_count"] == 1
    assert pdata["duplicate_count"] == 1
    assert pdata["invalid_count"] == 1

    commit_imp = await client.post(
        "/api/v1/counterparties/import-excel?dry_run=false",
        headers=headers,
        files={"file": ("clients.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert commit_imp.status_code == 200
    assert commit_imp.json()["imported_count"] == 1

    # Create treatment object
    obj_resp = await client.post(
        "/api/v1/objects",
        headers=headers,
        json={
            "counterparty_id": cp_id,
            "name": "Главный корпус клиники",
            "address": "г. Астана, пр. Кабанбай батыра, 15",
            "object_type": "MEDICAL",
            "area_sqm": "1250.50",
            "service_types": ["DISINFECTION", "DERATIZATION"],
            "frequency": "MONTHLY",
        },
    )
    assert obj_resp.status_code == 201, obj_resp.text
    obj_id = obj_resp.json()["id"]

    # Create deal
    deal_resp = await client.post(
        "/api/v1/deals",
        headers=headers,
        json={
            "title": "Годовое обслуживание клиники",
            "counterparty_id": cp_id,
            "budget_kzt": "1800000.00",
            "object_ids": [obj_id],
        },
    )
    assert deal_resp.status_code == 201, deal_resp.text
    deal = deal_resp.json()
    assert deal["deal_number"].startswith("AG-")
    assert len(deal["objects"]) == 1

    # Move stage to CALCULATION_KP
    move_resp = await client.post(
        f"/api/v1/deals/{deal['id']}/move-stage",
        headers=headers,
        json={"to_stage": "CALCULATION_KP", "comment": "КП отправлено"},
    )
    assert move_resp.status_code == 200
    assert move_resp.json()["stage"] == "CALCULATION_KP"

    # Moving to LOST without loss_reason fails
    bad_lost = await client.post(
        f"/api/v1/deals/{deal['id']}/move-stage",
        headers=headers,
        json={"to_stage": "LOST"},
    )
    assert bad_lost.status_code == 400

    # History shows 2 transitions
    hist = await client.get(f"/api/v1/deals/{deal['id']}/history", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 2

    # Schedule treatment and complete it
    sched_resp = await client.post(
        "/api/v1/treatments/schedule",
        headers=headers,
        json={
            "deal_id": deal["id"],
            "object_id": obj_id,
            "planned_date": "2026-12-10",
            "notes": "Первичная обработка",
        },
    )
    assert sched_resp.status_code == 201
    sched_id = sched_resp.json()["id"]

    done_resp = await client.patch(
        f"/api/v1/treatments/schedule/{sched_id}",
        headers=headers,
        json={"status": "COMPLETED"},
    )
    assert done_resp.status_code == 200
    assert done_resp.json()["completed_at"] is not None
