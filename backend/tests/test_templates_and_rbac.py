import pytest
from httpx import AsyncClient


async def _login(client: AsyncClient, email: str, password: str) -> dict[str, str]:
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_template_edit_and_preview_and_modular_user_permissions(client: AsyncClient) -> None:
    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    # Create two managers
    for idx in (1, 2):
        r = await client.post(
            "/api/v1/users",
            headers=admin_headers,
            json={
                "email": f"mgr{idx}@ag-disinfection.kz",
                "password": "Password123!",
                "full_name": f"Менеджер {idx}",
                "role_codes": ["MANAGER"],
            },
        )
        assert r.status_code == 201, r.text
        if idx == 1:
            mgr1_id = r.json()["id"]
        else:
            mgr2_id = r.json()["id"]

    # By default both managers can list templates, neither can edit templates
    mgr1_headers = await _login(client, "mgr1@ag-disinfection.kz", "Password123!")
    mgr2_headers = await _login(client, "mgr2@ag-disinfection.kz", "Password123!")

    tpl_list_res = await client.get("/api/v1/document-templates", headers=mgr1_headers)
    assert tpl_list_res.status_code == 200
    tpl_id = tpl_list_res.json()[0]["id"]

    forbid_patch = await client.patch(
        f"/api/v1/document-templates/{tpl_id}",
        headers=mgr1_headers,
        json={"name": "Нельзя менять"},
    )
    assert forbid_patch.status_code == 403

    # Admin updates modular permissions:
    # - Manager 1: DENY documents.templates.read (no longer sees templates at all)
    # - Manager 2: ALLOW documents.templates.write (can edit templates)
    deny_res = await client.put(
        f"/api/v1/users/{mgr1_id}/permissions",
        headers=admin_headers,
        json={
            "overrides": [
                {"permission_code": "documents.templates.read", "effect": "DENY"},
            ]
        },
    )
    assert deny_res.status_code == 200, deny_res.text
    assert "documents.templates.read" not in deny_res.json()["permissions"]
    assert deny_res.json()["permission_overrides"] == {"documents.templates.read": "DENY"}

    allow_res = await client.put(
        f"/api/v1/users/{mgr2_id}/permissions",
        headers=admin_headers,
        json={
            "overrides": [
                {"permission_code": "documents.templates.write", "effect": "ALLOW"},
            ]
        },
    )
    assert allow_res.status_code == 200, allow_res.text
    assert "documents.templates.write" in allow_res.json()["permissions"]

    # Re-login managers and verify live access behavior
    mgr1_headers = await _login(client, "mgr1@ag-disinfection.kz", "Password123!")
    mgr2_headers = await _login(client, "mgr2@ag-disinfection.kz", "Password123!")

    blocked = await client.get("/api/v1/document-templates", headers=mgr1_headers)
    assert blocked.status_code == 403

    # Manager 2 can now edit template and preview PDF
    bad_syntax = await client.patch(
        f"/api/v1/document-templates/{tpl_id}",
        headers=mgr2_headers,
        json={"html_template": "<html><body>{{ broken syntax </body></html>"},
    )
    assert bad_syntax.status_code == 400

    edit_ok = await client.patch(
        f"/api/v1/document-templates/{tpl_id}",
        headers=mgr2_headers,
        json={
            "name": "Обновленный шаблон договора",
            "html_template": "<html><body><h1>Договор № {{ doc_number }}</h1><p>{{ title }} — {{ amount_kzt }} KZT</p></body></html>",
        },
    )
    assert edit_ok.status_code == 200, edit_ok.text
    assert edit_ok.json()["name"] == "Обновленный шаблон договора"

    preview_ok = await client.post(
        "/api/v1/document-templates/preview",
        headers=mgr2_headers,
        json={"html_template": edit_ok.json()["html_template"]},
    )
    assert preview_ok.status_code == 200
    assert preview_ok.headers["content-type"] == "application/pdf"
    assert preview_ok.content.startswith(b"%PDF")

    # Permissions list endpoint works for admin
    perms_res = await client.get("/api/v1/permissions", headers=admin_headers)
    assert perms_res.status_code == 200
    codes = {p["code"] for p in perms_res.json()}
    assert {"documents.templates.read", "documents.templates.write"}.issubset(codes)


@pytest.mark.asyncio
async def test_docx_upload_conversion_and_pdf_render(client: AsyncClient) -> None:
    import zipfile
    from io import BytesIO

    admin_headers = await _login(client, "admin@ag-disinfection.kz", "Admin12345!")

    doc_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1"/><w:jc w:val="center"/></w:pPr>
      <w:r><w:t>ДОГОВОР ИЗ WORD № {{ doc_number }}</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:rPr><w:b/></w:rPr><w:t>Заказчик: </w:t></w:r>
      <w:r><w:t>{{ counterparty_</w:t></w:r>
      <w:r><w:t>name }}</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr>
        <w:trPr><w:tblHeader/></w:trPr>
        <w:tc><w:p><w:r><w:t>Услуга</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Сумма</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>{{ title }}</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>{{ amount_kzt }} KZT</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
  </w:body>
</w:document>"""

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))

    res = await client.post(
        "/api/v1/document-templates/convert-docx",
        headers=admin_headers,
        files={
            "file": (
                "Договор_Word.docx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["suggested_name"] == "Договор_Word"
    assert "{{ counterparty_name }}" in payload["html_template"]
    assert "<th>Услуга</th>" in payload["html_template"]

    preview_res = await client.post(
        "/api/v1/document-templates/preview",
        headers=admin_headers,
        json={"html_template": payload["html_template"], "title": "Дезинсекция склада"},
    )
    assert preview_res.status_code == 200
    assert preview_res.content.startswith(b"%PDF")
