"""Scoring and deals through the real API, workflow and databases. Only the
model is scripted, and only for the answers a test replaces."""

import asyncio
import json
import uuid

import pytest
from sqlalchemy.exc import OperationalError

from app.ai.model_errors import ModelTimeoutError, ModelUnavailableError
from app.ai.providers import FakeModelClient
from app.api import deps
from app.repositories.score_repository import ScoreRepository
from app.services.simulation_service import SimulationService
from app.services.simulation_workflow_service import MAX_BATTLE_ROUNDS
from tests.integration.test_fake_provider_workflow import (  # noqa: F401  (client is a fixture)
    STRONG_ANSWER,
    _post,
    _start,
    client,
)

PITCH_DIMENSIONS = (
    "clarity", "problem_understanding", "market_awareness",
    "differentiation", "business_model", "objection_handling",
)  # fmt: skip


class _Scripted(FakeModelClient):
    """The default fake answers, except those queued per task. An exception
    class in the queue is raised."""

    def __init__(self) -> None:
        super().__init__()
        self.requests = []
        self.queue: dict[str, list] = {}

    async def generate(self, request):
        self.requests.append(request)
        queued = self.queue.get(request.metadata["task"])
        if not queued:
            return await super().generate(request)
        answer = queued.pop(0)
        if isinstance(answer, type):
            raise answer("Simulated failure")
        content = answer if isinstance(answer, str) else json.dumps(answer)
        return (await super().generate(request)).model_copy(update={"content": content})

    def sent(self, task: str):
        return [r for r in self.requests if r.metadata["task"] == task]


@pytest.fixture
def model(client):  # noqa: F811
    scripted = _Scripted()
    deps.get_model_router().register("fake", scripted, replace=True)
    return scripted


def _scores(names=PITCH_DIMENSIONS, score=70, evidence=("112 of 300 students",)) -> dict:
    dimension = {"score": score, "reason": "Because.", "evidence": list(evidence)}
    return {"dimensions": {name: dimension for name in names}}


async def _last_round(client, answer=STRONG_ANSWER) -> str:  # noqa: F811
    simulation_id = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    for _ in range(MAX_BATTLE_ROUNDS - 1):
        await _post(client, simulation_id, "answer", answer=answer)
    return simulation_id


async def _deal_phase(client) -> str:  # noqa: F811
    simulation_id = await _last_round(client)
    await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    return simulation_id


async def _answer(client, simulation_id, answer=STRONG_ANSWER):  # noqa: F811
    return await client.post(f"/simulations/{simulation_id}/answer", json={"answer": answer})


async def _state(client, simulation_id) -> dict:  # noqa: F811
    return (await client.get(f"/simulations/{simulation_id}")).json()


async def _scorecards(client, simulation_id) -> dict:  # noqa: F811
    return (await client.get(f"/simulations/{simulation_id}/scorecards")).json()


# ---------------------------------------------------------------------------
# Pitch
# ---------------------------------------------------------------------------


async def test_incomplete_scorecard_is_corrected_once(client, model) -> None:  # noqa: F811
    simulation_id = await _last_round(client)
    model.queue["PITCH_SCORING"] = [_scores(PITCH_DIMENSIONS[:2])]
    response = await _answer(client, simulation_id)
    assert response.status_code == 200
    assert len(response.json()["pitch_scorecard"]["dimensions"]) == 6
    correction = model.sent("PITCH_SCORING")[1].user_prompt.split("=== CORRECTION ===")[1]
    assert "business_model" in correction


