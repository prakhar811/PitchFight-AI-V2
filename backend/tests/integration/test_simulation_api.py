"""End-to-end simulation API tests against the real FastAPI app, real
PostgreSQL, and isolated test Mongo/Redis (same fixtures as
test_simulation_service.py). The AI layer is fully replaced via
app.dependency_overrides with a scripted FakeModelClient-style client —
no test here calls Modal, vLLM, or the internet.
"""

import uuid
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete

from app.ai.model_client import ModelClient
from app.ai.model_errors import (
    ModelConfigurationError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.model_router import ModelRouter
from app.ai.orchestrator import AIOrchestrator
from app.ai.schemas import ModelRequest, ModelResponse
from app.api.deps import get_ai_orchestrator
from app.database.mongo import get_conversations_collection
from app.database.postgres import async_session_maker
from app.database.redis import get_redis_client
from app.main import app
from app.models import Pitch, ScorecardType, SimulationSession, User
from app.repositories.judge_persona_repository import JudgePersonaRepository
from app.repositories.pitch_repository import PitchRepository
from app.repositories.score_repository import ScoreRepository

# ---------------------------------------------------------------------------
# Scripted AI responses, keyed by PromptTask value (read from
# ModelRequest.metadata["task"], set by build_prompt/build_model_request).
# One client instance can therefore serve an entire multi-task workflow.
# ---------------------------------------------------------------------------

_BATTLE_JSON = (
    '{"question": "Why does this need AI?", "attack_tag": "Market Size", '
    '"is_follow_up": false, "expected_evidence": []}'
)
_RETRY_JSON = '{"feedback": "Better, with a real number now.", "improved": true, "remaining_gap": null}'
_DEAL_NEGOTIATION_JSON = '{"response": "That is too rich for this stage.", "decision": "REJECT", "negotiation_tag": "equity"}'

_STRONG_PITCH_DIMS = (
    '{{"clarity": {{"score": {s}, "reason": "x", "evidence": []}}, '
    '"problem_understanding": {{"score": {s}, "reason": "x", "evidence": []}}, '
    '"market_awareness": {{"score": {s}, "reason": "x", "evidence": []}}, '
    '"differentiation": {{"score": {s}, "reason": "x", "evidence": []}}, '
    '"business_model": {{"score": {s}, "reason": "x", "evidence": []}}, '
    '"objection_handling": {{"score": {s}, "reason": "x", "evidence": []}}}}'
)


def _pitch_scoring_json(score: int) -> str:
    return f'{{"dimensions": {_STRONG_PITCH_DIMS.format(s=score)}, "strengths": [], "weaknesses": [], "feedback": null}}'


_DEAL_DIMS_JSON = (
    '{"anchoring": {"score": 60, "reason": "x", "evidence": []}, '
    '"evidence": {"score": 60, "reason": "x", "evidence": []}, '
    '"concession_control": {"score": 60, "reason": "x", "evidence": []}, '
    '"alternatives": {"score": 60, "reason": "x", "evidence": []}, '
    '"value_articulation": {"score": 60, "reason": "x", "evidence": []}, '
    '"closing": {"score": 60, "reason": "x", "evidence": []}}'
)
_DEAL_SCORING_JSON = f'{{"dimensions": {_DEAL_DIMS_JSON}, "strengths": [], "weaknesses": [], "feedback": null}}'


class _ScriptedModelClient(ModelClient):
    """Returns a canned JSON response chosen by the request's task
    metadata, so one client can drive an entire multi-task workflow test.
    `fail_tasks` lets a single request in a multi-AI-call action (e.g.
    deal negotiate-then-score) succeed for one task and fail for another."""

    def __init__(
        self, responses: dict[str, str], fail_tasks: dict[str, type[Exception]] | None = None
    ) -> None:
        self._responses = responses
        self._fail_tasks = fail_tasks or {}
        self.requests: list[ModelRequest] = []

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        task = request.metadata.get("task", "")
        if task in self._fail_tasks:
            raise self._fail_tasks[task](f"Simulated failure for task {task}")
        content = self._responses.get(task)
        if content is None:
            raise AssertionError(f"No scripted AI response configured for task {task!r}")
        return ModelResponse(content=content, provider="scripted", model="scripted-v1")


def _default_responses(pitch_score: int = 70) -> dict[str, str]:
    return {
        "BATTLE_QUESTION": _BATTLE_JSON,
        "BATTLE_FOLLOWUP": _BATTLE_JSON,
        "RETRY_FEEDBACK": _RETRY_JSON,
        "DEAL_NEGOTIATION": _DEAL_NEGOTIATION_JSON,
        "PITCH_SCORING": _pitch_scoring_json(pitch_score),
        "DEAL_SCORING": _DEAL_SCORING_JSON,
    }


def _override_ai(
    responses: dict[str, str] | None = None,
    *,
    fail_with: type[Exception] | None = None,
    fail_tasks: dict[str, type[Exception]] | None = None,
) -> None:
    router = ModelRouter(default_alias="scripted")
    if fail_with is not None:
        client: ModelClient = _FailingClient(fail_with)
    else:
        client = _ScriptedModelClient(responses or _default_responses(), fail_tasks=fail_tasks)
    router.register("scripted", client)
    app.dependency_overrides[get_ai_orchestrator] = lambda: AIOrchestrator(router)


class _FailingClient(ModelClient):
    def __init__(self, exc_type: type[Exception]) -> None:
        self._exc_type = exc_type

    async def generate(self, request: ModelRequest) -> ModelResponse:
        raise self._exc_type("Simulated failure")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
async def client(mongo_conversations_collection, redis_test_client):
    app.dependency_overrides[get_conversations_collection] = lambda: mongo_conversations_collection
    app.dependency_overrides[get_redis_client] = lambda: redis_test_client
    _override_ai()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def judge_persona():
    """A real seeded persona (app/database/seed_judge_personas.py) — unlike
    conftest.py's own `judge_persona` fixture (a random "test_xxx"
    persona_type used by SimulationService tests that never call
    PromptBuilder), this one must resolve to an actual persona prompt
    resource (app/ai/prompts/personas/skeptical_vc_v1.md) since these tests
    exercise the real AIOrchestrator -> PromptBuilder path."""
    async with async_session_maker() as session:
        persona = await JudgePersonaRepository(session).get_active_by_persona_type("skeptical_vc")
    assert persona is not None, "expected 'skeptical_vc' to be seeded — run app/database/seed_judge_personas.py"
    return persona


def _unique_email() -> str:
    return f"{uuid.uuid4()}@example.com"


async def _register(client: httpx.AsyncClient) -> tuple[uuid.UUID, dict[str, str]]:
    email = _unique_email()
    response = await client.post("/api/v1/auth/register", json={"email": email, "password": "correcthorse123"})
    assert response.status_code == 201
    user_id = uuid.UUID(response.json()["id"])

    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correcthorse123"})
    token = login.json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


async def _create_pitch(user_id: uuid.UUID) -> Pitch:
    async with async_session_maker() as session:
        pitch = await PitchRepository(session).create(
            user_id=user_id,
            startup_name="StudyPlanner AI",
            problem="Students struggle to plan study schedules.",
            target_users="College students",
            solution="An AI planner that adapts daily.",
            why_ai="Static planners don't adapt.",
            traction="300 signups",
            competitors="Notion, Google Calendar",
            ask="$25k pre-seed",
        )
        await session.commit()
        await session.refresh(pitch)
        return pitch


async def _cleanup(user_id: uuid.UUID, mongo_conversations_collection, redis_test_client) -> None:
    async with async_session_maker() as session:
        await session.execute(delete(SimulationSession).where(SimulationSession.user_id == user_id))
        await session.execute(delete(Pitch).where(Pitch.user_id == user_id))
        await session.execute(delete(User).where(User.id == user_id))
        await session.commit()
    await mongo_conversations_collection.delete_many({})


async def _start_simulation(
    client: httpx.AsyncClient, headers: dict[str, str], pitch_id: uuid.UUID, judge_persona
) -> dict:
    response = await client.post(
        "/api/v1/simulations",
        headers=headers,
        json={
            "pitch_id": str(pitch_id),
            "persona_type": judge_persona.persona_type,
            "difficulty": "INVESTOR",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


BATTLE_ANSWER = "We have 500 paying users and grew 20% month over month."


async def _finish_battle(client: httpx.AsyncClient, headers: dict[str, str], simulation_id: str) -> dict:
    """Submit answers until the battle ends and PITCH gets scored."""
    last = {}
    for _ in range(6):
        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": BATTLE_ANSWER},
        )
        assert response.status_code == 200, response.text
        last = response.json()
    return last


# ---------------------------------------------------------------------------
# START
# ---------------------------------------------------------------------------


async def test_start_requires_auth(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/simulations",
        json={"pitch_id": str(uuid.uuid4()), "persona_type": "skeptical_vc", "difficulty": "PRACTICE"},
    )
    assert response.status_code == 401


async def test_start_valid_returns_first_judge_question(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        body = await _start_simulation(client, headers, pitch.id, judge_persona)

        assert body["simulation"]["current_phase"] == "PITCH_BATTLE"
        assert body["simulation"]["status"] == "ACTIVE"
        assert body["simulation"]["battle_round_count"] == 1
        assert body["judge_question"]["question"] == "Why does this need AI?"
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_simulation_state_exposes_persona_and_pitch_snapshot_for_hard_refresh(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    """A hard refresh on any /arena/* route has no client-side wizard state
    left — the frontend needs persona_type and the immutable pitch_snapshot
    straight from GET /simulations/{id} to render the judge and pitch notes
    at all (see docs/Design/FRONTEND_V2_DESIGN_SYSTEM.md)."""
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        fetched = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert fetched.status_code == 200
        state = fetched.json()
        assert state["pitch_id"] == str(pitch.id)
        assert state["persona_type"] == judge_persona.persona_type
        assert state["pitch_snapshot"]["startup_name"] == "StudyPlanner AI"
        assert state["pitch_snapshot"]["problem"] == "Students struggle to plan study schedules."
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_start_with_nonexistent_pitch_returns_404(client: httpx.AsyncClient, judge_persona) -> None:
    user_id, headers = await _register(client)
    try:
        response = await client.post(
            "/api/v1/simulations",
            headers=headers,
            json={"pitch_id": str(uuid.uuid4()), "persona_type": judge_persona.persona_type, "difficulty": "PRACTICE"},
        )
        assert response.status_code == 404
    finally:
        async with async_session_maker() as session:
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()


async def test_start_with_another_users_pitch_returns_404(client: httpx.AsyncClient, judge_persona) -> None:
    owner_id, _ = await _register(client)
    pitch = await _create_pitch(owner_id)
    attacker_id, attacker_headers = await _register(client)
    try:
        response = await client.post(
            "/api/v1/simulations",
            headers=attacker_headers,
            json={"pitch_id": str(pitch.id), "persona_type": judge_persona.persona_type, "difficulty": "PRACTICE"},
        )
        assert response.status_code == 404
    finally:
        async with async_session_maker() as session:
            await session.execute(delete(Pitch).where(Pitch.id == pitch.id))
            await session.execute(delete(User).where(User.id.in_([owner_id, attacker_id])))
            await session.commit()


async def test_start_with_unknown_persona_type_returns_404(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        response = await client.post(
            "/api/v1/simulations",
            headers=headers,
            json={"pitch_id": str(pitch.id), "persona_type": "does-not-exist", "difficulty": "PRACTICE"},
        )
        assert response.status_code == 404
    finally:
        async with async_session_maker() as session:
            await session.execute(delete(Pitch).where(Pitch.user_id == user_id))
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()


async def test_start_with_invalid_difficulty_returns_422(
    client: httpx.AsyncClient, judge_persona
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        response = await client.post(
            "/api/v1/simulations",
            headers=headers,
            json={"pitch_id": str(pitch.id), "persona_type": judge_persona.persona_type, "difficulty": "NOT_REAL"},
        )
        assert response.status_code == 422
    finally:
        async with async_session_maker() as session:
            await session.execute(delete(Pitch).where(Pitch.user_id == user_id))
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()


# ---------------------------------------------------------------------------
# FETCH
# ---------------------------------------------------------------------------


async def test_fetch_own_simulation_succeeds(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        response = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert response.status_code == 200
        assert response.json()["id"] == simulation_id
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_fetch_another_users_simulation_returns_404(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    owner_id, owner_headers = await _register(client)
    pitch = await _create_pitch(owner_id)
    started = await _start_simulation(client, owner_headers, pitch.id, judge_persona)
    simulation_id = started["simulation"]["id"]

    other_id, other_headers = await _register(client)
    try:
        response = await client.get(f"/api/v1/simulations/{simulation_id}", headers=other_headers)
        assert response.status_code == 404
    finally:
        await _cleanup(owner_id, mongo_conversations_collection, redis_test_client)
        async with async_session_maker() as session:
            await session.execute(delete(User).where(User.id == other_id))
            await session.commit()


async def test_fetch_nonexistent_simulation_returns_404(client: httpx.AsyncClient) -> None:
    user_id, headers = await _register(client)
    try:
        response = await client.get(f"/api/v1/simulations/{uuid.uuid4()}", headers=headers)
        assert response.status_code == 404
    finally:
        async with async_session_maker() as session:
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()


# ---------------------------------------------------------------------------
# ANSWER
# ---------------------------------------------------------------------------


async def test_answer_persists_founder_and_judge_events(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "We have 500 paying users and grew 20% month over month."},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["judge_question"]["question"] == "Why does this need AI?"
        assert body["simulation"]["battle_round_count"] == 2

        conversation = await client.get(f"/api/v1/simulations/{simulation_id}/conversation", headers=headers)
        event_types = [e["event_type"] for e in conversation.json()["events"]]
        assert "founder_answer" in event_types
        assert event_types.count("judge_question") == 2
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_answer_in_wrong_phase_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)  # now in RETRY

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "Another answer after the battle ended."},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_answer_on_completed_simulation_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=20))  # keeps deal NOT_AVAILABLE
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)

        complete = await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)
        assert complete.status_code == 200, complete.text

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "Trying to answer a completed simulation."},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# RETRY
# ---------------------------------------------------------------------------


async def test_valid_retry_returns_feedback(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)  # now in RETRY

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/retry",
            headers=headers,
            json={"original_answer": BATTLE_ANSWER, "retry_answer": "We have 500 paying users."},
        )
        assert response.status_code == 200, response.text
        assert response.json()["feedback"]["improved"] is True
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_retry_before_battle_ends_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/retry",
            headers=headers,
            json={"original_answer": "x", "retry_answer": "y"},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# DEAL
