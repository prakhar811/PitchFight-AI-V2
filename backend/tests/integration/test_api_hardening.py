"""The API's promises when requests are wrong, repeated or simultaneous, or
when something behind it fails. Real app and databases, scripted model."""

import asyncio
import uuid

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.ai.model_errors import ModelTimeoutError, ModelUnavailableError
from app.database.postgres import async_session_maker
from app.models import JudgePersona, SimulationSession
from app.repositories.pitch_repository import PitchRepository
from app.repositories.redis_session_state_repository import RedisSessionStateRepository
from app.services.simulation_service import SimulationService
from app.services.simulation_workflow_service import MAX_BATTLE_ROUNDS
from scripts.test_live_end_to_end import PASSWORD, PITCH
from tests.integration.test_fake_provider_workflow import (  # noqa: F401  (client is a fixture)
    STRONG_ANSWER,
    _post,
    _start,
    client,
)
from tests.integration.test_scoring_workflow import (  # noqa: F401  (model is a fixture)
    _deal_phase,
    _last_round,
    _state,
    model,
)

NUL = "a\u0000b"
LONG = "x" * 4001


async def _events(client, simulation_id, *types) -> list[dict]:  # noqa: F811
    response = await client.get(f"/simulations/{simulation_id}/conversation")
    return [e for e in response.json()["events"] if not types or e["event_type"] in types]


async def _new(client) -> str:  # noqa: F811
    return (await _start(client, "skeptical_vc"))["simulation"]["id"]


async def _retry_phase(client) -> str:  # noqa: F811
    simulation_id = await _last_round(client)
    await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    return simulation_id


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        {"problem": "  \n"}, {"problem": None}, {"problem": LONG}, {"problem": NUL},
        {"problem": "\ud800"}, {"startup_name": "x" * 256}, {"ask": LONG}, {"ask": NUL},
    ],
    ids=["blank", "null", "long", "nul", "surrogate", "name", "optional long", "optional nul"],
)  # fmt: skip
async def test_bad_pitch_fields_are_a_422_on_create_and_update(client, change) -> None:  # noqa: F811
    import json

    def body(data):  # httpx refuses to encode a lone surrogate, clients may not
        return {"content": json.dumps(data), "headers": {"content-type": "application/json"}}

    assert (await client.post("/pitches", **body(PITCH | change))).status_code == 422
    pitch = (await client.post("/pitches", json=PITCH)).json()
    assert (await client.patch(f"/pitches/{pitch['id']}", **body(change))).status_code == 422
    assert (await client.get(f"/pitches/{pitch['id']}")).json() == pitch


async def test_blank_optional_pitch_fields_are_saved_as_null(client) -> None:  # noqa: F811
    response = await client.post("/pitches", json=PITCH | {"ask": "", "traction": "  "})
    assert response.status_code == 201
    assert (response.json()["ask"], response.json()["traction"]) == (None, None)


@pytest.mark.parametrize("text", ["", "   ", LONG, NUL], ids=["empty", "blank", "long", "nul"])
async def test_bad_messages_never_reach_the_model_or_the_record(client, model, text) -> None:  # noqa: F811
    simulation_id = await _new(client)
    calls, before = len(model.requests), await _events(client, simulation_id)
    for action, body in (
        ("answer", {"answer": text}),
        ("retry", {"original_answer": "We have users.", "retry_answer": text}),
        ("retry", {"original_answer": text, "retry_answer": "We have users."}),
        ("deal", {"message": text}),
    ):
        response = await client.post(f"/simulations/{simulation_id}/{action}", json=body)
        assert response.status_code == 422, action
    assert len(model.requests) == calls
    assert await _events(client, simulation_id) == before


async def test_longest_answer_is_saved_whole(client) -> None:  # noqa: F811
    simulation_id = await _new(client)
    answer = ("é" * 3999) + "!"
    await _post(client, simulation_id, "answer", answer=answer)
    assert (await _events(client, simulation_id, "founder_answer"))[0]["content"] == answer


