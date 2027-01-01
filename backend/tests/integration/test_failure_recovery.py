"""Outages and provider failures: what the caller is told, what is kept, and
that the same request works afterwards. A database that is down is a client
pointed at a port nobody listens on, so the real containers keep running."""

import asyncio
import uuid

import pytest
import redis.asyncio as redis
from pymongo import AsyncMongoClient
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.model_errors import (
    ModelConfigurationError,
    ModelRateLimitedError,
    ModelStartingError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.model_router import ModelRouter
from app.api import deps
from app.api.v1.routes import health
from app.core.config import settings
from app.core.metrics import metrics
from app.database.mongo import get_conversations_collection
from app.database.postgres import get_db
from app.database.redis import PausingConnectionPool, get_redis_client
from app.main import app, lifespan
from app.repositories.mongo_conversation_repository import MongoConversationRepository
from tests.integration.test_api_hardening import _events, _new
from tests.integration.test_fake_provider_workflow import (  # noqa: F401
    STRONG_ANSWER,
    _post,
    client,
)
from tests.integration.test_scoring_workflow import _answer, _state, model  # noqa: F401

CLOSED = "127.0.0.1:1"
PRIVATE = ("127.0.0.1", "SELECT", "nobody", "Traceback")


@pytest.fixture
async def down(client):  # noqa: F811
    """down("postgres") takes a database away. down() brings them back."""
    engine = create_async_engine(
        f"postgresql+asyncpg://nobody:nobody@{CLOSED}/x", connect_args={"timeout": 1}
    )
    mongo = AsyncMongoClient(f"mongodb://{CLOSED}", serverSelectionTimeoutMS=200)
    cache = redis.Redis.from_pool(
        PausingConnectionPool.from_url(
            f"redis://{CLOSED}", socket_connect_timeout=1, retry=Retry(NoBackoff(), 0)
        )
    )

    async def no_postgres():
        async with async_sessionmaker(engine)() as session:
            yield session

    broken = {
        "postgres": {get_db: no_postgres},
        "mongodb": {get_conversations_collection: lambda: mongo["x"]["y"]},
        "redis": {get_redis_client: lambda: cache},
    }
    normal = dict(app.dependency_overrides)

    def switch(*names: str) -> None:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(normal)
        for name in names:
            app.dependency_overrides.update(broken[name])

    switch.engine = engine
    yield switch
    switch()
    await engine.dispose()
    await mongo.close()
    await cache.aclose()


# ---------------------------------------------------------------------------
# Databases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["postgres", "mongodb"])
async def test_answer_during_an_outage_can_be_repeated(client, model, down, name) -> None:  # noqa: F811
    simulation_id = await _new(client)
    calls = len(model.requests)
    down(name)
    reply = await _answer(client, simulation_id)
    assert reply.status_code == 503, reply.text
    assert reply.json()["code"] == "storage_unavailable" and reply.headers["Retry-After"]
    assert not any(word in reply.text for word in PRIVATE)
    assert len(model.requests) == calls  # no paid call that couldn't be saved

    down()
    assert (await _answer(client, simulation_id)).status_code == 200
    assert len(await _events(client, simulation_id, "founder_answer")) == 1


async def test_everything_works_without_redis(client, model, down, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    known_to_redis = await _new(client)
    down("redis")
    for simulation_id in (known_to_redis, await _new(client)):
        before = await _state(client, simulation_id)
        await _post(client, simulation_id, "answer", answer=STRONG_ANSWER)
        after = await _state(client, simulation_id)
        assert after["battle_round_count"] == before["battle_round_count"] + 1
        down()  # what Redis missed must not hide the answer afterwards
        assert await _state(client, simulation_id) == after
        down("redis")


async def test_question_that_cannot_be_saved_is_asked_again(client, model, monkeypatch) -> None:  # noqa: F811
    """The one place where a model call is lost: its answer existed only in
    memory. The founder's answer is kept and the round isn't counted."""
    simulation_id = await _new(client)
    rounds = (await _state(client, simulation_id))["battle_round_count"]
    original = MongoConversationRepository.append_event

    async def broken(self, simulation_id, event, **kwargs):
        if event["event_type"] in ("judge_question", "judge_followup"):
            raise ConnectionError("SECRET")
        return await original(self, simulation_id, event, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(MongoConversationRepository, "append_event", broken)
        reply = await _answer(client, simulation_id)
    assert reply.status_code >= 500 and "SECRET" not in reply.text
    assert (await _state(client, simulation_id))["battle_round_count"] == rounds
    assert (await _answer(client, simulation_id)).status_code == 200
    assert len(await _events(client, simulation_id, "founder_answer")) == 1


# ---------------------------------------------------------------------------
# The model
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error, status, code, wait",
    [
        (ModelStartingError, 503, "judge_starting", True),
        (ModelRateLimitedError, 503, "judge_rate_limited", True),
        (ModelUnavailableError, 503, "judge_unavailable", True),
        (ModelTimeoutError, 504, "judge_timeout", False),
        (ModelConfigurationError, 503, "judge_misconfigured", False),
    ],
)
async def test_failures_are_told_apart_and_leave_the_round_open(
    client,  # noqa: F811
    model,  # noqa: F811
    error,
    status,
    code,
    wait,
) -> None:
    simulation_id = await _new(client)
    calls = len(model.requests)
    model.queue["BATTLE_QUESTION"] = [error]
    model.queue["BATTLE_FOLLOWUP"] = [error]
    reply = await _answer(client, simulation_id)
    assert (reply.status_code, reply.json()["code"]) == (status, code)
    assert ("Retry-After" in reply.headers) is wait
    assert len(model.requests) == calls + 1  # reported, not repeated
    if error is ModelConfigurationError:
        assert "Simulated failure" not in reply.text
    model.queue.clear()
    assert (await _answer(client, simulation_id)).status_code == 200


async def test_busy_server_says_so_without_asking_the_model(client, model, monkeypatch) -> None:  # noqa: F811
    simulation_id = await _new(client)
    router = ModelRouter(default_alias="fake", max_concurrent=1, queue_seconds=0.05)
    router.register("fake", model)
    monkeypatch.setattr(deps, "_model_router", router)
    calls = len(model.requests)
    async with router.slot():
        reply = await _answer(client, simulation_id)
    assert (reply.status_code, reply.json()["code"]) == (503, "judge_busy")
    assert len(model.requests) == calls
    assert (await _answer(client, simulation_id)).status_code == 200


async def test_cancelled_request_frees_its_place_and_its_claim(client, model, monkeypatch) -> None:  # noqa: F811
    simulation_id = await _new(client)
    router = ModelRouter(default_alias="fake", max_concurrent=1, queue_seconds=0.05)
    router.register("fake", model)
    monkeypatch.setattr(deps, "_model_router", router)
    started = asyncio.Event()
    generate = model.generate

    async def hang(request):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(model, "generate", hang)
    request = asyncio.create_task(_answer(client, simulation_id))
    await started.wait()
    request.cancel()
    await asyncio.gather(request, return_exceptions=True)
    monkeypatch.setattr(model, "generate", generate)
    assert (await _answer(client, simulation_id)).status_code == 200
    assert len(await _events(client, simulation_id, "founder_answer")) == 1


# ---------------------------------------------------------------------------
# Health, metrics, start
# ---------------------------------------------------------------------------


async def test_readiness(client, model, down, monkeypatch) -> None:  # noqa: F811
    calls = len(model.requests)
    reply = await client.get("/health/ready")
    assert (reply.status_code, reply.json()["status"]) == (200, "ready")

    down("redis")
    reply = await client.get("/health/ready")
    assert (reply.status_code, reply.json()["status"]) == (200, "degraded")

    down("mongodb")
    reply = await client.get("/health/ready")
    assert reply.status_code == 503 and reply.json()["checks"]["mongodb"] == "failed"
    assert not any(word in reply.text for word in PRIVATE)

    down()
    with monkeypatch.context() as patch:
        patch.setattr(health, "engine", down.engine)
        reply = await client.get("/health/ready")
        assert reply.status_code == 503 and reply.json()["checks"]["postgres"] == "failed"
    monkeypatch.setattr(deps, "_model_router", ModelRouter(default_alias="nemotron"))
    reply = await client.get("/health/ready")
    assert reply.status_code == 503 and "nemotron" not in reply.text
    assert (await client.get("/health")).status_code == 200  # the process itself is fine
    assert len(model.requests) == calls  # never wakes the model


async def test_metrics_need_their_own_token(client, model, monkeypatch) -> None:  # noqa: F811
    metrics.reset()
    await _new(client)
    monkeypatch.setattr(settings, "METRICS_TOKEN", None)
    assert (await client.get("/metrics")).status_code == 404
    monkeypatch.setattr(settings, "METRICS_TOKEN", "metrics-token")
    assert (await client.get("/metrics")).status_code == 404  # a user's token isn't enough
    text = (
        await client.get("/metrics", headers={"Authorization": "Bearer metrics-token"})
    ).text
    assert 'ai_calls_total{outcome="ok",task="BATTLE_QUESTION"} 1' in text
    assert 'route="/api/v1/simulations"' in text
    assert 'workflow_events_total{event="simulation_started"} 1' in text


async def test_server_starts_without_redis(monkeypatch) -> None:
    async def nothing() -> None:
        return None

    async def refused() -> None:
        raise redis.ConnectionError("SECRET")

    from app import main

    monkeypatch.setattr(main, "configure_logging", lambda *_: None)
    monkeypatch.setattr(main, "ping_redis", refused)
    for name in ("close_redis_client", "close_mongo_client"):
        monkeypatch.setattr(main, name, nothing)
    async with lifespan(app):
        pass


async def test_logs_of_a_whole_request_have_no_content(client, model, caplog) -> None:  # noqa: F811
    caplog.set_level("DEBUG", logger="app")
    marker = f"{uuid.uuid4().hex} students pay"
    simulation_id = await _new(client)
    await _post(client, simulation_id, "answer", answer=marker)
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app"))
    assert "AI call task=" in text and "http_request" in text
    token = client.headers["Authorization"].split()[1]
    for private in (marker, token, "@example.com", "You are"):
        assert private not in text
