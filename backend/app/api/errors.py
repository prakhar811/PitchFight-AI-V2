"""Domain-exception -> HTTP status mapping for simulation routes.

Centralizes the mapping table so every route follows the same explicit
try/except -> HTTPException style already used in app/api/v1/routes/auth.py,
without repeating a dozen isinstance checks in each route function. Never
maps an unrecognized exception — those propagate and surface as a plain
500, rather than silently returning a misleading status code.
"""

from fastapi import HTTPException, status

from app.ai.model_errors import (
    ModelConfigurationError,
    ModelRequestError,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.orchestrator import AIOutputParseError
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

# Ownership is deliberately never distinguished from "doesn't exist" here —
# SimulationNotFoundError/PitchNotFoundError already conflate the two by
# design (see simulation_service.py's docstrings) so a 403-vs-404 response
# can never leak whether a resource exists but belongs to someone else.
# Order matters: checked top to bottom, first isinstance match wins.
_ERROR_STATUS: tuple[tuple[type[Exception], int], ...] = (
    (SimulationNotFoundError, status.HTTP_404_NOT_FOUND),
    (PitchNotFoundError, status.HTTP_404_NOT_FOUND),
    (JudgePersonaNotFoundError, status.HTTP_404_NOT_FOUND),
    (InvalidSimulationTransitionError, status.HTTP_409_CONFLICT),
    (SimulationTerminalError, status.HTTP_409_CONFLICT),
    (InvalidWorkflowActionError, status.HTTP_409_CONFLICT),
    (DuplicateScorecardError, status.HTTP_409_CONFLICT),
    (PitchScorecardRequiredError, status.HTTP_409_CONFLICT),
    (DealScorecardRequiredError, status.HTTP_409_CONFLICT),
    (AIOutputParseError, status.HTTP_502_BAD_GATEWAY),
    # The AI's evaluation doesn't fit the rubric. InvalidRubricError is our own
    # bug, so it stays a 500.
    (ScoringValidationError, status.HTTP_502_BAD_GATEWAY),
    (ModelRequestError, status.HTTP_502_BAD_GATEWAY),
    (ModelResponseError, status.HTTP_502_BAD_GATEWAY),
    (ModelTimeoutError, status.HTTP_504_GATEWAY_TIMEOUT),
    (ModelUnavailableError, status.HTTP_503_SERVICE_UNAVAILABLE),
    (ModelConfigurationError, status.HTTP_503_SERVICE_UNAVAILABLE),
    (ScorecardPersistenceError, status.HTTP_503_SERVICE_UNAVAILABLE),
    (SimulationPersistenceError, status.HTTP_503_SERVICE_UNAVAILABLE),
    (ValueError, status.HTTP_422_UNPROCESSABLE_CONTENT),
)

# The tuple form isinstance()/except accept — kept in sync with _ERROR_STATUS.
DOMAIN_ERRORS: tuple[type[Exception], ...] = tuple(exc_type for exc_type, _ in _ERROR_STATUS)


def http_exception_for(exc: Exception) -> HTTPException:
    """Map a caught domain exception to the right HTTPException. Never
    exposes internals — `detail` is the exception's own message, which
    every domain exception in this codebase already writes as a safe,
    user-facing string (no stack traces, no secrets)."""
    for exc_type, status_code in _ERROR_STATUS:
        if isinstance(exc, exc_type):
            return HTTPException(status_code=status_code, detail=str(exc) or exc_type.__name__)
    raise exc