@pytest.mark.parametrize(
    "url",
    [
        "/simulations?limit=0", "/simulations?limit=101", "/simulations?offset=-1",
        "/simulations?offset=99999999999999999999", "/simulations?status=DONE",
        "/pitches?limit=0", "/pitches?offset=-1", "/scores?limit=0", "/scores?scorecard_type=X",
        "/simulations/not-a-uuid", "/scores/not-a-uuid", "/pitches/not-a-uuid",
    ],
)  # fmt: skip
async def test_bad_query_and_path_values_are_a_422(client, url) -> None:  # noqa: F811
    assert (await client.get(url)).status_code == 422


async def test_validation_errors_do_not_echo_the_input(client) -> None:  # noqa: F811
    secret = "hunter2"
    response = await client.post("/auth/register", json={"email": "bad", "password": secret})
    assert response.status_code == 422
    assert secret not in response.text
    assert {"loc", "msg", "type"} == set(response.json()["detail"][0])


async def test_oversized_body_is_a_413(client) -> None:  # noqa: F811
    assert (await client.post("/pitches", json=PITCH | {"ask": "x" * 300_000})).status_code == 413


# ---------------------------------------------------------------------------
# Starting
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "status"),
    [(ModelTimeoutError, 504), (ModelUnavailableError, 503), ("not json", 502)],
)
async def test_failed_first_question_leaves_nothing_behind(
    client, model, mongo_conversations_collection, redis_test_client, error, status  # noqa: F811
) -> None:
    conversations = await mongo_conversations_collection.count_documents({})
    keys = await redis_test_client.dbsize()
    pitch = (await client.post("/pitches", json=PITCH)).json()
    body = {"pitch_id": pitch["id"], "persona_type": "skeptical_vc", "difficulty": "JUDGE"}
    model.queue["BATTLE_QUESTION"] = [error]
    assert (await client.post("/simulations", json=body)).status_code == status
    assert (await client.get("/simulations")).json()["items"] == []
    assert await mongo_conversations_collection.count_documents({}) == conversations
    assert await redis_test_client.dbsize() == keys
    assert (await client.post("/simulations", json=body)).status_code == 201


async def test_simulation_without_a_question_cannot_be_answered(client) -> None:  # noqa: F811
    """What a crash in the middle of starting leaves behind."""
    simulation_id = await _new(client)
    async with async_session_maker() as session:
        await session.execute(
            update(SimulationSession)
            .where(SimulationSession.id == uuid.UUID(simulation_id))
            .values(battle_round_count=0)
        )
        await session.commit()
    response = await client.post(f"/simulations/{simulation_id}/answer", json={"answer": "Hi all"})
    assert response.status_code == 409


async def test_disabled_judge_cannot_be_chosen(client) -> None:  # noqa: F811
    persona_type = f"test_{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        persona = JudgePersona(
            persona_type=persona_type, name="n", description="d", config_key="k", active=False
        )
        session.add(persona)
        await session.commit()
        try:
            pitch = (await client.post("/pitches", json=PITCH)).json()
            body = {"pitch_id": pitch["id"], "persona_type": persona_type, "difficulty": "JUDGE"}
            assert (await client.post("/simulations", json=body)).status_code == 404
        finally:
            await session.delete(persona)
            await session.commit()


# ---------------------------------------------------------------------------
# Repeated and simultaneous requests
# ---------------------------------------------------------------------------


