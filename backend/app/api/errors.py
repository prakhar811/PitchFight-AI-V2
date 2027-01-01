"""Which HTTP status each error becomes, in one place.

register_error_handlers() installs this on the app, so routes only contain
the successful path. An error that isn't listed is our own bug: it stays a
plain 500, and its text is never sent.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import NamedTuple

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.ai.model_errors import (
    ModelBusyError,
    ModelConfigurationError,
    ModelRateLimitedError,
    ModelRequestError,
    ModelResponseError,
    ModelStartingError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.orchestrator import AIOutputParseError
from app.ai.prompt_builder import PromptVersionNotFoundError
from app.core.logging import log_event
from app.core.metrics import metrics
from app.core.rate_limit import RateLimitedError
from app.scoring.engine import ScoringValidationError
from app.scoring.service import (
    DealScorecardRequiredError,
    DuplicateScorecardError,
    PitchScorecardRequiredError,
    ScorecardPersistenceError,
)
from app.services.operation_claims import ClaimLostError, OperationInProgressError
from app.services.simulation_service import (
    InvalidSimulationTransitionError,
    JudgePersonaNotFoundError,
    PitchNotFoundError,
    SimulationNotFoundError,
    SimulationPersistenceError,
    SimulationTerminalError,
)
from app.services.simulation_workflow_service import (
    IdempotencyKeyReusedError,
    InvalidWorkflowActionError,
)

logger = logging.getLogger(__name__)


class Reply(NamedTuple):
    status: int
    # None means the exception's own text, which is written for users.
    message: str | None = None
    # For programs: why it failed, when the status alone doesn't say.
    code: str | None = None
    # Seconds after which trying again makes sense.
    retry_after: int | None = None


_404, _409 = status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
_502, _503 = status.HTTP_502_BAD_GATEWAY, status.HTTP_503_SERVICE_UNAVAILABLE

# "Not yours" and "doesn't exist" are the same 404 on purpose, so an answer
# never reveals that someone else's simulation or pitch exists.
_ERRORS: dict[type[Exception], Reply] = {
    SimulationNotFoundError: Reply(_404, "Simulation not found"),
    PitchNotFoundError: Reply(_404, "Pitch not found"),
    JudgePersonaNotFoundError: Reply(_404, "Judge not found"),
    InvalidSimulationTransitionError: Reply(_409),
    SimulationTerminalError: Reply(_409),
    InvalidWorkflowActionError: Reply(_409),
    OperationInProgressError: Reply(_409, None, "operation_in_progress", 3),
    ClaimLostError: Reply(_409, None, "operation_in_progress", 3),
    IdempotencyKeyReusedError: Reply(_409, None, "idempotency_key_reused"),
    DuplicateScorecardError: Reply(_409),
    PitchScorecardRequiredError: Reply(_409),
    DealScorecardRequiredError: Reply(_409),
    # Trying again can't help, so not a 503.
    PromptVersionNotFoundError: Reply(
        _409, "This judge version is no longer supported. Start a new simulation."
    ),
    AIOutputParseError: Reply(_502, None, "judge_invalid_reply"),
    # The AI's evaluation doesn't fit the rubric. InvalidRubricError is our own
    # bug, so it stays a 500.
    ScoringValidationError: Reply(_502, None, "judge_invalid_reply"),
    ModelRequestError: Reply(_502, None, "judge_invalid_reply"),
    ModelResponseError: Reply(_502, None, "judge_invalid_reply"),
    ModelTimeoutError: Reply(status.HTTP_504_GATEWAY_TIMEOUT, None, "judge_timeout"),
    ModelUnavailableError: Reply(_503, None, "judge_unavailable", 15),
    ModelStartingError: Reply(_503, None, "judge_starting", 60),
    ModelRateLimitedError: Reply(_503, None, "judge_rate_limited", 30),
    ModelBusyError: Reply(_503, None, "judge_busy", 5),
    # Waiting doesn't help, and the reason is for the logs, not for users.
    ModelConfigurationError: Reply(
        _503, "The AI judge is not available. This needs the operator's attention.",
        "judge_misconfigured",
    ),
    ScorecardPersistenceError: Reply(_503, None, "storage_unavailable", 5),
    SimulationPersistenceError: Reply(
        _503, "The simulation could not be saved. Try again.", "storage_unavailable", 5
    ),
}  # fmt: skip

# A database that can't be reached. Their messages contain SQL and hosts.
# asyncpg reports a refused connection as a plain OSError.
_STORAGE_ERRORS: tuple[type[Exception], ...] = (
    OperationalError,
    InterfaceError,
    PoolTimeoutError,
    PyMongoError,
    RedisError,
    OSError,
)


def _response(reply: Reply, exc: Exception) -> JSONResponse:
    body = {"detail": reply.message or str(exc)} | ({"code": reply.code} if reply.code else {})
    headers = {"Retry-After": str(reply.retry_after)} if reply.retry_after else None
    return JSONResponse(body, reply.status, headers)


def _handler(reply: Reply) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
    async def handle(_request: Request, exc: Exception) -> JSONResponse:
        if reply.code:
            metrics.count("request_failures_total", code=reply.code)
            level = logging.ERROR if reply.code == "judge_misconfigured" else logging.WARNING
            log_event(
                logger, level, "request_failed", code=reply.code, error=type(exc).__name__
            )
        return _response(reply, exc)

    return handle


async def _storage_unavailable(_request: Request, exc: Exception) -> JSONResponse:
    """The formatter in app/core/logging.py leaves out the exception's text."""
    metrics.count("request_failures_total", code="storage_unavailable")
    log_event(logger, logging.ERROR, "storage_unavailable", error=type(exc).__name__)
    reply = Reply(
        _503, "A required service is temporarily unavailable. Try again.", "storage_unavailable", 5
    )
    return _response(reply, exc)


async def _rate_limited(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RateLimitedError)
    return _response(
        Reply(status.HTTP_429_TOO_MANY_REQUESTS, None, "rate_limited", exc.retry_after), exc
    )


async def _invalid_request(_request: Request, exc: Exception) -> JSONResponse:
    """FastAPI's own format without the submitted values, which can be a
    password or text that isn't valid JSON output."""
    assert isinstance(exc, RequestValidationError)
    problems = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse({"detail": problems}, status.HTTP_422_UNPROCESSABLE_CONTENT)


def register_error_handlers(app: FastAPI) -> None:
    for exc_type, reply in _ERRORS.items():
        app.add_exception_handler(exc_type, _handler(reply))
    app.add_exception_handler(RateLimitedError, _rate_limited)
    for exc_type in _STORAGE_ERRORS:
        app.add_exception_handler(exc_type, _storage_unavailable)
    app.add_exception_handler(RequestValidationError, _invalid_request)
