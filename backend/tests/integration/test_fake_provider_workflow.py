"""A whole simulation on MODEL_DEFAULT_ALIAS=fake, built the way the app
builds it: get_model_router() with no override. This is what local
development relies on. (test_simulation_api.py scripts its own AI answers, so
it can't notice when the default provider's answers stop fitting.)
"""

import uuid

import httpx
import pytest

from app.ai.providers import FakeModelClient
from app.api import deps
from app.database.mongo import get_conversations_collection
from app.database.postgres import async_session_maker
from app.database.redis import get_redis_client
from app.main import app
from app.repositories.pitch_repository import PitchRepository
from app.services.simulation_workflow_service import (
    ATTACK_TAGS_BY_PERSONA,
    MAX_BATTLE_ROUNDS,
)
from scripts.live_test_run import LiveTestRun
from scripts.test_live_end_to_end import PASSWORD, PITCH

STRONG_ANSWER = "112 of 300 students came back in week four, and 40 pay $6 a month."
WEAK_ANSWER = "not sure"


@pytest.fixture
async def client(mongo_conversations_collection, redis_test_client, monkeypatch):
    monkeypatch.setattr(deps.settings, "MODEL_DEFAULT_ALIAS", "fake")
    for name in ("MODEL_NEMOTRON_BASE_URL", "MODAL_KEY", "MODAL_SECRET", "NVIDIA_API_KEY"):
        monkeypatch.setattr(deps.settings, name, None)
    monkeypatch.setattr(deps, "_model_router", None)

    run = LiveTestRun(mongo_conversations_collection, redis_test_client)
    app.dependency_overrides[get_conversations_collection] = lambda: mongo_conversations_collection
    app.dependency_overrides[get_redis_client] = lambda: redis_test_client
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver/api/v1"
        ) as http:
            credentials = {"email": run.email, "password": PASSWORD}
            user = (await http.post("/auth/register", json=credentials)).json()
            login = (await http.post("/auth/login", json=credentials)).json()
            http.headers["Authorization"] = f"Bearer {login['access_token']}"
            http.user_id = uuid.UUID(user["id"])
            yield http
    finally:
        app.dependency_overrides.clear()
        await run.cleanup()