async def test_answer_sent_again_after_a_failure_is_saved_once(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    model.queue["BATTLE_QUESTION"] = [ModelTimeoutError]
    url = f"/simulations/{simulation_id}/answer"
    assert (await client.post(url, json={"answer": STRONG_ANSWER})).status_code == 504
    await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    assert len(await _events(client, simulation_id, "founder_answer")) == 1


async def test_same_answer_twice_at_once_is_one_round(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    model.simulated_latency_seconds = 0.2
    url = f"/simulations/{simulation_id}/answer"
    responses = await asyncio.gather(
        *(client.post(url, json={"answer": STRONG_ANSWER, "round": 1}) for _ in range(3))
    )
    assert [r.status_code for r in responses] == [200] * 3
    assert len({r.json()["judge_question"]["question"] for r in responses}) == 1
    assert len(await _events(client, simulation_id, "founder_answer")) == 1
    assert len(await _events(client, simulation_id, "judge_question", "judge_followup")) == 2
    assert (await _state(client, simulation_id))["battle_round_count"] == 2


async def test_two_different_answers_at_once_make_one_question(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    model.simulated_latency_seconds = 0.2
    url = f"/simulations/{simulation_id}/answer"
    await asyncio.gather(*(client.post(url, json={"answer": f"{STRONG_ANSWER} {i}"}) for i in "ab"))
    rounds = [e["round"] for e in await _events(client, simulation_id, "judge_question")]
    assert rounds == [1, 2]
    assert (await _state(client, simulation_id))["battle_round_count"] == 2


async def test_answer_for_a_finished_round(client, model) -> None:  # noqa: F811
    simulation_id = await _new(client)
    first = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER, round=1)
    calls = len(model.requests)
    # The reply got lost and the client sends it again: same reply, no new round.
    again = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER, round=1)
    assert again["judge_question"]["question"] == first["judge_question"]["question"]
    url = f"/simulations/{simulation_id}/answer"
    for body in ({"answer": "Another text", "round": 1}, {"answer": STRONG_ANSWER, "round": 5}):
        assert (await client.post(url, json=body)).status_code == 409
    assert len(model.requests) == calls
    assert (await _state(client, simulation_id))["battle_round_count"] == 2


async def test_crash_between_question_and_round_count_can_be_finished(
    client, model, monkeypatch  # noqa: F811
) -> None:
    simulation_id = await _new(client)

    async def crash(*args, **kwargs):
        raise OperationalError("UPDATE SECRET", {}, Exception("SECRET host"))

    url, body = f"/simulations/{simulation_id}/answer", {"answer": STRONG_ANSWER, "round": 1}
    with monkeypatch.context() as patch:
        patch.setattr(SimulationService, "update_runtime_checkpoint", crash)
        response = await client.post(url, json=body)
    assert response.status_code == 503
    assert "SECRET" not in response.text
    calls = len(model.requests)
    assert (await client.post(url, json=body)).status_code == 200
    assert len(model.requests) == calls
    assert len(await _events(client, simulation_id, "judge_question")) == 2
    assert (await _state(client, simulation_id))["battle_round_count"] == 2


async def test_same_deal_message_twice_at_once_is_one_round(client, model) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    model.simulated_latency_seconds = 0.2
    url = f"/simulations/{simulation_id}/deal"
    responses = await asyncio.gather(
        *(client.post(url, json={"message": "$25k for 4%", "round": 1}) for _ in range(2))
    )
    assert [r.status_code for r in responses] == [200, 200]
    assert len({str(r.json()["judge_response"]) for r in responses}) == 1
    assert len(await _events(client, simulation_id, "founder_deal_message")) == 1
    assert len(await _events(client, simulation_id, "judge_deal_response")) == 1
    assert (await _state(client, simulation_id))["deal_round_count"] == 1


async def test_deal_message_for_a_finished_round(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    first = await _post(client, simulation_id, "deal", message="$25k for 4%", round=1)
    again = await _post(client, simulation_id, "deal", message="$25k for 4%", round=1)
    assert again["judge_response"] == first["judge_response"]
    response = await client.post(
        f"/simulations/{simulation_id}/deal", json={"message": "$25k for 5%", "round": 1}
    )
    assert response.status_code == 409
    assert (await _state(client, simulation_id))["deal_round_count"] == 1


async def test_finalizing_again_after_failed_scoring_adds_no_round(client, model) -> None:  # noqa: F811
    simulation_id = await _deal_phase(client)
    model.queue["DEAL_SCORING"] = [ModelTimeoutError]
    url, body = f"/simulations/{simulation_id}/deal", {"message": "$25k for 4%", "finalize": True}
    assert (await client.post(url, json=body)).status_code == 504
    before = await _events(client, simulation_id)
    result = await _post(client, simulation_id, "deal", **body)
    assert result["simulation"]["status"] == "COMPLETED"
    assert result["judge_response"]["response"] == before[-1]["content"]
    assert await _events(client, simulation_id) == before


async def test_finalizing_again_with_the_latest_round_adds_no_round(client, model) -> None:  # noqa: F811
    """The client loaded the latest state after the failure, as the app does."""
    simulation_id = await _deal_phase(client)
    model.queue["DEAL_SCORING"] = [ModelTimeoutError]
    url, body = f"/simulations/{simulation_id}/deal", {"message": "$25k for 4%", "finalize": True}
    assert (await client.post(url, json=body | {"round": 1})).status_code == 504
    before = await _events(client, simulation_id)
    await _post(client, simulation_id, "deal", **body, round=2)
    assert await _events(client, simulation_id) == before


@pytest.mark.parametrize("round_", [{}, {"round": 1}], ids=["no round", "round"])
async def test_crash_between_deal_reply_and_round_count(client, model, monkeypatch, round_) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)

    async def crash(*args, **kwargs):
        raise OperationalError("UPDATE", {}, Exception())

    url, body = f"/simulations/{simulation_id}/deal", {"message": "$25k for 4%"} | round_
    with monkeypatch.context() as patch:
        patch.setattr(SimulationService, "update_runtime_checkpoint", crash)
        assert (await client.post(url, json=body)).status_code == 503
    calls, before = len(model.requests), await _events(client, simulation_id)
    # Another text first: the founder hasn't seen the reply it would answer.
    assert (await client.post(url, json=body | {"message": "9%"})).status_code == 409
    again = await _post(client, simulation_id, "deal", **{"message": "$25k for 4%", "round": 1})
    assert again["judge_response"]["response"] == before[-1]["content"]
    assert (len(model.requests), await _events(client, simulation_id)) == (calls, before)
    assert (await _state(client, simulation_id))["deal_round_count"] == 1


async def test_first_deal_round_is_one(client) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    url = f"/simulations/{simulation_id}/deal"
    assert (await client.post(url, json={"message": "$25k for 4%", "round": 2})).status_code == 409
    assert (await _state(client, simulation_id))["current_phase"] == "RETRY"


async def test_state_missed_by_redis_is_rebuilt(client, redis_test_client) -> None:  # noqa: F811
    simulation_id = await _new(client)
    keys = [k async for k in redis_test_client.scan_iter(f"*{simulation_id}*")]
    assert len(keys) == 1
    old = await redis_test_client.hgetall(keys[0])
    await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
    after = await _state(client, simulation_id)
    await redis_test_client.hset(keys[0], mapping=old)  # as if Redis had been down
    assert await _state(client, simulation_id) == after


async def test_completing_twice_at_once(client) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    url = f"/simulations/{simulation_id}/complete"
    responses = await asyncio.gather(*(client.post(url) for _ in range(4)))
    assert [r.status_code for r in responses] == [200] * 4
    assert len({r.json()["final_scorecard"]["id"] for r in responses}) == 1


async def test_deal_and_complete_at_once_end_consistently(client) -> None:  # noqa: F811
    for _ in range(4):
        simulation_id = await _retry_phase(client)
        deal, complete = await asyncio.gather(
            client.post(f"/simulations/{simulation_id}/deal", json={"message": "$25k for 4%"}),
            client.post(f"/simulations/{simulation_id}/complete"),
        )
        state = await _state(client, simulation_id)
        ended = (state["status"], state["current_phase"], state["deal_status"])
        if complete.status_code == 200:
            assert ended == ("COMPLETED", "COMPLETED", "SKIPPED")
            assert deal.status_code == 409
        else:
            assert (complete.status_code, deal.status_code) == (409, 200)
            assert ended == ("ACTIVE", "DEAL", "AVAILABLE")
            final = (await client.get(f"/simulations/{simulation_id}/scorecards")).json()["final"]
            assert final is None


# ---------------------------------------------------------------------------
# Retry
# ---------------------------------------------------------------------------


async def test_retry_must_be_of_an_answer_the_founder_gave(client, model) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    url = f"/simulations/{simulation_id}/retry"
    body = {"original_answer": "We have a billion users.", "retry_answer": "We have 40."}
    before = await _events(client, simulation_id)
    assert (await client.post(url, json=body)).status_code == 409
    assert await _events(client, simulation_id) == before
    await _post(client, simulation_id, "retry", original_answer=STRONG_ANSWER, retry_answer="Better, 40 pay.")
    assert [e for e in await _events(client, simulation_id) if e["sequence"] <= len(before)] == before


async def test_retry_sent_again_after_a_failure_is_saved_once(client, model) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    model.queue["RETRY_FEEDBACK"] = [ModelTimeoutError]
    url = f"/simulations/{simulation_id}/retry"
    body = {"original_answer": STRONG_ANSWER, "retry_answer": "40 of them pay now."}
    assert (await client.post(url, json=body)).status_code == 504
    assert (await client.post(url, json=body)).status_code == 200
    assert len(await _events(client, simulation_id, "founder_retry_answer")) == 1


# ---------------------------------------------------------------------------
# Failures behind the API
# ---------------------------------------------------------------------------


async def test_unsupported_judge_version_is_a_409(client) -> None:  # noqa: F811
    simulation_id = await _new(client)
    async with async_session_maker() as session:
        await session.execute(
            update(SimulationSession)
            .where(SimulationSession.id == uuid.UUID(simulation_id))
            .values(judge_config_version="skeptical_vc-v99")
        )
        await session.commit()
    response = await client.post(f"/simulations/{simulation_id}/answer", json={"answer": "We have users."})
    assert response.status_code == 409
    assert "v99" not in response.text and ".md" not in response.text


async def test_database_outage_is_a_503_without_details(client, monkeypatch) -> None:  # noqa: F811
    for error in (OperationalError("SELECT SECRET", {}, Exception()), ConnectionRefusedError("SECRET")):

        async def broken(*args, _error=error, **kwargs):
            raise _error

        with monkeypatch.context() as patch:
            patch.setattr(PitchRepository, "list_by_user", broken)
            response = await client.get("/pitches")
        assert response.status_code == 503
        assert "SECRET" not in response.text


async def test_state_is_readable_while_redis_is_down(client, monkeypatch) -> None:  # noqa: F811
    simulation_id = await _new(client)
    before = await _state(client, simulation_id)

    async def down(*args, **kwargs):
        raise RedisConnectionError("SECRET")

    for name in ("get_state", "set_state", "update_state"):
        monkeypatch.setattr(RedisSessionStateRepository, name, down)
    assert await _state(client, simulation_id) == before
    await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)


