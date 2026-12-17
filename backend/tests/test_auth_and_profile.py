import pytest


@pytest.mark.asyncio
async def test_health_and_auth_profile_flow(client):
    h = await client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    # Register student
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": "student1@example.com",
            "password": "password123",
            "full_name": "Priya Dharshini",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    token = data["access_token"]
    assert data["user"]["email"] == "student1@example.com"

    # Duplicate email blocked
    dup = await client.post(
        "/api/auth/register",
        json={
            "email": "student1@example.com",
            "password": "password123",
            "full_name": "Duplicate",
        },
    )
    assert dup.status_code == 409

    # Update academic profile
    headers = {"Authorization": f"Bearer {token}"}
    prof = await client.put(
        "/api/profile",
        headers=headers,
        json={
            "university": "Anna University",
            "college": "CEG Guindy",
            "department": "CSE",
            "course": "B.E. Computer Science",
            "regulation": "R2021",
            "semester": "5",
            "academic_year": "2026-2027",
            "preferred_language": "Tanglish",
        },
    )
    assert prof.status_code == 200
    pjson = prof.json()
    assert pjson["university"] == "Anna University"
    assert pjson["regulation"] == "R2021"
    assert pjson["preferred_language"] == "Tanglish"

    # Unauthenticated access rejected (clear cookies set by register)
    client.cookies.clear()
    unauth = await client.get("/api/profile")
    assert unauth.status_code == 401