# ---------------------------------------------------------------------------


async def test_deal_negotiation_and_finalization(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=70))  # deal becomes AVAILABLE
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)

        negotiate = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "I'll offer 5% equity for $50k.", "finalize": False},
        )
        assert negotiate.status_code == 200, negotiate.text
        assert negotiate.json()["judge_response"]["response"]
        assert negotiate.json()["simulation"]["current_phase"] == "DEAL"

        finalize = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Final terms: 7% equity for $50k.", "finalize": True},
        )
        assert finalize.status_code == 200, finalize.text
        body = finalize.json()
        assert body["deal_scorecard"]["scorecard_type"] == "DEAL"
        assert body["final_scorecard"]["scorecard_type"] == "FINAL"
        assert body["final_scorecard"]["basis"] == "PITCH_AND_DEAL"
        assert body["simulation"]["status"] == "COMPLETED"
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_deal_when_not_available_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=10))  # deal stays NOT_AVAILABLE
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Let's negotiate.", "finalize": False},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_deal_before_battle_ends_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Too early.", "finalize": False},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# COMPLETE
# ---------------------------------------------------------------------------


async def test_complete_pitch_only(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=20))  # NOT_AVAILABLE
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)

        response = await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["final_scorecard"]["basis"] == "PITCH_ONLY"
        assert Decimal(body["final_scorecard"]["overall_score"]) == Decimal("20.00")
        assert body["simulation"]["status"] == "COMPLETED"
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_duplicate_completion_is_idempotent(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=20))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)

        first = await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)
        assert first.status_code == 200
        second = await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)
        assert second.status_code == 200
        assert second.json()["already_completed"] is True
        assert second.json()["final_scorecard"]["id"] == first.json()["final_scorecard"]["id"]
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_complete_without_any_pitch_score_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        response = await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_retry_on_completed_simulation_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=20))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)
        await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/retry",
            headers=headers,
            json={"original_answer": "x", "retry_answer": "y"},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_deal_on_completed_simulation_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=20))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)
        await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)

        response = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Too late.", "finalize": False},
        )
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_complete_while_deal_in_progress_returns_409(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=70))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)
        await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Negotiating...", "finalize": False},
        )

        response = await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)
        assert response.status_code == 409
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# OWNERSHIP (Phase 15 covered START/FETCH; this fills in the rest of the
# mutating/reading surface — none of it should ever be reachable cross-user)
# ---------------------------------------------------------------------------


