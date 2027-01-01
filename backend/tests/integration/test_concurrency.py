"""Simultaneous and repeated requests: what is accepted, what is saved, and how
often the model is asked. Real app and databases, scripted model."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.ai.model_errors import ModelTimeoutError
from app.core.config import Settings, settings
from app.database.postgres import async_session_maker, engine
from app.models import SimulationSession
from app.repositories.pitch_repository import PitchRepository
from app.services.operation_claims import fingerprint
from scripts.test_live_end_to_end import PITCH
from tests.integration.test_api_hardening import _events, _new, _retry_phase
from tests.integration.test_fake_provider_workflow import (  # noqa: F401  (client is a fixture)
    STRONG_ANSWER,
    _post,
    client,
)
from tests.integration.test_scoring_workflow import (  # noqa: F401  (model is a fixture)
    _deal_phase,
    _last_round,
    _scorecards,
    _state,
    model,
)

OTHER_ANSWER = "We signed 3 paid pilots worth $1,500 a month in total."


async def _at_once(client, url: str, *bodies: dict, headers=None):  # noqa: F811
    return await asyncio.gather(*(client.post(url, json=b, headers=headers) for b in bodies))


async def _row(simulation_id: str) -> SimulationSession:
    async with async_session_maker() as session:
        row = await session.scalar(
            select(SimulationSession).where(SimulationSession.id == uuid.UUID(simulation_id))
        )
        assert row is not None
        return row


async def _set(simulation_id: str, **values) -> None:
    async with async_session_maker() as session:
        await session.execute(
            update(SimulationSession)
            .where(SimulationSession.id == uuid.UUID(simulation_id))
            .values(**values)
        )
        await session.commit()


async def _start_body(client, difficulty: str = "INVESTOR") -> dict:  # noqa: F811
    async with async_session_maker() as session:
        pitch = await PitchRepository(session).create(user_id=client.user_id, **PITCH)
        await session.commit()
        return {
            "pitch_id": str(pitch.id),
            "persona_type": "skeptical_vc",
            "difficulty": difficulty,
        }


def _key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


async def _simulations(client) -> list[dict]:  # noqa: F811
    return (await client.get("/simulations")).json()["items"]


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("round_", [1, None], ids=["with a round", "without a round"])
async def test_identical_answers_ask_the_model_once(client, model, round_) -> None:  # noqa: F811
    simulation_id = await _new(client)
    calls = len(model.requests)
    model.simulated_latency_seconds = 0.3
    body = {"answer": STRONG_ANSWER} | ({"round": round_} if round_ else {})
    responses = await _at_once(client, f"/simulations/{simulation_id}/answer", *[body] * 4)
    assert [r.status_code for r in responses] == [200] * 4
    assert len({r.json()["judge_question"]["question"] for r in responses}) == 1
    assert len(model.requests) - calls == 1
    assert len(await _events(client, simulation_id, "founder_answer")) == 1
    assert (await _state(client, simulation_id))["battle_round_count"] == 2


async def test_only_one_of_two_different_answers_is_accepted(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    calls = len(model.requests)
    model.simulated_latency_seconds = 0.3
    answers = (STRONG_ANSWER, OTHER_ANSWER)
    responses = await _at_once(
        client, f"/simulations/{simulation_id}/answer", *({"answer": a} for a in answers)
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    accepted = answers[[r.status_code for r in responses].index(200)]
    saved = await _events(client, simulation_id, "founder_answer")
    assert [e["content"] for e in saved] == [accepted]
    assert len(model.requests) - calls == 1
    assert accepted in model.requests[-1].user_prompt


@pytest.mark.parametrize("last_round", [False, True], ids=["question", "scoring"])
async def test_answer_changed_after_a_failure_replaces_the_first(client, model, last_round) -> None:  # noqa: F811
    """Both used to be kept, and the scorer graded both."""
    simulation_id = await (_last_round if last_round else _new)(client)
    model.queue["PITCH_SCORING" if last_round else "BATTLE_QUESTION"] = [ModelTimeoutError]
    url = f"/simulations/{simulation_id}/answer"
    assert (await client.post(url, json={"answer": "The first version says $1 a month"})).status_code == 504
    before = (await _events(client, simulation_id, "founder_answer"))[-1]
    assert (await client.post(url, json={"answer": "The second version says $2 a month"})).status_code == 200
    after = (await _events(client, simulation_id, "founder_answer"))[-1]
    assert after["content"] == "The second version says $2 a month"
    assert after["sequence"] == before["sequence"]
    assert "first version" not in model.requests[-1].user_prompt
    sequences = [e["sequence"] for e in await _events(client, simulation_id)]
    assert sequences == list(range(1, len(sequences) + 1))


async def test_last_answer_sent_again_returns_the_scorecard(client, model) -> None:  # noqa: F811
    """The client gave up waiting, but the server finished."""
    simulation_id = await _last_round(client)
    first = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER, round=6)
    calls = len(model.requests)
    again = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER, round=6)
    assert again["pitch_scorecard"] == first["pitch_scorecard"]
    assert len(model.requests) == calls
    response = await client.post(
        f"/simulations/{simulation_id}/answer", json={"answer": OTHER_ANSWER, "round": 6}
    )
    assert response.status_code == 409


# ---------------------------------------------------------------------------
# Starting
# ---------------------------------------------------------------------------


async def test_start_repeated_with_its_key_is_one_simulation(client, model) -> None:  # noqa: F811
    body, headers = await _start_body(client), _key()
    model.simulated_latency_seconds = 0.3
    responses = await _at_once(client, "/simulations", *[body] * 3, headers=headers)
    assert [r.status_code for r in responses] == [201] * 3
    assert len({r.json()["simulation"]["id"] for r in responses}) == 1
    assert len(model.requests) == 1
    again = await client.post("/simulations", json=body, headers=headers)
    for key in ("question", "attack_tag", "is_follow_up"):
        assert again.json()["judge_question"][key] == responses[0].json()["judge_question"][key]
    assert len(model.requests) == 1
    assert len(await _simulations(client)) == 1


async def test_new_simulations_can_still_be_started(client, model) -> None:  # noqa: F811
    body = await _start_body(client)
    for headers in (_key(), _key(), None, None):
        assert (await client.post("/simulations", json=body, headers=headers)).status_code == 201
    assert len(await _simulations(client)) == 4


async def test_key_cannot_be_reused_for_another_request(client, model) -> None:  # noqa: F811
    body, headers = await _start_body(client), _key()
    assert (await client.post("/simulations", json=body, headers=headers)).status_code == 201
    other = body | {"difficulty": "PRACTICE"}
    assert (await client.post("/simulations", json=other, headers=headers)).status_code == 409
    assert len(await _simulations(client)) == 1


async def test_keys_belong_to_their_user(client, model) -> None:  # noqa: F811
    """Another user's key neither collides nor reveals anything."""
    from app.repositories.session_repository import SimulationSessionRepository

    body, headers = await _start_body(client), _key()
    await client.post("/simulations", json=body, headers=headers)
    async with async_session_maker() as session:
        sessions = SimulationSessionRepository(session)
        key = headers["Idempotency-Key"]
        assert await sessions.get_by_idempotency_key(client.user_id, key)
        assert await sessions.get_by_idempotency_key(uuid.uuid4(), key) is None