async def test_not_found_messages_are_readable(client) -> None:  # noqa: F811
    response = await client.get(f"/simulations/{uuid.uuid4()}")
    assert (response.status_code, response.json()) == (404, {"detail": "Simulation not found"})


# ---------------------------------------------------------------------------
# Scores, history, conversation
# ---------------------------------------------------------------------------


async def _second_user(client) -> dict[str, str]:  # noqa: F811
    credentials = {"email": f"{uuid.uuid4()}@example.com", "password": PASSWORD}
    await client.post("/auth/register", json=credentials)
    login = (await client.post("/auth/login", json=credentials)).json()
    return {"Authorization": f"Bearer {login['access_token']}"}


@pytest.fixture
async def stranger(client):  # noqa: F811
    from sqlalchemy import delete

    from app.models import User

    headers = await _second_user(client)
    yield headers
    user = (await client.get("/auth/me", headers=headers)).json()
    async with async_session_maker() as session:
        await session.execute(delete(User).where(User.id == uuid.UUID(user["id"])))
        await session.commit()


async def test_scores_list_and_detail(client, model, stranger) -> None:  # noqa: F811
    assert (await client.get("/scores")).json() == {"items": [], "limit": 20, "offset": 0}
    simulation_id = await _deal_phase(client)
    await _post(client, simulation_id, "deal", message="$25k for 4%", finalize=True)
    await _new(client)  # unfinished: nothing to list
    calls = len(model.requests)

    items = (await client.get("/scores")).json()["items"]
    assert [i["scorecard_type"] for i in items] == ["FINAL", "DEAL", "PITCH"]
    assert {i["simulation_id"] for i in items} == {simulation_id}
    assert items[0]["startup_name"] == PITCH["startup_name"]
    only = (await client.get("/scores?scorecard_type=DEAL")).json()["items"]
    assert only == [items[1]]
    page = (await client.get("/scores?limit=1&offset=2")).json()["items"]
    assert page == [items[2]]

    saved = (await client.get(f"/simulations/{simulation_id}/scorecards")).json()
    for item in items:
        detail = (await client.get(f"/scores/{item['id']}")).json()
        assert detail == saved[item["scorecard_type"].lower()]
        assert (await client.get(f"/scores/{item['id']}", headers=stranger)).status_code == 404
    assert (await client.get("/scores", headers=stranger)).json()["items"] == []
    assert (await client.get(f"/scores/{uuid.uuid4()}")).status_code == 404
    for url in ("/scores", f"/scores/{items[0]['id']}"):
        assert (await client.get(url, headers={"Authorization": "Bearer bad"})).status_code == 401
    assert len(model.requests) == calls  # reading never scores