async def test_other_user_cannot_read_conversation_or_scorecards(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    owner_id, owner_headers = await _register(client)
    other_id, other_headers = await _register(client)
    try:
        pitch = await _create_pitch(owner_id)
        started = await _start_simulation(client, owner_headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        conversation = await client.get(
            f"/api/v1/simulations/{simulation_id}/conversation", headers=other_headers
        )
        assert conversation.status_code == 404

        scorecards = await client.get(
            f"/api/v1/simulations/{simulation_id}/scorecards", headers=other_headers
        )
        assert scorecards.status_code == 404
    finally:
        await _cleanup(owner_id, mongo_conversations_collection, redis_test_client)
        await _cleanup(other_id, mongo_conversations_collection, redis_test_client)


async def test_other_user_cannot_mutate_session(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    owner_id, owner_headers = await _register(client)
    other_id, other_headers = await _register(client)
    try:
        pitch = await _create_pitch(owner_id)
        _override_ai(_default_responses(pitch_score=70))
        started = await _start_simulation(client, owner_headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        # Not-owner cannot answer while it's actually in PITCH_BATTLE.
        answer = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=other_headers,
            json={"answer": "Trying to hijack this session."},
        )
        assert answer.status_code == 404

        await _finish_battle(client, owner_headers, simulation_id)  # now RETRY, deal AVAILABLE

        retry = await client.post(
            f"/api/v1/simulations/{simulation_id}/retry",
            headers=other_headers,
            json={"original_answer": "x", "retry_answer": "y"},
        )
        assert retry.status_code == 404

        deal = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=other_headers,
            json={"message": "Trying to negotiate someone else's deal.", "finalize": False},
        )
        assert deal.status_code == 404

        complete = await client.post(
            f"/api/v1/simulations/{simulation_id}/complete", headers=other_headers
        )
        assert complete.status_code == 404

        # None of the above actually mutated the owner's session.
        owner_state = await client.get(f"/api/v1/simulations/{simulation_id}", headers=owner_headers)
        assert owner_state.json()["status"] == "ACTIVE"
        assert owner_state.json()["current_phase"] == "RETRY"
    finally:
        await _cleanup(owner_id, mongo_conversations_collection, redis_test_client)
        await _cleanup(other_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# HISTORY
# ---------------------------------------------------------------------------


async def test_history_only_returns_current_users_simulations(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    other_id, other_headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)

        other_pitch = await _create_pitch(other_id)
        other_started = await _start_simulation(client, other_headers, other_pitch.id, judge_persona)

        response = await client.get("/api/v1/simulations", headers=headers)
        assert response.status_code == 200
        ids = [item["id"] for item in response.json()["items"]]
        assert started["simulation"]["id"] in ids
        assert other_started["simulation"]["id"] not in ids
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)
        await _cleanup(other_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# CONVERSATION
# ---------------------------------------------------------------------------


async def test_conversation_events_are_ordered_by_sequence(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "We have 500 paying users and grew 20% month over month."},
        )

        response = await client.get(f"/api/v1/simulations/{simulation_id}/conversation", headers=headers)
        assert response.status_code == 200
        events = response.json()["events"]
        sequences = [e["sequence"] for e in events]
        assert sequences == sorted(sequences)
        assert len(events) == 3  # judge_question, founder_answer, judge_question
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_conversation_has_no_mongo_object_id_and_repeated_reads_do_not_mutate_it(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "We have 500 paying users and grew 20% month over month."},
        )

        first = await client.get(f"/api/v1/simulations/{simulation_id}/conversation", headers=headers)
        second = await client.get(f"/api/v1/simulations/{simulation_id}/conversation", headers=headers)
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()  # reading twice is not itself a mutation

        for event in first.json()["events"]:
            assert "_id" not in event
            assert set(event.keys()) <= {
                "sequence",
                "phase",
                "event_type",
                "role",
                "content",
                "round",
                "input_mode",
                "metadata",
                "created_at",
            }
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# SCORECARDS
# ---------------------------------------------------------------------------


async def test_scorecards_reflect_only_whats_been_computed(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        before = await client.get(f"/api/v1/simulations/{simulation_id}/scorecards", headers=headers)
        assert before.json() == {"pitch": None, "deal": None, "final": None}

        await _finish_battle(client, headers, simulation_id)

        after = await client.get(f"/api/v1/simulations/{simulation_id}/scorecards", headers=headers)
        body = after.json()
        assert body["pitch"]["scorecard_type"] == "PITCH"
        assert body["deal"] is None
        assert body["final"] is None
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# AI FAILURE
# ---------------------------------------------------------------------------


async def test_model_timeout_maps_to_504(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(fail_with=ModelTimeoutError)
        response = await client.post(
            "/api/v1/simulations",
            headers=headers,
            json={"pitch_id": str(pitch.id), "persona_type": judge_persona.persona_type, "difficulty": "PRACTICE"},
        )
        assert response.status_code == 504
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_model_unavailable_maps_to_503(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(fail_with=ModelUnavailableError)
        response = await client.post(
            "/api/v1/simulations",
            headers=headers,
            json={"pitch_id": str(pitch.id), "persona_type": judge_persona.persona_type, "difficulty": "PRACTICE"},
        )
        assert response.status_code == 503
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_model_configuration_error_maps_to_503_without_leaking_anything(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    """ModelConfigurationError (e.g. rejected Modal proxy credentials, per
    VLLMModelClient) must fail safely: a generic 503, never a stack trace
    or any credential-shaped text in the response body."""
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(fail_with=ModelConfigurationError)
        response = await client.post(
            "/api/v1/simulations",
            headers=headers,
            json={"pitch_id": str(pitch.id), "persona_type": judge_persona.persona_type, "difficulty": "PRACTICE"},
        )
        assert response.status_code == 503
        body_text = response.text.lower()
        assert "traceback" not in body_text
        assert "modal_key" not in body_text
        assert "modal_secret" not in body_text
        assert "bearer" not in body_text
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_model_error_mid_battle_does_not_advance_round_and_answer_is_safely_retryable(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    """Documents the retry-safety contract: a founder's answer is persisted
    to Mongo (durable) BEFORE the AI call, and the SQL battle_round_count
    checkpoint only advances AFTER a successful AI response is recorded.
    So a transient provider failure leaves the simulation exactly where it
    was — safe to retry the same answer once the provider recovers."""
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        before_round = started["simulation"]["battle_round_count"]

        _override_ai(fail_with=ModelUnavailableError)
        failed = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "We have 500 paying users and grew 20% month over month."},
        )
        assert failed.status_code == 503

        after_failure = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert after_failure.json()["battle_round_count"] == before_round
        assert after_failure.json()["current_phase"] == "PITCH_BATTLE"

        conversation = await client.get(f"/api/v1/simulations/{simulation_id}/conversation", headers=headers)
        event_types = [e["event_type"] for e in conversation.json()["events"]]
        assert event_types.count("founder_answer") == 1  # durably persisted despite the AI failure

        _override_ai()  # provider "recovers"
        retried = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "We have 500 paying users and grew 20% month over month."},
        )
        assert retried.status_code == 200
        assert retried.json()["simulation"]["battle_round_count"] == before_round + 1
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_model_error_during_pitch_scoring_keeps_battle_phase_and_is_retryable(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    """A scoring failure at the end of the battle must not strand the
    simulation in PITCH_SCORING (whose only legal exits are RETRY/DEAL/
    COMPLETED, never back to PITCH_BATTLE) with no scorecard."""
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        for _ in range(5):
            r = await client.post(
                f"/api/v1/simulations/{simulation_id}/answer",
                headers=headers,
                json={"answer": "We have 500 paying users and grew 20% month over month."},
            )
            assert r.status_code == 200

        state = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert state.json()["battle_round_count"] == 6

        _override_ai(fail_with=ModelUnavailableError)
        failed = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "Final answer of the battle."},
        )
        assert failed.status_code == 503

        after_failure = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert after_failure.json()["current_phase"] == "PITCH_BATTLE"
        assert after_failure.json()["battle_round_count"] == 6

        scorecards = await client.get(f"/api/v1/simulations/{simulation_id}/scorecards", headers=headers)
        assert scorecards.json()["pitch"] is None  # no partial/broken scorecard was persisted

        _override_ai(_default_responses(pitch_score=70))
        retried = await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "Final answer of the battle."},
        )
        assert retried.status_code == 200
        assert retried.json()["pitch_scorecard"]["scorecard_type"] == "PITCH"
        assert retried.json()["simulation"]["current_phase"] == "RETRY"
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_model_error_during_deal_scoring_keeps_deal_phase_and_is_retryable(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    """Same guarantee as pitch scoring, for DEAL_SCORING (only legal exit:
    COMPLETED). The negotiation turn itself must still succeed even though
    the trailing scoring call is scripted to fail."""
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=75))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)

        negotiate = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Here is our opening offer.", "finalize": False},
        )
        assert negotiate.status_code == 200
        assert negotiate.json()["simulation"]["current_phase"] == "DEAL"

        _override_ai(_default_responses(pitch_score=75), fail_tasks={"DEAL_SCORING": ModelUnavailableError})
        failed = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Final terms.", "finalize": True},
        )
        assert failed.status_code == 503

        after_failure = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert after_failure.json()["current_phase"] == "DEAL"  # not stranded in DEAL_SCORING
        assert after_failure.json()["deal_status"] == "AVAILABLE"  # not incorrectly marked COMPLETED

        scorecards = await client.get(f"/api/v1/simulations/{simulation_id}/scorecards", headers=headers)
        assert scorecards.json()["deal"] is None
        assert scorecards.json()["final"] is None

        _override_ai(_default_responses(pitch_score=75))
        retried = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Final terms, retried.", "finalize": True},
        )
        assert retried.status_code == 200
        assert retried.json()["simulation"]["status"] == "COMPLETED"
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# REDIS RECOVERY (via the real API/workflow path, not a direct
# SimulationService call — see test_simulation_service.py for the
# lower-level recovery mechanics this builds on)
# ---------------------------------------------------------------------------