@pytest.mark.parametrize("key", ["short", "has space in it", "x" * 65])
async def test_malformed_keys_are_a_422(client, key) -> None:  # noqa: F811
    body = await _start_body(client)
    response = await client.post("/simulations", json=body, headers={"Idempotency-Key": key})
    assert response.status_code == 422


async def test_failed_start_can_be_repeated_with_its_key(client, model) -> None:  # noqa: F811
    body, headers = await _start_body(client), _key()
    model.queue["BATTLE_QUESTION"] = [ModelTimeoutError]
    assert (await client.post("/simulations", json=body, headers=headers)).status_code == 504
    assert await _simulations(client) == []
    assert (await client.post("/simulations", json=body, headers=headers)).status_code == 201
    assert len(await _simulations(client)) == 1


async def test_waiting_start_takes_over_when_the_first_one_fails(client, model) -> None:  # noqa: F811
    body, headers = await _start_body(client), _key()
    model.simulated_latency_seconds = 0.3
    model.fail_with = ModelTimeoutError

    async def recover():
        while not model.requests:  # however long the database takes
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.4)  # the first call has failed, the second can't have ended
        model.fail_with = None

    *responses, _ = await asyncio.gather(
        *(client.post("/simulations", json=body, headers=headers) for _ in range(2)), recover()
    )
    assert sorted(r.status_code for r in responses) == [201, 504]
    assert len(await _simulations(client)) == 1


async def test_start_resumes_after_a_crash(client, model) -> None:  # noqa: F811
    """The server died after creating the simulation, or after the question."""
    body, headers = await _start_body(client), _key()
    started = (await client.post("/simulations", json=body, headers=headers)).json()
    simulation_id = started["simulation"]["id"]
    await _set(simulation_id, battle_round_count=0)
    again = (await client.post("/simulations", json=body, headers=headers)).json()
    assert again["simulation"]["id"] == simulation_id
    assert again["simulation"]["battle_round_count"] == 1
    assert len(model.requests) == 1