async def test_history_status_filter_and_order(client) -> None:  # noqa: F811
    done = await _retry_phase(client)
    await _post(client, done, "complete")
    active = await _new(client)
    items = (await client.get("/simulations")).json()["items"]
    assert [i["id"] for i in items] == [active, done]
    assert items[0]["final_score"] is None and items[1]["final_score"] is not None
    only = (await client.get("/simulations?status=COMPLETED")).json()["items"]
    assert [i["id"] for i in only] == [done]


async def test_pitch_list_pages(client) -> None:  # noqa: F811
    for i in range(3):
        await client.post("/pitches", json=PITCH | {"startup_name": f"P{i}"})
    names = [p["startup_name"] for p in (await client.get("/pitches?limit=2&offset=1")).json()]
    assert names == ["P1", "P0"]


async def test_conversation_pages(client) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    url = f"/simulations/{simulation_id}/conversation"
    whole = (await client.get(url)).json()
    assert len(whole["events"]) == MAX_BATTLE_ROUNDS * 2
    assert whole["next_after"] is None
    seen, after = [], 0
    while after is not None:
        page = (await client.get(f"{url}?limit=5&after={after}")).json()
        assert len(page["events"]) <= 5
        seen += page["events"]
        after = page["next_after"]
    assert seen == whole["events"]
    for bad in ("limit=0", "limit=501", "after=-1"):
        assert (await client.get(f"{url}?{bad}")).status_code == 422


