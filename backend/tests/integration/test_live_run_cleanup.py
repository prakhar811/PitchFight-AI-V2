"""The live test script must delete its own data and nothing else.

An earlier version deleted every conversation in Mongo and every live session
in Redis. Each test here puts someone else's data in the very same stores,
runs the script or its cleanup, and checks that data is byte-for-byte intact.
Uses the isolated test Mongo/Redis and the fake provider only.
"""

import uuid

import pytest
from sqlalchemy import delete, select

from app.api import deps
from app.database.postgres import async_session_maker
from app.models import Difficulty, Pitch, SimulationSession, User
from app.repositories.mongo_conversation_repository import MongoConversationRepository
from app.repositories.redis_session_state_repository import (
    RedisSessionStateRepository,
    session_state_key,
)
from app.repositories.session_repository import SimulationSessionRepository
from scripts import live_test_run, test_live_end_to_end
from scripts.live_test_run import CleanupIncompleteError, LiveTestRun


@pytest.fixture(autouse=True)
def fake_provider_only(monkeypatch) -> None:
    """Whatever .env says, no test here can reach a real model."""
    monkeypatch.setattr(deps.settings, "MODEL_DEFAULT_ALIAS", "fake")
    for name in ("MODEL_NEMOTRON_BASE_URL", "MODAL_KEY", "MODAL_SECRET", "NVIDIA_API_KEY"):
        monkeypatch.setattr(deps.settings, name, None)
    monkeypatch.setattr(deps, "_model_router", None)


async def _add_simulation(user_id, pitch_id, persona, conversations, redis_client) -> uuid.UUID:
    async with async_session_maker() as session:
        row = await SimulationSessionRepository(session).create(
            user_id=user_id,
            pitch_id=pitch_id,
            judge_persona_id=persona.id,
            pitch_snapshot={"startup_name": "Unrelated"},
            judge_config_version="skeptical_vc-v1",
            difficulty=Difficulty.INVESTOR,
        )
        await session.commit()
        simulation_id = row.id
    await MongoConversationRepository(conversations).create_for_simulation(simulation_id)
    await RedisSessionStateRepository(redis_client).set_state(simulation_id, {"attack_tag": "Moat"})
    return simulation_id


@pytest.fixture
async def unrelated(user, pitch, judge_persona, mongo_conversations_collection, redis_test_client):
    """Another user's simulation, plus data with no Postgres owner at all.
    Yields a function that returns the current state of all of it."""
    mongo, redis = mongo_conversations_collection, redis_test_client
    owned = await _add_simulation(user.id, pitch.id, judge_persona, mongo, redis)
    orphan = uuid.uuid4()
    await MongoConversationRepository(mongo).create_for_simulation(orphan)
    await redis.hset(session_state_key(orphan), mapping={"orphan": "1"})
    await redis.set(f"judge_config:test-{orphan}", "keep me")

    async def snapshot() -> dict:
        ids = [str(owned), str(orphan)]
        async with async_session_maker() as session:
            rows = [
                await session.scalar(select(model.id).where(model.id == row_id))
                for model, row_id in ((User, user.id), (Pitch, pitch.id), (SimulationSession, owned))
            ]
        return {
            "postgres": rows,
            "mongo": [await mongo.find_one({"simulation_id": i}) for i in ids],
            "redis": [await redis.hgetall(session_state_key(i)) for i in ids],
            "other key": await redis.get(f"judge_config:test-{orphan}"),
        }

    before = await snapshot()
    assert all(before["postgres"] + before["mongo"] + before["redis"] + [before["other key"]])
    yield snapshot

    for simulation_id in (owned, orphan):
        await mongo.delete_one({"simulation_id": str(simulation_id)})
        await redis.delete(session_state_key(simulation_id))
    await redis.delete(f"judge_config:test-{orphan}")
    async with async_session_maker() as session:
        await session.execute(delete(SimulationSession).where(SimulationSession.id == owned))
        await session.commit()


@pytest.fixture
async def run(mongo_conversations_collection, redis_test_client):
    live_run = LiveTestRun(mongo_conversations_collection, redis_test_client)
    yield live_run
    live_run.conversations = mongo_conversations_collection
    await live_run.cleanup()


