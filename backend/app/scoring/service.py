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
from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import replace
from typing import Any, TypeVar

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.checklists import CHECKLIST_PROMPT_VERSION, CHECKLISTS
from app.ai.orchestrator import AIOrchestrator
from app.ai.prompt_builder import SCORING_PROMPT_VERSION
from app.ai.schemas import (
    ChecklistOutput,
    DealScoringOutput,
    DealScoringRequest,
    DimensionEvaluation,
    PitchScoringOutput,
    PitchScoringRequest,
    PromptTask,
)
from app.core.config import settings
from app.models import Scorecard, ScorecardType
from app.models.enums import DealStatus
from app.repositories.score_repository import ScoreRepository
from app.scoring.checklist import Graded, grade
from app.scoring.eligibility import deal_eligibility
from app.scoring.engine import (
    DEAL_CHECKLIST_VERSION,
    FINAL_RUBRIC_VERSION,
    PITCH_CHECKLIST_VERSION,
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
    shown_texts,
    unsupported_claims,
)
from app.scoring.ledger import EvidenceLedger, build_ledger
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


# Compares a scorecard with what the application knows happened.
RecordCheck = Callable[[Mapping[str, DimensionEvaluation]], list[str]]

# The same for a checklist. Gets the checks that were met.
CueCheck = Callable[[Collection[str]], list[str]]

# Called after the model has answered and before the scorecard is saved, in the
# same transaction. Raises if this request may no longer save it.
Confirm = Callable[[], Awaitable[None]]


def _output_check(
    score: Callable[[ScoringOutput], Any],
    sources: list[str],
    shown: list[str],
    record_check: RecordCheck | None = None,
) -> Callable[[ScoringOutput, bool], str | None]:
    """What the orchestrator asks before accepting a scorecard.

    An incomplete one is never accepted. A good score without a real quote, or
    a reason that contradicts the facts, is worth a second attempt but not worth
    blocking the player: if it happens again, the scorecard says so (see
    _coaching)."""

    def check(output: ScoringOutput, last_attempt: bool) -> str | None:
        try:
            score(output)
        except ScoringValidationError as exc:
            return str(exc)
        if last_attempt:
            return None
        problems = record_check(output.dimensions) if record_check else []
        unproven = dimensions_without_evidence(keep_verified_evidence(output.dimensions, sources))
        if unproven:
            problems.append(
                "these dimensions score above 50 without an exact quote from the founder: "
                + ", ".join(unproven)
            )
        if unsupported_claims(output, shown):
            # Not repeated: the invented text is the model's.
            problems.append(
                "a reason, strength or weakness states a number or quote that is not in "
                "the material"
            )
        return "; ".join(problems) or None

    return check


def _graded_fields(graded: Graded) -> dict[str, Any]:
    return {
        "dimensions": graded.dimensions,
        "strengths": graded.strengths,
        "weaknesses": graded.weaknesses,
        "feedback": graded.feedback,
    }


def _prompt_lines(checks: list[NumberCheck]) -> list[str]:
    return [f'{c.status.value}: "{c.quote}". {c.explanation}' for c in checks]


def _coaching(
    output: PitchScoringOutput | DealScoringOutput,
    checks: list[NumberCheck],
    shown: list[str],
    record_check: RecordCheck | None = None,
) -> dict[str, Any]:
    return {
        "scoring_prompt_version": SCORING_PROMPT_VERSION,
        "unsupported_claims": unsupported_claims(output, shown),
        "contradicts_record": record_check(output.dimensions) if record_check else [],
        "number_checks": [c.as_dict() for c in checks if c.status is not CheckStatus.CORRECT],
        "scored_without_evidence": dimensions_without_evidence(output.dimensions),
    }


def _missing_parts(task: PromptTask, output: ChecklistOutput) -> str | None:
    missing = [
        name if name not in output.dimensions else f"{name}.{check.key}"
        for name, checks in CHECKLISTS[task].items()
        for check in checks
        if not check.decided
        and (name not in output.dimensions or check.key not in output.dimensions[name].checks)
    ]
    return f"missing: {', '.join(dict.fromkeys(missing))}" if missing else None


def _checklist_coaching(
    graded: Graded, ledger: EvidenceLedger, missed: list[str]
) -> dict[str, Any]:
    refs = {r for d in graded.dimensions.values() for cited in d.refs.values() for r in cited}
    return {
        "scoring_prompt_version": CHECKLIST_PROMPT_VERSION,
        # Each cited sentence, and the saved event it comes from.
        "sources": {
            r: {"text": s.text} | s.source() for r, s in ledger.statements.items() if r in refs
        },
        "claims": ledger.claims(),
        "dropped_texts": graded.dropped_texts,
        "citations_refused": graded.lost,
        "missed_cues": missed,
    }


