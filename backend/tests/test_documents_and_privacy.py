import pytest
from tests.conftest import make_sample_pdf_bytes


@pytest.mark.asyncio
async def test_private_pdf_upload_isolation_and_editable_structure(client):
    # Register owner & second user
    r1 = await client.post(
        "/api/auth/register",
        json={"email": "owner@example.com", "password": "secret123", "full_name": "Owner"},
    )
    t1 = r1.json()["access_token"]
    h1 = {"Authorization": f"Bearer {t1}"}

    r2 = await client.post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": "secret123", "full_name": "Other"},
    )
    t2 = r2.json()["access_token"]
    h2 = {"Authorization": f"Bearer {t2}"}

    # Reject non-PDF
    bad = await client.post(
        "/api/documents/upload",
        headers=h1,
        files={"file": ("notes.txt", b"hello", "text/plain")},
        data={"title": "Bad File"},
    )
    assert bad.status_code == 400

    # Reject oversized (>2 MB test limit)
    big = await client.post(
        "/api/documents/upload",
        headers=h1,
        files={"file": ("huge.pdf", b"%PDF-1.4\n" + b"0" * (2 * 1024 * 1024 + 100), "application/pdf")},
        data={"title": "Too Big"},
    )
    assert big.status_code == 413

    # Upload valid 4-page PDF with sync_index=true
    pdf_bytes = make_sample_pdf_bytes(num_pages=4)
    up = await client.post(
        "/api/documents/upload",
        headers=h1,
        files={"file": ("dbms_notes.pdf", pdf_bytes, "application/pdf")},
        data={"title": "DBMS Notes", "subject_name": "Database Management Systems", "sync_index": "true"},
    )
    assert up.status_code == 201
    doc = up.json()
    doc_id = doc["id"]
    assert doc["status"] == "ready"
    assert doc["page_count"] == 4
    assert doc["coverage_report"]["pages_indexed"] == 4

    # Owner can view document structure and stream private PDF
    detail = await client.get(f"/api/documents/{doc_id}", headers=h1)
    assert detail.status_code == 200
    units = detail.json()["units"]
    assert len(units) >= 1

    pdf_stream = await client.get(f"/api/documents/{doc_id}/file", headers=h1)
    assert pdf_stream.status_code == 200
    assert pdf_stream.content.startswith(b"%PDF")

    # Range request works for PDF.js lazy loading
    range_resp = await client.get(
        f"/api/documents/{doc_id}/file",
        headers={**h1, "Range": "bytes=0-100"},
    )
    assert range_resp.status_code == 206
    assert len(range_resp.content) == 101

    # Privacy checks: unauthenticated & other user MUST be blocked
    assert (await client.get(f"/api/documents/{doc_id}/file", headers=h2)).status_code == 404
    assert (await client.get(f"/api/documents/{doc_id}", headers=h2)).status_code == 404
    client.cookies.clear()
    assert (await client.get(f"/api/documents/{doc_id}/file")).status_code == 401

    # Editable structure: student adds a missing topic & edits it
    first_unit_id = units[0]["id"]
    add_topic = await client.post(
        f"/api/documents/{doc_id}/topics",
        headers=h1,
        json={
            "unit_id": first_unit_id,
            "title": "ER Diagram Modeling",
            "subtopics": ["Entities", "Relationships"],
            "page_start": 1,
            "page_end": 2,
        },
    )
    assert add_topic.status_code == 201
    topic_id = add_topic.json()["id"]
    assert add_topic.json()["is_user_edited"] is True

    patch_topic = await client.patch(
        f"/api/documents/{doc_id}/topics/{topic_id}",
        headers=h1,
        json={"title": "Entity-Relationship Modeling"},
    )
    assert patch_topic.status_code == 200
    assert patch_topic.json()["title"] == "Entity-Relationship Modeling"