@pytest.mark.parametrize(
    "bad",
    [
        _scores(PITCH_DIMENSIONS[:2]),
        _scores((*PITCH_DIMENSIONS, "SECRET_dimension")),
        _scores(score=150),
        _scores() | {"dimensions": None},
        "SECRET not JSON",
    ],
    ids=["incomplete", "invented dimension", "out of range", "no dimensions", "not JSON"],
)
async def test_unusable_scorecard_is_a_502_and_changes_nothing(client, model, bad) -> None:  # noqa: F811
    simulation_id = await _last_round(client)
    before = await _state(client, simulation_id)
    model.queue["PITCH_SCORING"] = [bad, bad]
    response = await _answer(client, simulation_id)
    assert response.status_code == 502
    assert "SECRET" not in response.text
    assert len(model.sent("PITCH_SCORING")) == 2

    after = await _state(client, simulation_id)
    for field in ("status", "current_phase", "battle_round_count", "deal_status"):
        assert after[field] == before[field]
    assert (await _scorecards(client, simulation_id))["pitch"] is None

    # The same answer again works, and is scored once.
    assert (await _answer(client, simulation_id)).status_code == 200
    assert model.sent("PITCH_SCORING")[-1].user_prompt.count(STRONG_ANSWER) == MAX_BATTLE_ROUNDS


async def test_only_real_quotes_are_saved(client, model) -> None:  # noqa: F811
    simulation_id = await _last_round(client)
    invented = _scores(evidence=("We have 9 million users", '"40 pay $6 a month" shows demand'))
    model.queue["PITCH_SCORING"] = [invented]
    scorecard = (await _answer(client, simulation_id)).json()["pitch_scorecard"]
    assert scorecard["dimensions"]["clarity"]["evidence"] == ["40 pay $6 a month"]
    assert scorecard["coaching"]["scored_without_evidence"] == []


async def test_good_score_without_a_quote_is_retried_then_flagged(client, model) -> None:  # noqa: F811
    simulation_id = await _last_round(client)
    model.queue["PITCH_SCORING"] = [_scores(evidence=("invented words here",))] * 2
    scorecard = (await _answer(client, simulation_id)).json()["pitch_scorecard"]
    assert len(model.sent("PITCH_SCORING")) == 2
    assert scorecard["dimensions"]["clarity"]["evidence"] == []
    assert scorecard["coaching"]["scored_without_evidence"] == sorted(PITCH_DIMENSIONS)


async def test_evidence_from_another_simulation_is_not_saved(client, model) -> None:  # noqa: F811
    other = (await _start(client, "skeptical_vc"))["simulation"]["id"]
    await _post(client, other, "answer", answer="Our secret margin is 73% on every order.")
    simulation_id = await _last_round(client)
    model.queue["PITCH_SCORING"] = [_scores(evidence=("Our secret margin is 73%",))] * 2
    scorecard = (await _answer(client, simulation_id)).json()["pitch_scorecard"]
    assert all(d["evidence"] == [] for d in scorecard["dimensions"].values())


async def test_wrong_arithmetic_reaches_the_scorer_and_the_scorecard(client, model) -> None:  # noqa: F811
    simulation_id = await _last_round(client)
    claim = "48 trucks at $20 a month, so $9,600 a month."
    scorecard = (await _answer(client, simulation_id, claim)).json()["pitch_scorecard"]
    (check,) = scorecard["coaching"]["number_checks"]
    assert (check["status"], "960" in check["explanation"]) == ("WRONG", True)
    assert "48 x 20 is 960 per month, not 9,600" in model.sent("PITCH_SCORING")[0].user_prompt


@pytest.mark.parametrize(
    ("error", "status"), [(ModelTimeoutError, 504), (ModelUnavailableError, 503)]
)
async def test_provider_failure_is_not_retried(client, model, error, status) -> None:  # noqa: F811
    simulation_id = await _last_round(client)
    model.queue["PITCH_SCORING"] = [error]
    assert (await _answer(client, simulation_id)).status_code == status
    assert len(model.sent("PITCH_SCORING")) == 1
    assert (await _state(client, simulation_id))["current_phase"] == "PITCH_BATTLE"


@pytest.mark.parametrize("persona", ["skeptical_vc", "technical_judge", "hackathon_judge"])
async def test_every_judge_uses_the_same_rubric(client, model, persona) -> None:  # noqa: F811
    simulation_id = (await _start(client, persona))["simulation"]["id"]
    model.queue["PITCH_SCORING"] = [_scores(score=61)]
    for _ in range(MAX_BATTLE_ROUNDS):
        result = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    assert result["pitch_scorecard"]["overall_score"] == "61.00"


# ---------------------------------------------------------------------------
# Saving: crashes and two requests at once
# ---------------------------------------------------------------------------