class ScoringService:
    def __init__(
        self, session: AsyncSession, orchestrator: AIOrchestrator, *, grounded: bool | None = None
    ) -> None:
        self.grounded = settings.GROUNDED_AI if grounded is None else grounded
        self.session = session
        self.orchestrator = orchestrator
        self.scores = ScoreRepository(session)

    # -- PITCH -------------------------------------------------------------

    async def score_pitch(
        self,
        simulation_session_id: uuid.UUID,
        request: PitchScoringRequest,
        *,
        confirm: Confirm | None = None,
        model_alias: str | None = None,
    ) -> Scorecard:
        await self._ensure_no_existing(simulation_session_id, ScorecardType.PITCH)
        await self.session.commit()  # no transaction stays open during the model call

        result, coaching = await self.evaluate_pitch(request, model_alias=model_alias)
        if confirm:
            await confirm()
        return await self._save_evaluation(
            simulation_session_id, ScorecardType.PITCH, result, coaching=coaching
        )

    async def evaluate_pitch(
        self, request: PitchScoringRequest, *, model_alias: str | None = None
    ) -> tuple[PitchScoreResult, dict[str, Any]]:
        """The score and the coaching facts, without saving anything."""
        if self.grounded:
            graded, coaching = await self._grade_checklist(
                PromptTask.PITCH_CHECKLIST, request, model_alias
            )
            pitch = ScoringEngine.score_pitch(PitchScoringOutput(**_graded_fields(graded)))
            coaching["deal_eligibility"] = deal_eligibility(
                pitch.overall_score, graded.answered, graded.questions, graded.live_facts
            ).as_dict()
            return replace(pitch, rubric_version=PITCH_CHECKLIST_VERSION), coaching
        checks = check_numbers(founder_texts(request))
        sources = evidence_sources(request)
        request = request.model_copy(update={"number_checks": _prompt_lines(checks)})
        shown = shown_texts(request)
        output = await self.orchestrator.generate_pitch_scoring(
            request,
            model_alias=model_alias,
            check=_output_check(ScoringEngine.score_pitch, sources, shown),
        )
        output = output.model_copy(
            update={"dimensions": keep_verified_evidence(output.dimensions, sources)}
        )
        return ScoringEngine.score_pitch(output), _coaching(output, checks, shown)

    # -- DEAL ----------------------------------------------------------------

    async def score_deal(
        self,
        simulation_session_id: uuid.UUID,
        request: DealScoringRequest,
        *,
        deal_record: dict[str, Any] | None = None,
        record_check: RecordCheck | None = None,
        cue_check: CueCheck | None = None,
        confirm: Confirm | None = None,
        model_alias: str | None = None,
    ) -> Scorecard:
        """`deal_record` is the application's own account of the negotiation
        (DealRecord.as_dict), saved with the scorecard. `record_check` holds the
        scorecard against it (DealRecord.score_problems)."""
        await self._ensure_no_existing(simulation_session_id, ScorecardType.DEAL)
        await self.session.commit()  # no transaction stays open during the model call

        result, coaching = await self.evaluate_deal(
            request, record_check=record_check, cue_check=cue_check, model_alias=model_alias
        )
        if confirm:
            await confirm()
        if deal_record is not None:
            coaching["deal"] = deal_record
        return await self._save_evaluation(
            simulation_session_id, ScorecardType.DEAL, result, coaching=coaching
        )

    async def evaluate_deal(
        self,
        request: DealScoringRequest,
        *,
        record_check: RecordCheck | None = None,
        cue_check: CueCheck | None = None,
        model_alias: str | None = None,
    ) -> tuple[DealScoreResult, dict[str, Any]]:
        """The score and the coaching facts, without saving anything.
        `cue_check` is DealRecord.missed_cues and used for checklists only."""
        if self.grounded:
            graded, coaching = await self._grade_checklist(
                PromptTask.DEAL_CHECKLIST, request, model_alias, cue_check
            )
            deal = ScoringEngine.score_deal(DealScoringOutput(**_graded_fields(graded)))
            return replace(deal, rubric_version=DEAL_CHECKLIST_VERSION), coaching
        checks = check_numbers(founder_texts(request))
        sources = evidence_sources(request)
        request = request.model_copy(update={"number_checks": _prompt_lines(checks)})
        shown = shown_texts(request)
        output = await self.orchestrator.generate_deal_scoring(
            request,
            model_alias=model_alias,
            check=_output_check(ScoringEngine.score_deal, sources, shown, record_check),
        )
        output = output.model_copy(
            update={"dimensions": keep_verified_evidence(output.dimensions, sources)}
        )
        return ScoringEngine.score_deal(output), _coaching(output, checks, shown, record_check)

    # -- checklists (GROUNDED_AI) ----------------------------------------

    async def _grade_checklist(
        self,
        task: PromptTask,
        request: PitchScoringRequest | DealScoringRequest,
        model_alias: str | None,
        cue_check: CueCheck | None = None,
    ) -> tuple[Graded, dict[str, Any]]:
        ledger = build_ledger(request)
        shown = shown_texts(request) + ledger.render_notes()
        decided = request.decided_checks if isinstance(request, DealScoringRequest) else {}
        request = request.model_copy(
            update={"ledger": ledger.render(), "claim_checks": ledger.render_notes()}
        )

        def check(output: ChecklistOutput, last_attempt: bool) -> str | None:
            """Incomplete answers are never accepted. Impossible citations and
            overlooked cues get one second look. A citation that merely doesn't
            fit is refused without one: that is already the right result."""
            if problem := _missing_parts(task, output):
                return problem
            if last_attempt:
                return None
            graded = grade(task, output, ledger, shown, decided)
            problems = cue_check(graded.met) if cue_check else []
            if graded.impossible:
                problems.append(
                    "these checks cite only numbers that are no founder sentence (cite others, or "
                    "use []): " + ", ".join(graded.impossible)
                )
            return "; ".join(problems) or None

        output = await self.orchestrator.generate_checklist(
            request, model_alias=model_alias, check=check
        )
        graded = grade(task, output, ledger, shown, decided)
        missed = cue_check(graded.met) if cue_check else []
        coaching = _checklist_coaching(graded, ledger, missed)
        return graded, coaching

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
