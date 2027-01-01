"""Which HTTP status each error becomes, in one place.

register_error_handlers() installs this on the app, so routes only contain
the successful path. An error that isn't listed is our own bug: it stays a
plain 500, and its text is never sent.
"""

import logging
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.ai.model_errors import (
    ModelConfigurationError,
    ModelRequestError,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.orchestrator import AIOutputParseError
from app.ai.prompt_builder import PromptVersionNotFoundError
from app.scoring.engine import ScoringValidationError
from app.scoring.service import (
    DealScorecardRequiredError,
    DuplicateScorecardError,
    PitchScorecardRequiredError,
    ScorecardPersistenceError,
)
from app.services.simulation_service import (
    InvalidSimulationTransitionError,
    JudgePersonaNotFoundError,
    PitchNotFoundError,
    SimulationNotFoundError,
    SimulationPersistenceError,
    SimulationTerminalError,
)
from app.services.simulation_workflow_service import InvalidWorkflowActionError

logger = logging.getLogger(__name__)

# "Not yours" and "doesn't exist" are the same 404 on purpose, so an answer
# never reveals that someone else's simulation or pitch exists.
# A message of None means the exception's own, which is written for users.
_ERRORS: dict[type[Exception], tuple[int, str | None]] = {
    SimulationNotFoundError: (status.HTTP_404_NOT_FOUND, "Simulation not found"),
    PitchNotFoundError: (status.HTTP_404_NOT_FOUND, "Pitch not found"),
    JudgePersonaNotFoundError: (status.HTTP_404_NOT_FOUND, "Judge not found"),
    InvalidSimulationTransitionError: (status.HTTP_409_CONFLICT, None),
    SimulationTerminalError: (status.HTTP_409_CONFLICT, None),
    InvalidWorkflowActionError: (status.HTTP_409_CONFLICT, None),
    DuplicateScorecardError: (status.HTTP_409_CONFLICT, None),
    PitchScorecardRequiredError: (status.HTTP_409_CONFLICT, None),
    DealScorecardRequiredError: (status.HTTP_409_CONFLICT, None),
    # Trying again can't help, so not a 503.
    PromptVersionNotFoundError: (
        status.HTTP_409_CONFLICT,
        "This judge version is no longer supported. Start a new simulation.",
    ),
    AIOutputParseError: (status.HTTP_502_BAD_GATEWAY, None),
    # The AI's evaluation doesn't fit the rubric. InvalidRubricError is our own
    # bug, so it stays a 500.
    ScoringValidationError: (status.HTTP_502_BAD_GATEWAY, None),
    ModelRequestError: (status.HTTP_502_BAD_GATEWAY, None),
    ModelResponseError: (status.HTTP_502_BAD_GATEWAY, None),
    ModelTimeoutError: (status.HTTP_504_GATEWAY_TIMEOUT, None),
    ModelUnavailableError: (status.HTTP_503_SERVICE_UNAVAILABLE, None),
    ModelConfigurationError: (status.HTTP_503_SERVICE_UNAVAILABLE, None),
    ScorecardPersistenceError: (status.HTTP_503_SERVICE_UNAVAILABLE, None),
    SimulationPersistenceError: (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "The simulation could not be saved. Try again.",
    ),
}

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


def _handler(
    status_code: int, message: str | None
) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
    async def handle(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": message or str(exc)}, status_code)

    return handle


async def _storage_unavailable(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Storage error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        {"detail": "A required service is temporarily unavailable. Try again."},
        status.HTTP_503_SERVICE_UNAVAILABLE,
    )


async def _invalid_request(_request: Request, exc: Exception) -> JSONResponse:
    """FastAPI's own format without the submitted values, which can be a
    password or text that isn't valid JSON output."""
    assert isinstance(exc, RequestValidationError)
    problems = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse({"detail": problems}, status.HTTP_422_UNPROCESSABLE_CONTENT)


def register_error_handlers(app: FastAPI) -> None:
    for exc_type, (status_code, message) in _ERRORS.items():
        app.add_exception_handler(exc_type, _handler(status_code, message))
    for exc_type in _STORAGE_ERRORS:
        app.add_exception_handler(exc_type, _storage_unavailable)
    app.add_exception_handler(RequestValidationError, _invalid_request)