async def _remains(run: LiveTestRun, mongo) -> dict[str, int]:
    """How much of the run's data still exists, per store."""
    async with async_session_maker() as session:
        users = await session.scalar(select(User.id).where(User.email == run.email))
    ids = run.simulation_ids
    return {
        "users": int(users is not None),
        "conversations": sum([await mongo.count_documents({"simulation_id": str(i)}) for i in ids]),
        "sessions": sum([await run.redis_client.exists(session_state_key(i)) for i in ids]),
    }


GONE = {"users": 0, "conversations": 0, "sessions": 0}
PRESENT = {"users": 1, "conversations": 1, "sessions": 1}


async def test_full_run_removes_only_its_own_data(
    unrelated, run, mongo_conversations_collection
) -> None:
    before = await unrelated()
    await test_live_end_to_end.run_scenario(run)
    assert len(run.simulation_ids) == 1
    assert await _remains(run, mongo_conversations_collection) == PRESENT

    await run.cleanup()

    assert await _remains(run, mongo_conversations_collection) == GONE
    assert await unrelated() == before


async def test_cleanup_finds_data_the_script_never_heard_about(
    unrelated, run, mongo_conversations_collection
) -> None:
    """Killed after the simulation was stored but before its ID came back:
    a new process that knows only the run ID can still clean up."""
    before = await unrelated()
    await test_live_end_to_end.run_scenario(run)
    later = LiveTestRun(run.conversations, run.redis_client, run_id=run.run_id)
    assert later.simulation_ids == set()

    await later.cleanup()

    assert await _remains(run, mongo_conversations_collection) == GONE
    assert await unrelated() == before


async def test_failure_halfway_is_cleaned_up(
    unrelated, run, monkeypatch, mongo_conversations_collection
) -> None:
    before = await unrelated()

    async def broken_create(*args, **kwargs):
        raise RuntimeError("simulated crash after registering")

    monkeypatch.setattr(test_live_end_to_end.PitchRepository, "create", broken_create)
    with pytest.raises(RuntimeError):
        await test_live_end_to_end.run_scenario(run)
    assert (await _remains(run, mongo_conversations_collection))["users"] == 1

    await run.cleanup()

    assert await _remains(run, mongo_conversations_collection) == GONE
    assert await unrelated() == before


async def test_failed_deletion_can_be_repeated(
    unrelated, run, mongo_conversations_collection
) -> None:
    before = await unrelated()
    await test_live_end_to_end.run_scenario(run)

    class BrokenCollection:
        async def delete_one(self, *args):
            raise ConnectionError("mongo went away")

    run.conversations = BrokenCollection()
    with pytest.raises(CleanupIncompleteError, match=str(run.run_id)):
        await run.cleanup()
    # Redis was still cleaned, and Postgres still says what is left over.
    remains = await _remains(run, mongo_conversations_collection)
    assert remains == {"users": 1, "conversations": 1, "sessions": 0}

    run.conversations = mongo_conversations_collection
    await run.cleanup()
    assert await _remains(run, mongo_conversations_collection) == GONE
    assert await unrelated() == before


async def test_cleanup_with_nothing_to_delete_is_harmless(unrelated, run) -> None:
    before = await unrelated()
    await run.cleanup()
    await run.cleanup()
    assert await unrelated() == before


async def test_concurrent_runs_do_not_touch_each_other(run, mongo_conversations_collection) -> None:
    other = LiveTestRun(run.conversations, run.redis_client)
    try:
        await test_live_end_to_end.run_scenario(run)
        await test_live_end_to_end.run_scenario(other)
        await run.cleanup()
        assert await _remains(other, mongo_conversations_collection) == PRESENT
    finally:
        await other.cleanup()


def test_live_runs_use_their_own_databases() -> None:
    from app.core.config import settings
    from tests.integration.conftest import MONGO_TEST_DB_NAME, REDIS_TEST_DB_INDEX

    app_redis = live_test_run.redis.from_url(settings.REDIS_URL)
    live_redis = live_test_run.live_test_redis()
    app_index = app_redis.connection_pool.connection_kwargs.get("db", 0)
    live_index = live_redis.connection_pool.connection_kwargs["db"]
    assert live_index not in (app_index, REDIS_TEST_DB_INDEX)
    assert live_test_run.live_test_conversations().database.name not in (
        settings.MONGO_DB,
        MONGO_TEST_DB_NAME,
    )
