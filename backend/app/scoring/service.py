"""ScoringService — coordinates AI dimension evaluation, deterministic
ScoringEngine computation, and persistence into the existing scorecards
table.

    typed *ScoringRequest (built by the caller — same convention as
    AIOrchestrator's other four tasks; this service does not query
    MongoDB/PostgreSQL for conversation/pitch context itself)
        v
    AIOrchestrator.generate_pitch_scoring / generate_deal_scoring
        v
    PitchScoringOutput / DealScoringOutput   (validated per-dimension AI output)
        v
    ScoringEngine.score_pitch / score_deal / score_final_*   (deterministic math)
        v
    ScoreRepository.create   (SQL commit owned here, not by the repository)

One official scorecard of each type (PITCH, DEAL, FINAL) per simulation:
enforced first by an application-level pre-check in this module, and
backstopped by the DB's own unique(simulation_session_id, scorecard_type)
constraint, which this module does not attempt to catch or hide.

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

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.orchestrator import AIOrchestrator
from app.ai.schemas import DealScoringRequest, PitchScoringRequest
from app.models import Scorecard, ScorecardType
from app.models.enums import DealStatus
from app.repositories.score_repository import ScoreRepository
from app.scoring.engine import FINAL_RUBRIC_VERSION, ScoringEngine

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

        ai_output = await self.orchestrator.generate_pitch_scoring(request, model_alias=model_alias)
        result = ScoringEngine.score_pitch(ai_output)

        scorecard = await self.scores.create(
            simulation_session_id=simulation_session_id,
            scorecard_type=ScorecardType.PITCH,
            overall_score=result.overall_score,
            overall_label=result.overall_label,
            rubric_version=result.rubric_version,
            dimensions=result.dimensions,
            strengths=result.strengths,
            weaknesses=result.weaknesses,
            feedback=result.feedback,
        )
        await self.session.commit()
        return scorecard

    # -- DEAL ----------------------------------------------------------------

    async def score_deal(
        self,
        simulation_session_id: uuid.UUID,
        request: DealScoringRequest,
        *,
        model_alias: str | None = None,
    ) -> Scorecard:
        await self._ensure_no_existing(simulation_session_id, ScorecardType.DEAL)

        ai_output = await self.orchestrator.generate_deal_scoring(request, model_alias=model_alias)
        result = ScoringEngine.score_deal(ai_output)

        scorecard = await self.scores.create(
            simulation_session_id=simulation_session_id,
            scorecard_type=ScorecardType.DEAL,
            overall_score=result.overall_score,
            overall_label=result.overall_label,
            rubric_version=result.rubric_version,
            dimensions=result.dimensions,
            strengths=result.strengths,
            weaknesses=result.weaknesses,
            feedback=result.feedback,
        )
        await self.session.commit()
        return scorecard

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

        scorecard = await self.scores.create(
            simulation_session_id=simulation_session_id,
            scorecard_type=ScorecardType.FINAL,
            overall_score=result.overall_score,
            overall_label=result.overall_label,
            rubric_version=FINAL_RUBRIC_VERSION,
            basis=result.basis,
            dimensions=result.dimensions,
        )
        await self.session.commit()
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