async def test_abandoned_starts_are_closed_by_the_next_one(client, model) -> None:  # noqa: F811
    unstarted, recent, played = [await _new(client) for _ in range(3)]
    old = datetime.now(UTC) - timedelta(minutes=11)
    await _set(unstarted, battle_round_count=0, created_at=old)
    await _set(recent, battle_round_count=0)
    await _set(played, created_at=old)
    await _new(client)
    status = {s["id"]: s["status"] for s in await _simulations(client)}
    assert status[unstarted] == "ABANDONED"
    assert status[recent] == status[played] == "ACTIVE"


# ---------------------------------------------------------------------------
# Retry and deal
# ---------------------------------------------------------------------------


async def test_identical_retries_get_one_feedback(client, model) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    model.simulated_latency_seconds = 0.3
    body = {"original_answer": STRONG_ANSWER, "retry_answer": OTHER_ANSWER}
    url = f"/simulations/{simulation_id}/retry"
    responses = await _at_once(client, url, body, body)
    responses.append(await client.post(url, json=body))  # and once more later
    assert [r.status_code for r in responses] == [200] * 3
    assert len({str(r.json()["feedback"]) for r in responses}) == 1
    assert len(model.sent("RETRY_FEEDBACK")) == 1
    assert len(await _events(client, simulation_id, "judge_retry_feedback")) == 1


async def test_retries_are_limited(client, model, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "MAX_RETRY_ATTEMPTS", 2)
    simulation_id = await _retry_phase(client)
    url = f"/simulations/{simulation_id}/retry"
    bodies = [{"original_answer": STRONG_ANSWER, "retry_answer": f"{n} pay now."} for n in range(3)]
    assert [(await client.post(url, json=b)).status_code for b in bodies] == [200, 200, 409]
    assert (await client.post(url, json=bodies[0])).status_code == 200  # a saved one is free
    assert len(model.sent("RETRY_FEEDBACK")) == 2
    await _post(client, simulation_id, "complete")


async def test_deal_rounds_are_limited_but_can_always_be_ended(client, model, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "MAX_DEAL_ROUNDS", 2)
    simulation_id = await _deal_phase(client)
    url = f"/simulations/{simulation_id}/deal"
    statuses = [
        (await client.post(url, json={"message": f"$25k for {n}%"})).status_code for n in (4, 5, 6)
    ]
    assert statuses == [200, 200, 409]
    assert len(await _events(client, simulation_id, "founder_deal_message")) == 2
    result = await _post(client, simulation_id, "deal", message="$25k for 6%", finalize=True)
    assert result["simulation"]["status"] == "COMPLETED"