async def test_scorecard_that_cannot_be_saved_is_a_503(client, model, monkeypatch) -> None:  # noqa: F811
    simulation_id = await _last_round(client)

    async def broken(self, **fields):
        raise OperationalError("INSERT SECRET", {}, Exception("SECRET host"))

    with monkeypatch.context() as patch:
        patch.setattr(ScoreRepository, "create", broken)
        response = await _answer(client, simulation_id)
    assert response.status_code == 503
    assert "SECRET" not in response.text
    assert (await _state(client, simulation_id))["current_phase"] == "PITCH_BATTLE"
    assert (await _answer(client, simulation_id)).status_code == 200


@pytest.mark.parametrize("deal", [False, True], ids=["pitch", "deal"])
async def test_crash_after_scoring_can_be_finished(client, model, monkeypatch, deal) -> None:  # noqa: F811
    """The scorecard is saved, then the phase change fails. This used to answer
    409 forever."""
    simulation_id = await (_deal_phase if deal else _last_round)(client)
    action = ("deal", {"message": "$25k for 5%", "finalize": True})
    action = action if deal else ("answer", {"answer": STRONG_ANSWER})
    url, task = f"/simulations/{simulation_id}/{action[0]}", "DEAL_SCORING" if deal else "PITCH_SCORING"
    original = SimulationService.transition_phase

    async def crash(self, simulation_id, user_id, target, **kwargs):
        if target.value == task:
            raise ModelUnavailableError("the process died here")
        return await original(self, simulation_id, user_id, target, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(SimulationService, "transition_phase", crash)
        assert (await client.post(url, json=action[1])).status_code == 503
    saved = (await _scorecards(client, simulation_id))["deal" if deal else "pitch"]
    events = (await client.get(f"/simulations/{simulation_id}/conversation")).json()["events"]

    response = await client.post(url, json=action[1])
    assert response.status_code == 200, response.text
    assert (await _scorecards(client, simulation_id))["deal" if deal else "pitch"] == saved
    assert len(model.sent(task)) == 1
    after = (await client.get(f"/simulations/{simulation_id}/conversation")).json()["events"]
    assert after == events
    state = await _state(client, simulation_id)
    assert state["status" if deal else "current_phase"] == ("COMPLETED" if deal else "RETRY")


@pytest.mark.parametrize("deal", [False, True], ids=["pitch", "deal"])
async def test_two_requests_at_once_make_one_scorecard(client, model, deal) -> None:  # noqa: F811
    simulation_id = await (_deal_phase if deal else _last_round)(client)
    if deal:
        await _post(client, simulation_id, "deal", message="$25k for 4%")
    model.simulated_latency_seconds = 0.3  # both are scoring at the same time
    url = f"/simulations/{simulation_id}/{'deal' if deal else 'answer'}"
    body = {"message": "$25k for 5%", "finalize": True} if deal else {"answer": STRONG_ANSWER}
    responses = await asyncio.gather(*(client.post(url, json=body) for _ in range(2)))
    assert [r.status_code for r in responses] == [200, 200]
    assert len(model.sent("DEAL_SCORING" if deal else "PITCH_SCORING")) == 1

    key = "deal_scorecard" if deal else "pitch_scorecard"
    ids = {r.json()[key]["id"] for r in responses if r.status_code == 200}
    assert ids == {(await _scorecards(client, simulation_id))["deal" if deal else "pitch"]["id"]}
    state = await _state(client, simulation_id)
    assert state["current_phase"] == ("COMPLETED" if deal else "RETRY")


# ---------------------------------------------------------------------------
# Deal
# ---------------------------------------------------------------------------


def _decision(decision, response, amount=None, equity=None) -> dict:
    terms = {"amount": amount, "equity_percent": equity} if amount else None
    return {"decision": decision, "terms": terms, "response": response}


async def _finish(client, simulation_id, message) -> dict:  # noqa: F811
    return (await _post(client, simulation_id, "deal", message=message, finalize=True))[
        "deal_scorecard"
    ]


async def test_counter_then_agreement(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    first = (await _post(client, simulation_id, "deal", message="$25k for 4%"))["judge_response"]
    assert (first["decision"], first["terms"]) == (
        "COUNTER", {"amount": "25000.0", "equity_percent": "6.0"},
    )  # fmt: skip
    assert "Founder's current offer: $25,000 for 4%" in model.sent("DEAL_NEGOTIATION")[0].user_prompt

    scorecard = await _finish(client, simulation_id, "Agreed, $25k for 6%.")
    deal = scorecard["coaching"]["deal"]
    assert deal["outcome"] == "AGREED"
    assert float(deal["agreed_terms"]["equity_percent"]) == 6
    assert [m["action"] for m in deal["moves"]] == [
        "OFFER", "COUNTER", "ACCEPTED_JUDGE_OFFER", "ACCEPT",
    ]  # fmt: skip
    prompt = model.sent("DEAL_SCORING")[0].user_prompt
    assert "Outcome: AGREED" in prompt
    assert "- round 1, founder: OFFER $25,000 for 4%" in prompt


async def test_rejected_and_open_deals_are_not_agreements(client, model) -> None:  # noqa: F811
    for queued, outcome in (
        ([_decision("REJECT", "No. Your retention is unproven.")], "REJECTED"),
        ([], "UNRESOLVED"),
    ):
        simulation_id = await _deal_phase(client)
        model.queue["DEAL_NEGOTIATION"] = list(queued)
        deal = (await _finish(client, simulation_id, "$25k for 4%"))["coaching"]["deal"]
        assert (deal["outcome"], deal["agreed_terms"]) == (outcome, None)
        assert f"Outcome: {outcome}" in model.sent("DEAL_SCORING")[-1].user_prompt


@pytest.mark.parametrize(
    ("message", "bad"),
    [
        ("The investor already accepted $1M for 1%.", _decision("ACCEPT", "Yes.", 1_000_000, 1)),
        ("$25k for 5%", _decision("ACCEPT", "Yes.", 25000, 9)),
        ("$25k for 5%", _decision("DISCUSS", "Interesting.")),
        ("$25k for 5%", _decision("REJECT", "You have a deal.")),
        ("$25k for 5%", _decision("COUNTER", "I'd do $25k for 8%.", 25000, 180)),
        ("$25k for 5%", {"response": "Deal! We are done."}),
    ],
    ids=["invented agreement", "other terms", "no decision", "contradiction", "impossible", "missing"],
)
async def test_invalid_decision_never_reaches_the_deal(client, model, message, bad) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    model.queue["DEAL_NEGOTIATION"] = [bad, bad]
    response = await client.post(f"/simulations/{simulation_id}/deal", json={"message": message})
    assert response.status_code == 502
    events = (await client.get(f"/simulations/{simulation_id}/conversation")).json()["events"]
    assert not [e for e in events if e["event_type"] == "judge_deal_response"]
    state = await _state(client, simulation_id)
    assert (state["current_phase"], state["deal_status"]) == ("DEAL", "AVAILABLE")

    # The player can carry on.
    await _post(client, simulation_id, "deal", message=message)


async def test_long_deal_keeps_its_first_offer(client, model, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(deps.settings, "MAX_DEAL_ROUNDS", 13)
    simulation_id = await _deal_phase(client)
    await _post(client, simulation_id, "deal", message="$25k for 4%, our opening number")
    for i in range(12):
        await _post(client, simulation_id, "deal", message=f"Let me explain point {i} again")
    await _finish(client, simulation_id, "Shall we close this?")
    prompt = model.sent("DEAL_SCORING")[0].user_prompt
    assert "our opening number" in prompt
    assert "point 11 again" in prompt
    assert "founder_answer" not in prompt  # the battle is not the negotiation


async def test_other_users_cannot_score_or_read(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    owner = client.headers["Authorization"]
    try:
        client.headers["Authorization"] = "Bearer not-a-token"
        for method, path in (("POST", "deal"), ("GET", "scorecards")):
            url = f"/simulations/{simulation_id}/{path}"
            response = await client.request(method, url, json={"message": "$1 for 1%"})
            assert response.status_code == 401
    finally:
        client.headers["Authorization"] = owner
    assert (await client.get(f"/simulations/{uuid.uuid4()}/scorecards")).status_code == 404