async def test_redis_state_recovers_from_postgres_and_mongo_via_api(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await client.post(
            f"/api/v1/simulations/{simulation_id}/answer",
            headers=headers,
            json={"answer": "We have 500 paying users and grew 20% month over month."},
        )

        before = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        before_body = before.json()
        assert before_body["active_attack_tag"] is not None

        await redis_test_client.delete(f"session:{simulation_id}:state")
        assert await redis_test_client.exists(f"session:{simulation_id}:state") == 0

        after = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        after_body = after.json()
        assert after.status_code == 200
        assert after_body["battle_round_count"] == before_body["battle_round_count"]
        assert after_body["current_phase"] == before_body["current_phase"]
        assert after_body["active_attack_tag"] == before_body["active_attack_tag"]
        assert after_body["completed_attack_tags"] == before_body["completed_attack_tags"]

        # Recovery self-heals the cache back into Redis.
        assert await redis_test_client.exists(f"session:{simulation_id}:state") == 1
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


async def test_completed_simulation_is_not_revived_after_redis_deletion(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=20))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        await _finish_battle(client, headers, simulation_id)
        await client.post(f"/api/v1/simulations/{simulation_id}/complete", headers=headers)

        # mark_completed already deletes the Redis key.
        assert await redis_test_client.exists(f"session:{simulation_id}:state") == 0

        after = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert after.status_code == 200
        assert after.json()["status"] == "COMPLETED"
        assert after.json()["active_attack_tag"] is None  # not revived with fabricated live state

        # A completed simulation is never re-cached as if it were active.
        assert await redis_test_client.exists(f"session:{simulation_id}:state") == 0
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# API CONTRACT / RESPONSE VALIDATION
#
# FastAPI already refuses to serve a response that doesn't match its
# declared response_model (that would surface as a 500 in every test
# above), so this isn't testing something otherwise uncovered — it's a
# belt-and-suspenders sanity check that UUIDs/enums/datetimes/Decimals
# come back as the plain JSON types a frontend expects, not Python
# reprs, and that every declared response schema round-trips cleanly.
# ---------------------------------------------------------------------------