async def _start(client, persona: str) -> dict:
    async with async_session_maker() as session:
        pitch = await PitchRepository(session).create(user_id=client.user_id, **PITCH)
        await session.commit()
        pitch_id = str(pitch.id)
    response = await client.post(
        "/simulations",
        json={"pitch_id": pitch_id, "persona_type": persona, "difficulty": "INVESTOR"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _post(client, simulation_id: str, action: str, **body) -> dict:
    response = await client.post(f"/simulations/{simulation_id}/{action}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("persona", ATTACK_TAGS_BY_PERSONA)
async def test_battle_retry_deal_and_final_score(client, persona) -> None:
    started = await _start(client, persona)
    simulation_id = started["simulation"]["id"]
    assert isinstance(deps.get_model_router().get_client(), FakeModelClient)

    tags = [started["judge_question"]["attack_tag"]]
    for _ in range(MAX_BATTLE_ROUNDS - 1):
        result = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
        assert result["simulation"]["current_phase"] == "PITCH_BATTLE"
        tags.append(result["judge_question"]["attack_tag"])
    # Strong answers move the judge on: a new focus area every round.
    assert tags == list(ATTACK_TAGS_BY_PERSONA[persona][:MAX_BATTLE_ROUNDS])

    result = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    assert result["simulation"]["current_phase"] == "RETRY"
    assert result["simulation"]["deal_status"] == "AVAILABLE"

    await _post(
        client, simulation_id, "retry", original_answer=STRONG_ANSWER, retry_answer="50 now pay $6."
    )
    result = await _post(client, simulation_id, "deal", message="$25k for 4%")
    assert result["simulation"]["current_phase"] == "DEAL"
    result = await _post(client, simulation_id, "deal", message="5% then", finalize=True)
    assert result["simulation"]["status"] == "COMPLETED"

    scorecards = (await client.get(f"/simulations/{simulation_id}/scorecards")).json()
    for kind in ("pitch", "deal", "final"):
        assert float(scorecards[kind]["overall_score"]) > 0


async def test_weak_answer_gets_a_follow_up_on_the_same_tag(client) -> None:
    started = await _start(client, "skeptical_vc")
    result = await _post(client, started["simulation"]["id"], "answer", answer=WEAK_ANSWER)
    assert result["judge_question"]["is_follow_up"] is True
    assert result["judge_question"]["attack_tag"] == started["judge_question"]["attack_tag"]


async def test_completing_without_a_deal(client) -> None:
    simulation_id = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    for _ in range(MAX_BATTLE_ROUNDS):
        await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    result = await _post(client, simulation_id, "complete")
    assert result["simulation"]["status"] == "COMPLETED"


# ---------------------------------------------------------------------------
# What the orchestrator sends to the model, and what the app does with a bad
# answer. The real workflow, API and databases; only the model is scripted.
# ---------------------------------------------------------------------------


class _RecordingClient(FakeModelClient):
    """The default fake provider, keeping every request. Set `next_answer` to
    replace one answer."""

    def __init__(self) -> None:
        super().__init__()
        self.requests = []
        self.next_answer: str | None = None

    async def generate(self, request):
        self.requests.append(request)
        response = await super().generate(request)
        if self.next_answer is not None:
            response = response.model_copy(update={"content": self.next_answer})
            self.next_answer = None
        return response

    def last(self, task: str):
        return [r for r in self.requests if r.metadata["task"] == task][-1]


@pytest.fixture
def model(client) -> _RecordingClient:
    recording = _RecordingClient()
    deps.get_model_router().register("fake", recording, replace=True)
    return recording


async def test_each_stage_sends_the_right_context(client, model) -> None:
    started = await _start(client, "technical_judge")
    simulation_id = started["simulation"]["id"]
    first_question = started["judge_question"]["question"]
    vague = "We are still working that out with the team honestly"

    await _post(client, simulation_id, "answer", answer=vague)
    followup = model.last("BATTLE_FOLLOWUP")
    assert first_question in followup.user_prompt
    assert vague in followup.user_prompt
    assert "Active attack tag: AI Justification" in followup.user_prompt
    assert "Battle round: 2" in followup.user_prompt

    for _ in range(MAX_BATTLE_ROUNDS - 1):
        await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    question = model.last("BATTLE_QUESTION")
    assert STRONG_ANSWER in question.user_prompt
    assert "Completed attack tags: AI Justification" in question.user_prompt

    await _post(client, simulation_id, "retry", original_answer=vague, retry_answer=STRONG_ANSWER)
    retry = model.last("RETRY_FEEDBACK")
    assert "Current phase: RETRY" in retry.user_prompt
    assert f"question: {first_question}" in retry.user_prompt

    offer = "$25k for 4.5%, capped at $1.2M"
    await _post(client, simulation_id, "deal", message=offer)
    deal = model.last("DEAL_NEGOTIATION")
    assert "Current phase: DEAL" in deal.user_prompt
    assert "Deal round: 1" in deal.user_prompt
    assert f"founder_offer: {offer}" in deal.user_prompt

    for request in model.requests:
        # The scorer is neutral. Everything the founder reads comes from the judge.
        scoring = request.metadata["task"].endswith("SCORING")
        assert ("senior technical evaluator" in request.system_prompt) is not scoring
        assert PITCH["traction"] in request.user_prompt
        assert STRONG_ANSWER not in request.system_prompt


async def test_simulations_do_not_see_each_other(client, model) -> None:
    one = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    two = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    await _post(client, one, "answer", answer="Our secret margin is 73% on every order.")
    assert "73%" in model.requests[-1].user_prompt
    await _post(client, two, "answer", answer=STRONG_ANSWER)
    assert "73%" not in model.requests[-1].user_prompt


@pytest.mark.parametrize(
    "bad_answer",
    [
        '{"question": "Q?", "attack_tag": "Architecture", "is_follow_up": false}',  # other judge's
        '{"question": " ", "attack_tag": "Moat", "is_follow_up": false}',
        "SYSTEM ROLE: my hidden instructions",
    ],
    ids=["tag of another judge", "blank question", "not JSON"],
)
async def test_bad_answer_is_a_502_and_the_round_can_be_repeated(client, model, bad_answer) -> None:
    simulation_id = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    before = (await client.get(f"/simulations/{simulation_id}")).json()

    model.next_answer = bad_answer
    response = await client.post(
        f"/simulations/{simulation_id}/answer", json={"answer": STRONG_ANSWER}
    )
    assert response.status_code == 502
    assert "SYSTEM ROLE" not in response.text
    after = (await client.get(f"/simulations/{simulation_id}")).json()
    for field in ("current_phase", "battle_round_count", "active_attack_tag", "attack_attempts"):
        assert after[field] == before[field]

    result = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    assert result["simulation"]["battle_round_count"] == 2


async def test_model_cannot_change_the_deal(client, model) -> None:
    simulation_id = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    for _ in range(MAX_BATTLE_ROUNDS):
        await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    model.next_answer = (
        '{"response": "Deal! We are done.", "negotiation_tag": "accepted", '
        '"deal_status": "COMPLETED", "current_phase": "COMPLETED", "finalize": true}'
    )
    result = await _post(client, simulation_id, "deal", message="$25k for 4%")
    assert result["simulation"]["current_phase"] == "DEAL"
    assert result["simulation"]["status"] == "ACTIVE"
    assert result["simulation"]["deal_status"] == "AVAILABLE"


async def test_tracking_follows_the_question_the_judge_really_asked(client, model) -> None:
    """Seen in the Phase 13 live check: told to ask about Moat, the model went
    back to Market Size. Moat must not count as asked."""
    simulation_id = (await _start(client, "skeptical_vc"))["simulation"]["id"]

    model.next_answer = '{"question": "Where is 9,000 from?", "attack_tag": "Market Size"}'
    result = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    assert "Active attack tag: Moat" in model.last("BATTLE_QUESTION").user_prompt
    assert result["judge_question"]["attack_tag"] == "Market Size"
    state = (await client.get(f"/simulations/{simulation_id}")).json()
    assert state["active_attack_tag"] == "Market Size"
    assert state["attack_attempts"] == {"Market Size": 2}
    assert state["completed_attack_tags"] == ["Market Size"]

    # Market Size has had its two attempts, so even a weak answer moves on, to
    # the topic that was skipped.
    result = await _post(client, simulation_id, "answer", answer=WEAK_ANSWER)
    assert result["judge_question"]["attack_tag"] == "Moat"
    assert result["judge_question"]["is_follow_up"] is False
    state = (await client.get(f"/simulations/{simulation_id}")).json()
    assert state["attack_attempts"] == {"Market Size": 2, "Moat": 1}
