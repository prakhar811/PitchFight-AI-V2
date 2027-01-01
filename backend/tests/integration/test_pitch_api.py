"""Pitch CRUD API tests: ownership enforcement and basic behavior.

Follows the same httpx.AsyncClient + ASGITransport pattern as
test_auth_api.py (see that file's docstring for why TestClient is avoided).
"""

import uuid

import httpx
import pytest
from sqlalchemy import delete

from app.database.postgres import async_session_maker
from app.main import app
from app.models import Pitch, User

PITCH_PAYLOAD = {
    "startup_name": "StudyPlanner AI",
    "problem": "Students struggle to plan study schedules.",
    "target_users": "College students",
    "solution": "An AI planner that adapts daily.",
    "why_ai": "Static planners don't adapt.",
    "traction": "300 signups",
    "competitors": "Notion, Google Calendar",
    "ask": "$25k pre-seed",
}


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def _register_and_login(client: httpx.AsyncClient) -> tuple[uuid.UUID, dict[str, str]]:
    email = f"{uuid.uuid4()}@example.com"
    register = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": "correcthorse123"}
    )
    user_id = uuid.UUID(register.json()["id"])
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": "correcthorse123"}
    )
    token = login.json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


async def _cleanup_user(user_id: uuid.UUID) -> None:
    async with async_session_maker() as session:
        await session.execute(delete(Pitch).where(Pitch.user_id == user_id))
        await session.execute(delete(User).where(User.id == user_id))
        await session.commit()


async def test_create_pitch_requires_auth(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/pitches", json=PITCH_PAYLOAD)
    assert response.status_code == 401


async def test_create_and_get_pitch(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register_and_login(client)
    try:
        created = await client.post("/api/v1/pitches", json=PITCH_PAYLOAD, headers=headers)
        assert created.status_code == 201
        body = created.json()
        assert body["startup_name"] == "StudyPlanner AI"
        assert body["user_id"] == str(user_id)

        fetched = await client.get(f"/api/v1/pitches/{body['id']}", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["id"] == body["id"]
    finally:
        await _cleanup_user(user_id)


async def test_list_pitches_returns_only_own_pitches(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register_and_login(client)
    other_user_id, other_headers = await _register_and_login(client)
    try:
        await client.post("/api/v1/pitches", json=PITCH_PAYLOAD, headers=headers)
        await client.post("/api/v1/pitches", json=PITCH_PAYLOAD, headers=other_headers)

        listed = await client.get("/api/v1/pitches", headers=headers)
        assert listed.status_code == 200
        body = listed.json()
        assert len(body) == 1
        assert body[0]["user_id"] == str(user_id)
    finally:
        await _cleanup_user(user_id)
        await _cleanup_user(other_user_id)


async def test_get_pitch_owned_by_another_user_returns_404(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register_and_login(client)
    other_user_id, other_headers = await _register_and_login(client)
    try:
        created = await client.post("/api/v1/pitches", json=PITCH_PAYLOAD, headers=headers)
        pitch_id = created.json()["id"]

        response = await client.get(f"/api/v1/pitches/{pitch_id}", headers=other_headers)
        assert response.status_code == 404
    finally:
        await _cleanup_user(user_id)
        await _cleanup_user(other_user_id)


async def test_get_nonexistent_pitch_returns_404(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register_and_login(client)
    try:
        response = await client.get(f"/api/v1/pitches/{uuid.uuid4()}", headers=headers)
        assert response.status_code == 404
    finally:
        await _cleanup_user(user_id)


async def test_update_pitch_partial_fields(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register_and_login(client)
    try:
        created = await client.post("/api/v1/pitches", json=PITCH_PAYLOAD, headers=headers)
        pitch_id = created.json()["id"]

        updated = await client.patch(
            f"/api/v1/pitches/{pitch_id}", json={"startup_name": "NewName"}, headers=headers
        )
        assert updated.status_code == 200
        body = updated.json()
        assert body["startup_name"] == "NewName"
        assert body["problem"] == PITCH_PAYLOAD["problem"]
    finally:
        await _cleanup_user(user_id)


async def test_update_pitch_owned_by_another_user_returns_404(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register_and_login(client)
    other_user_id, other_headers = await _register_and_login(client)
    try:
        created = await client.post("/api/v1/pitches", json=PITCH_PAYLOAD, headers=headers)
        pitch_id = created.json()["id"]

        response = await client.patch(
            f"/api/v1/pitches/{pitch_id}", json={"startup_name": "Hijacked"}, headers=other_headers
        )
        assert response.status_code == 404
    finally:
        await _cleanup_user(user_id)
        await _cleanup_user(other_user_id)