async def test_responses_serialize_to_plain_json_types_and_validate_against_schemas(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    from app.schemas.simulation import (
        ScorecardListResponse,
        SimulationHistoryResponse,
        StartSimulationResponse,
    )

    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=70))
        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]

        # UUID -> plain string, not e.g. "UUID('...')".
        assert isinstance(started["simulation"]["id"], str)
        uuid.UUID(started["simulation"]["id"])  # raises if not a valid UUID string
        # Enum -> its plain string value, not "SimulationPhase.PITCH_BATTLE".
        assert started["simulation"]["current_phase"] == "PITCH_BATTLE"
        # datetime -> an ISO 8601 string.
        assert isinstance(started["simulation"]["started_at"], str)
        assert "T" in started["simulation"]["started_at"]
        StartSimulationResponse.model_validate(started)

        await _finish_battle(client, headers, simulation_id)
        scorecards = await client.get(f"/api/v1/simulations/{simulation_id}/scorecards", headers=headers)
        scorecards_body = scorecards.json()
        ScorecardListResponse.model_validate(scorecards_body)
        # Decimal -> a plain numeric-looking string, and dimensions are a
        # plain JSON object keyed by dimension name (not a Python repr).
        assert isinstance(scorecards_body["pitch"]["overall_score"], str)
        Decimal(scorecards_body["pitch"]["overall_score"])
        assert isinstance(scorecards_body["pitch"]["dimensions"], dict)
        assert "clarity" in scorecards_body["pitch"]["dimensions"]

        history = await client.get("/api/v1/simulations", headers=headers)
        SimulationHistoryResponse.model_validate(history.json())
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)


