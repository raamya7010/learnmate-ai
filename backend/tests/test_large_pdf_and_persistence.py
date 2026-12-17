import pytest
from tests.conftest import make_sample_pdf_bytes


@pytest.mark.asyncio
async def test_large_210_page_pdf_streaming_and_completeness(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "largepdf@example.com", "password": "secret123", "full_name": "Deepak"},
    )
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Generate a 210-page PDF under 2 MB and verify full contiguous indexing
    pdf_bytes = make_sample_pdf_bytes(num_pages=210, include_table_hint=True)
    assert len(pdf_bytes) < 2 * 1024 * 1024

    up = await client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("operating_systems_210p.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Operating Systems 210 Pages", "subject_name": "OS", "sync_index": "true"},
    )
    assert up.status_code == 201
    doc = up.json()
    assert doc["status"] == "ready"
    assert doc["page_count"] == 210
    assert doc["pages_indexed"] == 210
    assert doc["coverage_report"]["pages_indexed"] == 210
    assert doc["coverage_report"]["total_pages"] == 210

    detail = (await client.get(f"/api/documents/{doc['id']}", headers=headers)).json()
    units = detail["units"]
    assert len(units) >= 1
    assert units[0]["page_start"] == 1
    assert units[-1]["page_end"] == 210


@pytest.mark.asyncio
async def test_data_persistence_across_engine_restart(client):
    from httpx import ASGITransport, AsyncClient
    from app.database import engine, init_db
    from app.main import app

    reg = await client.post(
        "/api/auth/register",
        json={"email": "persist@example.com", "password": "secret123", "full_name": "Persist User"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    pdf_bytes = make_sample_pdf_bytes(num_pages=6)
    up = await client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("persist.pdf", pdf_bytes, "application/pdf")},
        data={"title": "Persistence Test PDF", "subject_name": "CN", "sync_index": "true"},
    )
    assert up.status_code == 201
    doc_id = up.json()["id"]

    # Simulate backend server restart by disposing the DB connection pool and re-initializing
    await engine.dispose()
    await init_db()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as fresh_client:
        login = await fresh_client.post(
            "/api/auth/login",
            json={"email": "persist@example.com", "password": "secret123"},
        )
        assert login.status_code == 200
        fresh_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        docs = await fresh_client.get("/api/documents", headers=fresh_headers)
        assert docs.status_code == 200
        assert any(d["id"] == doc_id and d["status"] == "ready" for d in docs.json())

        pdf_stream = await fresh_client.get(f"/api/documents/{doc_id}/file", headers=fresh_headers)
        assert pdf_stream.status_code == 200
        assert pdf_stream.content.startswith(b"%PDF")