async def test_every_simulation_route_hides_it_from_strangers(client, stranger) -> None:  # noqa: F811
    simulation_id = await _retry_phase(client)
    before = await _events(client, simulation_id)
    for method, path, body in (
        ("GET", "", None), ("GET", "/conversation", None), ("GET", "/scorecards", None),
        ("POST", "/answer", {"answer": "We have users."}), ("POST", "/complete", None),
        ("POST", "/retry", {"original_answer": STRONG_ANSWER, "retry_answer": "Better now."}),
        ("POST", "/deal", {"message": "$25k for 4%"}),
    ):  # fmt: skip
        url = f"/simulations/{simulation_id}{path}"
        response = await client.request(method, url, json=body, headers=stranger)
        assert response.status_code == 404, path
    assert await _events(client, simulation_id) == before


async def test_editing_a_pitch_leaves_the_simulation_alone(client) -> None:  # noqa: F811
    pitch = (await client.post("/pitches", json=PITCH)).json()
    body = {"pitch_id": pitch["id"], "persona_type": "skeptical_vc", "difficulty": "JUDGE"}
    simulation = (await client.post("/simulations", json=body)).json()["simulation"]
    await client.patch(f"/pitches/{pitch['id']}", json={"problem": "Changed."})
    after = await _state(client, simulation["id"])
    assert after["pitch_snapshot"] == simulation["pitch_snapshot"]