# ---------------------------------------------------------------------------
# FULL WORKFLOW (end-to-end)
# ---------------------------------------------------------------------------


async def test_full_workflow_pitch_and_deal(
    client: httpx.AsyncClient, judge_persona, mongo_conversations_collection, redis_test_client
) -> None:
    """register -> start -> answer through battle -> pitch scored -> retry
    -> deal negotiate + finalize -> FINAL scored -> fetch simulation/
    history/conversation/scorecards, cross-checked against the DB directly."""
    user_id, headers = await _register(client)
    try:
        pitch = await _create_pitch(user_id)
        _override_ai(_default_responses(pitch_score=75))

        started = await _start_simulation(client, headers, pitch.id, judge_persona)
        simulation_id = started["simulation"]["id"]
        assert started["judge_question"]["question"]

        after_battle = await _finish_battle(client, headers, simulation_id)
        assert after_battle["pitch_scorecard"]["scorecard_type"] == "PITCH"
        assert after_battle["simulation"]["current_phase"] == "RETRY"

        retry = await client.post(
            f"/api/v1/simulations/{simulation_id}/retry",
            headers=headers,
            json={"original_answer": BATTLE_ANSWER, "retry_answer": "We have 500 paying users."},
        )
        assert retry.status_code == 200
        assert retry.json()["feedback"]["improved"] is True
        assert retry.json()["simulation"]["current_phase"] == "RETRY"  # retry never changes phase

        deal_negotiate = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Here are our opening terms.", "finalize": False},
        )
        assert deal_negotiate.status_code == 200
        assert deal_negotiate.json()["simulation"]["current_phase"] == "DEAL"

        deal_final = await client.post(
            f"/api/v1/simulations/{simulation_id}/deal",
            headers=headers,
            json={"message": "Here are our final terms.", "finalize": True},
        )
        assert deal_final.status_code == 200
        deal_final_body = deal_final.json()
        assert deal_final_body["simulation"]["status"] == "COMPLETED"
        assert deal_final_body["simulation"]["current_phase"] == "COMPLETED"
        assert deal_final_body["final_scorecard"]["basis"] == "PITCH_AND_DEAL"

        fetched = await client.get(f"/api/v1/simulations/{simulation_id}", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["status"] == "COMPLETED"
        assert fetched.json()["current_phase"] == "COMPLETED"

        history = await client.get("/api/v1/simulations", headers=headers)
        assert history.status_code == 200
        history_item = next(item for item in history.json()["items"] if item["id"] == simulation_id)
        assert history_item["status"] == "COMPLETED"
        assert Decimal(history_item["final_score"]) == Decimal(deal_final_body["final_scorecard"]["overall_score"])

        conversation = await client.get(f"/api/v1/simulations/{simulation_id}/conversation", headers=headers)
        events = conversation.json()["events"]
        assert len(events) > 0
        sequences = [e["sequence"] for e in events]
        assert sequences == sorted(sequences) == list(range(1, len(events) + 1))

        scorecards = await client.get(f"/api/v1/simulations/{simulation_id}/scorecards", headers=headers)
        scorecards_body = scorecards.json()
        assert scorecards_body["pitch"] and scorecards_body["deal"] and scorecards_body["final"]
        assert scorecards_body["final"]["overall_score"] == deal_final_body["final_scorecard"]["overall_score"]

        # Cross-check the API's view against the database directly — the
        # API must never report something that doesn't match what was
        # actually persisted.
        async with async_session_maker() as session:
            db_session_row = await session.get(SimulationSession, uuid.UUID(simulation_id))
            assert db_session_row is not None
            assert db_session_row.status.value == "COMPLETED"
            assert db_session_row.current_phase.value == "COMPLETED"

            db_final = await ScoreRepository(session).get_by_session_and_type(
                db_session_row.id, ScorecardType.FINAL
            )
            assert db_final is not None
            assert Decimal(db_final.overall_score) == Decimal(scorecards_body["final"]["overall_score"])
    finally:
        await _cleanup(user_id, mongo_conversations_collection, redis_test_client)
