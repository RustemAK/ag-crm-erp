from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import UserSession


async def login_as(client: AsyncClient, email: str, password: str) -> dict:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_healthcheck(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_admin_login_me_and_audit(client: AsyncClient) -> None:
    data = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    assert data["access_token"]
    assert "ADMIN" in data["user"]["roles"]
    assert "archive.soft_delete" in data["user"]["permissions"]

    token = data["access_token"]
    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "admin@ag-disinfection.kz"

    audit_resp = await client.get(
        "/api/v1/audit-logs?action=LOGIN",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert audit_resp.status_code == 200
    assert audit_resp.json()["total"] >= 1


@pytest.mark.asyncio
async def test_failed_login_lockout(client: AsyncClient) -> None:
    for _ in range(5):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@ag-disinfection.kz", "password": "wrong-password"},
        )
        assert resp.status_code == 401

    locked_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@ag-disinfection.kz", "password": "Admin12345!"},
    )
    assert locked_resp.status_code in (423, 429)


@pytest.mark.asyncio
async def test_session_refresh_and_idle_timeout(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")

    # Refresh succeeds while active
    refresh_resp = await client.post("/api/v1/auth/refresh")
    assert refresh_resp.status_code == 200
    new_token = refresh_resp.json()["access_token"]
    assert new_token

    # Simulate inactivity past SESSION_IDLE_TIMEOUT_MINUTES
    from app.core.config import settings

    res = await db_session.execute(select(UserSession))
    session = res.scalar_one()
    session.last_activity_at = datetime.now(UTC) - timedelta(
        minutes=settings.SESSION_IDLE_TIMEOUT_MINUTES + 1
    )
    await db_session.commit()

    expired_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_token}"},
    )
    assert expired_me.status_code == 401

    expired_refresh = await client.post("/api/v1/auth/refresh")
    assert expired_refresh.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_session(client: AsyncClient) -> None:
    data = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    token = data["access_token"]

    logout_resp = await client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 204

    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 401


@pytest.mark.asyncio
async def test_multi_role_rbac_and_lang_switch(client: AsyncClient) -> None:
    admin_data = await login_as(client, "admin@ag-disinfection.kz", "Admin12345!")
    admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

    create_resp = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": "combo@ag-disinfection.kz",
            "password": "UserPass123!",
            "full_name": "Айгуль Сериковна",
            "iin": "900101300123",
            "phone": "+77011234567",
            "preferred_lang": "ru",
            "role_codes": ["MANAGER", "HR"],
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    assert sorted(created["roles"]) == ["HR", "MANAGER"]
    assert "crm.deals.write" in created["permissions"]
    assert "hr.write" in created["permissions"]
    assert "audit.read" not in created["permissions"]

    # Login as combo user
    combo_data = await login_as(client, "combo@ag-disinfection.kz", "UserPass123!")
    combo_headers = {"Authorization": f"Bearer {combo_data['access_token']}"}

    # Forbidden to read audit logs or create users
    assert (await client.get("/api/v1/audit-logs", headers=combo_headers)).status_code == 403
    assert (await client.get("/api/v1/users", headers=combo_headers)).status_code == 403

    # Allowed to switch language to Kazakh
    pref_resp = await client.patch(
        "/api/v1/auth/me/preferences",
        headers=combo_headers,
        json={"preferred_lang": "kk"},
    )
    assert pref_resp.status_code == 200
    assert pref_resp.json()["preferred_lang"] == "kk"