async def test_only_one_of_two_different_offers_is_accepted(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    model.simulated_latency_seconds = 0.3
    offers = ({"message": "$25k for 4%"}, {"message": "$25k for 9%"})
    responses = await _at_once(client, f"/simulations/{simulation_id}/deal", *offers)
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(await _events(client, simulation_id, "founder_deal_message")) == 1
    assert len(model.sent("DEAL_NEGOTIATION")) == 1


async def test_finished_deal_sent_again_returns_its_scorecards(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    body = {"message": "$25k for 4%", "finalize": True}
    first = await _post(client, simulation_id, "deal", **body)
    calls = len(model.requests)
    again = await _post(client, simulation_id, "deal", **body)
    for key in ("judge_response", "deal_scorecard", "final_scorecard"):
        assert again[key] == first[key]
    assert len(model.requests) == calls
    url = f"/simulations/{simulation_id}/deal"
    for other in ({"message": "$25k for 9%", "finalize": True}, {"message": "$25k for 4%"}):
        assert (await client.post(url, json=other)).status_code == 409


async def test_completing_during_a_running_deal_is_refused(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    model.simulated_latency_seconds = 0.4

    async def complete():
        await asyncio.sleep(0.2)
        return await client.post(f"/simulations/{simulation_id}/complete")

    deal, completed = await asyncio.gather(
        client.post(f"/simulations/{simulation_id}/deal", json={"message": "$25k for 4%"}),
        complete(),
    )
    assert (deal.status_code, completed.status_code) == (200, 409)
    assert (await _state(client, simulation_id))["current_phase"] == "DEAL"


# ---------------------------------------------------------------------------
# Crashes, expired claims and late results
# ---------------------------------------------------------------------------


async def test_claim_of_a_dead_worker_blocks_until_it_expires(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    url, body = f"/simulations/{simulation_id}/answer", {"answer": STRONG_ANSWER}
    claim = {"operation_token": uuid.uuid4(), "operation_fingerprint": "other"}
    await _set(simulation_id, **claim, operation_expires_at=datetime.now(UTC) + timedelta(minutes=5))
    assert (await client.post(url, json=body)).status_code == 409
    assert await _events(client, simulation_id, "founder_answer") == []
    await _set(simulation_id, operation_expires_at=datetime.now(UTC) - timedelta(seconds=1))
    assert (await client.post(url, json=body)).status_code == 200


async def test_same_request_waits_for_a_dead_worker_then_takes_over(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    await _set(
        simulation_id,
        operation_token=uuid.uuid4(),
        operation_fingerprint=fingerprint("answer", 1, STRONG_ANSWER),
        operation_expires_at=datetime.now(UTC) + timedelta(seconds=1),
    )
    await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    assert (await _state(client, simulation_id))["battle_round_count"] == 2


@pytest.mark.parametrize("failure", [None, ModelTimeoutError, "cancel"])
async def test_claim_is_released_however_the_request_ends(client, model, failure) -> None:  # noqa: F811
    simulation_id = await _new(client)
    url = f"/simulations/{simulation_id}/answer"
    if failure == "cancel":
        model.simulated_latency_seconds = 5
        request = asyncio.create_task(client.post(url, json={"answer": STRONG_ANSWER}))
        await asyncio.sleep(0.4)
        assert (await _row(simulation_id)).operation_token is not None
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request
        model.simulated_latency_seconds = 0
    else:
        model.queue["BATTLE_QUESTION"] = [failure] if failure else []
        await client.post(url, json={"answer": STRONG_ANSWER})
    row = await _row(simulation_id)
    assert (row.operation_token, row.operation_expires_at) == (None, None)
    if failure:
        await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
        assert len(await _events(client, simulation_id, "founder_answer")) == 1


@pytest.mark.parametrize("last_round", [False, True], ids=["question", "scorecard"])
async def test_late_result_cannot_replace_newer_state(client, model, monkeypatch, last_round) -> None:  # noqa: F811
    """Worker A is slower than its claim. Worker B takes over with an edited
    answer. What A then brings belongs to a text that is gone."""
    simulation_id = await (_last_round if last_round else _new)(client)
    monkeypatch.setattr(Settings, "operation_lease_seconds", 0.3)
    url = f"/simulations/{simulation_id}/answer"
    model.simulated_latency_seconds = 1.0
    slow = asyncio.create_task(client.post(url, json={"answer": STRONG_ANSWER}))
    await asyncio.sleep(0.6)
    model.simulated_latency_seconds = 0
    newer = await client.post(url, json={"answer": OTHER_ANSWER})
    assert newer.status_code == 200
    state = await _state(client, simulation_id)
    assert (await slow).status_code == 409
    assert await _state(client, simulation_id) == state
    saved = (await _events(client, simulation_id, "founder_answer"))[-1]
    assert saved["content"] == OTHER_ANSWER
    if last_round:
        card = (await _scorecards(client, simulation_id))["pitch"]
        assert card == newer.json()["pitch_scorecard"]
    else:
        assert len(await _events(client, simulation_id, "judge_question")) == 2


async def test_late_scorecard_is_not_saved_by_a_worker_without_a_claim(
    client, model, monkeypatch  # noqa: F811
) -> None:
    """A newer worker holds the claim but hasn't saved anything yet."""
    simulation_id = await _last_round(client)
    model.simulated_latency_seconds = 0.5
    slow = asyncio.create_task(
        client.post(f"/simulations/{simulation_id}/answer", json={"answer": STRONG_ANSWER})
    )
    await asyncio.sleep(0.3)
    await _set(simulation_id, operation_token=uuid.uuid4())
    assert (await slow).status_code == 409
    assert (await _scorecards(client, simulation_id))["pitch"] is None


async def test_no_database_connection_is_held_during_a_model_call(client, model) -> None:  # noqa: F811
    held = []
    generate = model.generate

    async def watched(request):
        held.append((request.metadata["task"], engine.pool.checkedout()))
        return await generate(request)

    model.generate = watched
    simulation_id = await _retry_phase(client)
    await _post(client, simulation_id, "retry", original_answer=STRONG_ANSWER, retry_answer="Now 50.")
    await _post(client, simulation_id, "deal", message="$25k for 4%", finalize=True)
    assert {task for task, _ in held} == {
        "BATTLE_QUESTION", "PITCH_SCORING", "RETRY_FEEDBACK", "DEAL_NEGOTIATION", "DEAL_SCORING",
    }  # fmt: skip
    assert [count for _, count in held] == [0] * len(held)
