"""ScoringService — coordinates AI dimension evaluation, deterministic
ScoringEngine computation, and persistence into the existing scorecards
table.

    typed *ScoringRequest (built by the caller — same convention as
    AIOrchestrator's other four tasks; this service does not query
    MongoDB/PostgreSQL for conversation/pitch context itself)
        v
    AIOrchestrator.generate_pitch_scoring / generate_deal_scoring
        v
    PitchScoringOutput / DealScoringOutput   (validated per-dimension AI output;
        v                                     unproven quotes dropped)
    ScoringEngine.score_pitch / score_deal / score_final_*   (deterministic math)
        v
    ScoreRepository.create   (SQL commit owned here, not by the repository)

One official scorecard of each type (PITCH, DEAL, FINAL) per simulation:
enforced first by an application-level pre-check in this module, and
backstopped by the DB's own unique(simulation_session_id, scorecard_type)
constraint. Losing that race raises DuplicateScorecardError, like the pre-check.

What the application itself established (checked calculations, scores without a
verified quote, the deal record) is saved in the scorecard's `coaching` field.

FINAL never calls the AI — it is a pure recombination of the already-
persisted PITCH and (if applicable) DEAL rows via ScoringEngine, so "no
AI-generated final total is ever authoritative" holds trivially: no AI
runs during finalize_score at all.

Whether FINAL is PITCH_ONLY or PITCH_AND_DEAL is decided by the caller's
`deal_status` argument (the existing DealStatus enum already on
SimulationSession), not by this service reading PostgreSQL itself —
whichever workflow calls finalize_score already has that SimulationSession
row in hand from its own SimulationService.get_simulation() call.
"""

import uuid
from collections.abc import Callable
from typing import Any, TypeVar

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.orchestrator import AIOrchestrator
from app.ai.schemas import (
    DealScoringOutput,
    DealScoringRequest,
    PitchScoringOutput,
    PitchScoringRequest,
)
from app.models import Scorecard, ScorecardType
from app.models.enums import DealStatus
from app.repositories.score_repository import ScoreRepository
from app.scoring.engine import (
    FINAL_RUBRIC_VERSION,
    DealScoreResult,
    PitchScoreResult,
    ScoringEngine,
    ScoringValidationError,
)
from app.scoring.evidence import (
    dimensions_without_evidence,
    evidence_sources,
    founder_texts,
    keep_verified_evidence,
)
from app.scoring.numbers import CheckStatus, NumberCheck, check_numbers

ScoringOutput = TypeVar("ScoringOutput", PitchScoringOutput, DealScoringOutput)

# ---------------------------------------------------------------------------
# Domain exceptions — no FastAPI/HTTP dependency, matching
# app/services/simulation_service.py's convention.
# ---------------------------------------------------------------------------


class DuplicateScorecardError(Exception):
    """A scorecard of this type already exists for this simulation.
    Official scorecards are immutable at the application level and are
    never silently recalculated or overwritten."""


class PitchScorecardRequiredError(Exception):
    """A FINAL scorecard requires an existing PITCH scorecard first."""


class DealScorecardRequiredError(Exception):
    """FINAL was requested for a completed deal (deal_status=COMPLETED),
    but no DEAL scorecard exists yet."""


class ScorecardPersistenceError(Exception):
    """The evaluation worked, but the scorecard could not be saved."""


def _output_check(
    score: Callable[[ScoringOutput], Any], sources: list[str]
) -> Callable[[ScoringOutput, bool], str | None]:
    """What the orchestrator asks before accepting a scorecard.

    An incomplete one is never accepted. A good score without a real quote is
    worth a second attempt, but not worth blocking the player: if it happens
    again, the scorecard says so (see _coaching)."""

    def check(output: ScoringOutput, last_attempt: bool) -> str | None:
        try:
            score(output)
        except ScoringValidationError as exc:
            return str(exc)
        unproven = dimensions_without_evidence(keep_verified_evidence(output.dimensions, sources))
        if unproven and not last_attempt:
            return (
                "these dimensions score above 50 without an exact quote from the founder: "
                + ", ".join(unproven)
            )
        return None

    return check


def _prompt_lines(checks: list[NumberCheck]) -> list[str]:
    return [f'{c.status.value}: "{c.quote}". {c.explanation}' for c in checks]


def _coaching(output: PitchScoringOutput | DealScoringOutput, checks: list[NumberCheck]) -> dict:
    return {
        "number_checks": [c.as_dict() for c in checks if c.status is not CheckStatus.CORRECT],
        "scored_without_evidence": dimensions_without_evidence(output.dimensions),
    }


