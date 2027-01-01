"""Error translation and the request size limit, without a database."""

import inspect

import httpx
import pytest
from fastapi import FastAPI, Request
from pymongo.errors import ServerSelectionTimeoutError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.ai import model_errors
from app.ai.model_errors import ModelError, ModelTimeoutError, ModelUnavailableError
from app.ai.orchestrator import AIOutputParseError
from app.ai.prompt_builder import PromptVersionNotFoundError
from app.api.body_limit import BodyLimitMiddleware
from app.api.errors import _ERRORS, register_error_handlers
from app.scoring.engine import InvalidRubricError
from app.services.simulation_service import (
    PitchNotFoundError,
    SimulationPersistenceError,
)
from app.services.simulation_workflow_service import InvalidWorkflowActionError


async def _raise(error: Exception) -> httpx.Response:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/")
    async def route() -> None:
        raise error

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/")


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (PitchNotFoundError("SECRET"), 404),
        (InvalidWorkflowActionError("Not now"), 409),
        (PromptVersionNotFoundError("SECRET"), 409),
        (AIOutputParseError("Bad output"), 502),
        (ModelTimeoutError("Slow"), 504),
        (ModelUnavailableError("Down"), 503),
        (SimulationPersistenceError("SECRET"), 503),
        (OperationalError("SECRET", {}, Exception("SECRET")), 503),
        (ServerSelectionTimeoutError("SECRET"), 503),
        (RedisConnectionError("SECRET"), 503),
        (ConnectionRefusedError("SECRET"), 503),
        # Our own bugs: a plain 500 that says nothing.
        (InvalidRubricError("SECRET"), 500),
        (ValueError("SECRET"), 500),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else str(value),
)
async def test_error_translation(error: Exception, status: int) -> None:
    response = await _raise(error)
    assert response.status_code == status
    assert "SECRET" not in response.text
    if status != 500:
        assert response.json()["detail"]


def test_every_model_error_has_a_status() -> None:
    errors = [
        cls
        for _, cls in inspect.getmembers(model_errors, inspect.isclass)
        if issubclass(cls, ModelError) and cls is not ModelError
    ]
    assert errors
    assert [cls for cls in errors if not any(base in _ERRORS for base in cls.__mro__)] == []


@pytest.mark.parametrize(("size", "status"), [(10, 200), (11, 413)])
@pytest.mark.parametrize("chunked", [False, True])
async def test_body_limit(size: int, status: int, chunked: bool) -> None:
    app = FastAPI()
    app.add_middleware(BodyLimitMiddleware, max_bytes=10)

    @app.post("/")
    async def route(request: Request) -> int:
        return len(await request.body())

    async def chunks():
        for _ in range(size):
            yield b"x"

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/", content=chunks() if chunked else b"x" * size)
    assert response.status_code == status
    if status == 200:
        assert response.json() == size
