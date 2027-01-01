"""Judge persona catalog API tests."""

import httpx
import pytest

from app.main import app
from app.models import JudgePersona


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


async def test_list_judge_personas_requires_no_auth(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/judge-personas")
    assert response.status_code == 200


async def test_list_judge_personas_returns_only_active(
    client: httpx.AsyncClient, judge_persona: JudgePersona
) -> None:
    response = await client.get("/api/v1/judge-personas")
    assert response.status_code == 200
    body = response.json()
    persona_types = {persona["persona_type"] for persona in body}
    assert judge_persona.persona_type in persona_types
    assert all(persona["active"] for persona in body)