class ScoringService:
    def __init__(self, session: AsyncSession, orchestrator: AIOrchestrator) -> None:
        self.session = session
        self.orchestrator = orchestrator
        self.scores = ScoreRepository(session)

    # -- PITCH -------------------------------------------------------------

    async def score_pitch(
        self,
        simulation_session_id: uuid.UUID,
        request: PitchScoringRequest,
        *,
        model_alias: str | None = None,
    ) -> Scorecard:
        await self._ensure_no_existing(simulation_session_id, ScorecardType.PITCH)

        result, coaching = await self.evaluate_pitch(request, model_alias=model_alias)
        return await self._save_evaluation(
            simulation_session_id, ScorecardType.PITCH, result, coaching=coaching
        )

    async def evaluate_pitch(
        self, request: PitchScoringRequest, *, model_alias: str | None = None
    ) -> tuple[PitchScoreResult, dict[str, Any]]:
        """The score and the coaching facts, without saving anything."""
        checks = check_numbers(founder_texts(request))
        sources = evidence_sources(request)
        output = await self.orchestrator.generate_pitch_scoring(
            request.model_copy(update={"number_checks": _prompt_lines(checks)}),
            model_alias=model_alias,
            check=_output_check(ScoringEngine.score_pitch, sources),
        )
        output = output.model_copy(
            update={"dimensions": keep_verified_evidence(output.dimensions, sources)}
        )
        return ScoringEngine.score_pitch(output), _coaching(output, checks)

    # -- DEAL ----------------------------------------------------------------

    async def score_deal(
        self,
        simulation_session_id: uuid.UUID,
        request: DealScoringRequest,
        *,
        deal_record: dict[str, Any] | None = None,
        model_alias: str | None = None,
    ) -> Scorecard:
        """`deal_record` is the application's own account of the negotiation
        (DealRecord.as_dict), saved with the scorecard."""
        await self._ensure_no_existing(simulation_session_id, ScorecardType.DEAL)

        result, coaching = await self.evaluate_deal(request, model_alias=model_alias)
        if deal_record is not None:
            coaching["deal"] = deal_record
        return await self._save_evaluation(
            simulation_session_id, ScorecardType.DEAL, result, coaching=coaching
        )

    async def evaluate_deal(
        self, request: DealScoringRequest, *, model_alias: str | None = None
    ) -> tuple[DealScoreResult, dict[str, Any]]:
        """The score and the coaching facts, without saving anything."""
        checks = check_numbers(founder_texts(request))
        sources = evidence_sources(request)
        output = await self.orchestrator.generate_deal_scoring(
            request.model_copy(update={"number_checks": _prompt_lines(checks)}),
            model_alias=model_alias,
            check=_output_check(ScoringEngine.score_deal, sources),
        )
        output = output.model_copy(
            update={"dimensions": keep_verified_evidence(output.dimensions, sources)}
        )
        return ScoringEngine.score_deal(output), _coaching(output, checks)

    # -- FINAL -----------------------------------------------------------

    async def finalize_score(
        self, simulation_session_id: uuid.UUID, *, deal_status: DealStatus
    ) -> Scorecard:
        await self._ensure_no_existing(simulation_session_id, ScorecardType.FINAL)

        pitch_scorecard = await self.scores.get_by_session_and_type(
            simulation_session_id, ScorecardType.PITCH
        )
        if pitch_scorecard is None:
            raise PitchScorecardRequiredError(
                f"Cannot create a FINAL scorecard for simulation {simulation_session_id}: "
                "no PITCH scorecard exists yet"
            )

        if deal_status == DealStatus.COMPLETED:
            deal_scorecard = await self.scores.get_by_session_and_type(
                simulation_session_id, ScorecardType.DEAL
            )
            if deal_scorecard is None:
                raise DealScorecardRequiredError(
                    f"Cannot create a FINAL scorecard for simulation {simulation_session_id}: "
                    "deal_status is COMPLETED but no DEAL scorecard exists yet"
                )
            result = ScoringEngine.score_final_pitch_and_deal(
                pitch_scorecard.overall_score, deal_scorecard.overall_score
            )
        else:
            result = ScoringEngine.score_final_pitch_only(pitch_scorecard.overall_score)

        return await self._save(
            simulation_session_id=simulation_session_id,
            scorecard_type=ScorecardType.FINAL,
            overall_score=result.overall_score,
            overall_label=result.overall_label,
            rubric_version=FINAL_RUBRIC_VERSION,
            basis=result.basis,
            dimensions=result.dimensions,
        )

    # -- saving ----------------------------------------------------------

    async def _save_evaluation(
        self,
        simulation_session_id: uuid.UUID,
        scorecard_type: ScorecardType,
        result: PitchScoreResult | DealScoreResult,
        *,
        coaching: dict[str, Any],
    ) -> Scorecard:
        return await self._save(
            simulation_session_id=simulation_session_id,
            scorecard_type=scorecard_type,
            overall_score=result.overall_score,
            overall_label=result.overall_label,
            rubric_version=result.rubric_version,
            dimensions=result.dimensions,
            strengths=result.strengths,
            weaknesses=result.weaknesses,
            feedback=result.feedback,
            coaching=coaching,
        )

    async def _save(self, **fields: Any) -> Scorecard:
        try:
            # A savepoint, so losing the race leaves the session usable.
            async with self.session.begin_nested():
                scorecard = await self.scores.create(**fields)
            await self.session.commit()
        except IntegrityError as exc:
            if "uq_scorecards_session_type" not in str(exc.orig):
                await self.session.rollback()
                raise ScorecardPersistenceError("The scorecard could not be saved") from exc
            raise DuplicateScorecardError(
                f"A {fields['scorecard_type'].value} scorecard already exists for simulation "
                f"{fields['simulation_session_id']}"
            ) from exc
        except SQLAlchemyError as exc:
            await self.session.rollback()
            raise ScorecardPersistenceError("The scorecard could not be saved") from exc
        return scorecard

    # -- shared idempotency guard -------------------------------------------

    async def _ensure_no_existing(
        self, simulation_session_id: uuid.UUID, scorecard_type: ScorecardType
    ) -> None:
        existing = await self.scores.get_by_session_and_type(simulation_session_id, scorecard_type)
        if existing is not None:
            raise DuplicateScorecardError(
                f"A {scorecard_type.value} scorecard already exists for simulation "
                f"{simulation_session_id}"
            )