# ---------------------------------------------------------------------------
# The whole journey
# ---------------------------------------------------------------------------


async def test_whole_journey_through_the_api(client, redis_test_client) -> None:  # noqa: F811
    """Registered and logged in by the fixture. Nothing but HTTP from there."""
    assert (await client.get("/auth/me")).status_code == 200
    judge = (await client.get("/judge-personas")).json()[0]
    pitch = (await client.post("/pitches", json=PITCH)).json()
    body = {"pitch_id": pitch["id"], "persona_type": judge["persona_type"], "difficulty": "JUDGE"}
    started = await client.post("/simulations", json=body)
    assert started.status_code == 201
    simulation_id = started.json()["simulation"]["id"]

    for action, early in (
        ("retry", {"original_answer": "We have users.", "retry_answer": "We have 40."}),
        ("deal", {"message": "$25k for 4%"}),
        ("complete", None),
    ):
        response = await client.post(f"/simulations/{simulation_id}/{action}", json=early)
        assert response.status_code == 409, action

    for round_ in range(1, MAX_BATTLE_ROUNDS + 1):
        result = await _post(client, simulation_id, "answer", answer=STRONG_ANSWER, round=round_)
        assert (result["judge_question"] is None) == (round_ == MAX_BATTLE_ROUNDS)
    pitch_card = result["pitch_scorecard"]
    assert result["simulation"]["current_phase"] == "RETRY"

    await _post(client, simulation_id, "retry", original_answer=STRONG_ANSWER, retry_answer="40 pay.")
    await _post(client, simulation_id, "deal", message="$25k for 4%", round=1)
    ended = await _post(client, simulation_id, "deal", message="5% then", finalize=True, round=2)
    assert ended["simulation"]["status"] == "COMPLETED"

    # Everything stays readable once the live state is gone, and is final.
    assert [k async for k in redis_test_client.scan_iter(f"*{simulation_id}*")] == []
    row = (await client.get("/simulations")).json()["items"][0]
    assert (row["id"], row["final_score"]) == (simulation_id, ended["final_scorecard"]["overall_score"])
    assert (await client.get(f"/scores/{pitch_card['id']}")).json() == pitch_card
    events = await _events(client, simulation_id)
    assert [e["sequence"] for e in events] == list(range(1, MAX_BATTLE_ROUNDS * 2 + 7))
    for action, late in (
        ("answer", {"answer": STRONG_ANSWER}),
        ("retry", {"original_answer": STRONG_ANSWER, "retry_answer": "41 pay."}),
        ("deal", {"message": "3%"}),
    ):
        response = await client.post(f"/simulations/{simulation_id}/{action}", json=late)
        assert response.status_code == 409, action
    again = await _post(client, simulation_id, "complete")
    assert again["already_completed"] and again["final_scorecard"] == ended["final_scorecard"]
    assert await _events(client, simulation_id) == events
