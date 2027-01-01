"""SimulationWorkflowService — the application-workflow layer FastAPI
simulation routes sit on top of.

    FastAPI route
        v
    SimulationWorkflowService   (this module — decides *when*/*what*)
        |-- SimulationService   (Postgres+Mongo+Redis persistence/state)
        |-- AIOrchestrator      (prompt -> model -> typed AI result)
        `-- ScoringService      (deterministic scorecard computation+persistence)

This module owns the battle-progression policy that Phase 9's state
machine deliberately left unspecified: which AI task to invoke next
(BATTLE_QUESTION vs BATTLE_FOLLOWUP), when an attack tag has had enough
attempts, when the battle ends and PITCH gets scored, when Deal becomes
available, and when a simulation is eligible to finalize. It does NOT
invent a second phase-transition graph — every transition below calls
SimulationService.transition_phase, which enforces the one locked graph
from Phase 9 (app/services/simulation_service.py's _ALLOWED_TRANSITIONS).

Concepts reused (not reinvented) from V1, adapted to Phase 9's field
names instead of V1's ad hoc session dict:
    V1 (legacy/core/battle_flow.py)     ->  V2 (this module / Phase 9 state)
    tag_attempts                        ->  attack_attempts
    completed_tags                      ->  completed_attack_tags
    classify_answer_quality()           ->  last_answer_quality
    decide_next_judge_action()          ->  _decide_next_battle_action()
V1's regex-based answer-quality classifier and per-persona attack-tag
pools are reimplemented here in condensed form (not imported — V2
application code must not import from legacy/).

Deal availability has no Phase 9 rule to reuse (V1 gated it on a
"judge_verdict.can_continue_to_deal" concept this codebase never built).
This module's minimal, explicit, deterministic replacement: Deal becomes
AVAILABLE once the just-computed PITCH overall_score is >= the same
"Weak" cutoff (40) the deal/final label bands already use — see
DEAL_AVAILABILITY_MIN_PITCH_SCORE.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.ai.orchestrator import AIOrchestrator
from app.ai.schemas import (
    BattleFollowupRequest,
    BattleQuestionOutput,
    BattleQuestionRequest,
    DealNegotiationOutput,
    DealNegotiationRequest,
    DealScoringRequest,
    PitchScoringRequest,
    RecentEvent,
    RetryFeedbackOutput,
    RetryFeedbackRequest,
)
from app.models import (
    DealStatus,
    Difficulty,
    Scorecard,
    ScorecardType,
    SimulationPhase,
    SimulationSession,
)
from app.models.enums import SimulationStatus
from app.repositories.conversation_repository import ConversationEvent
from app.scoring.numbers import CheckStatus, check_numbers
from app.scoring.service import DuplicateScorecardError, ScoringService
from app.services.deal_record import (
    FOUNDER_DEAL_EVENT,
    JUDGE_DEAL_EVENT,
    build_deal_record,
    dump_terms,
)
from app.services.simulation_service import (
    JudgePersonaNotFoundError,
    SimulationPersistenceError,
    SimulationService,
    SimulationTerminalError,
)

# ---------------------------------------------------------------------------
# Workflow policy constants — centralized, not scattered across routes.
# ---------------------------------------------------------------------------

# How many total judge turns (fresh questions + follow-ups combined) make
# up one pitch battle before it's scored. V1's equivalent default was
# MAX_ROUNDS=6 (legacy/core/scoring_engine.py).
MAX_BATTLE_ROUNDS = 6

# V1's MAX_ATTEMPTS_PER_ATTACK_TAG (legacy/core/battle_flow.py) — how many
# times the judge presses the same attack tag before moving on regardless
# of answer quality.
MAX_ATTEMPTS_PER_ATTACK_TAG = 2

# See module docstring — the deterministic PITCH score (0-100) needed to
# unlock the Deal phase.
DEAL_AVAILABILITY_MIN_PITCH_SCORE = Decimal(40)

# Per-persona attack tag pools — legacy/config/attack_tags.json, ported as
# a plain constant (V2 app code doesn't read legacy/ config at runtime).
ATTACK_TAGS_BY_PERSONA: dict[str, tuple[str, ...]] = {
    "skeptical_vc": (
        "Market Size",
        "Moat",
        "Retention",
        "Revenue Logic",
        "First 100 Users",
        "Why Now",
        "Competition",
        "Defensibility",
    ),
    "technical_judge": (
        "AI Justification",
        "Architecture",
        "Scalability",
        "Latency",
        "Data Quality",
        "Failure Mode",
        "Simpler Alternative",
        "Technical Feasibility",
    ),
    "hackathon_judge": (
        "Novelty",
        "Demo Clarity",
        "MVP Strength",
        "User Pain",
        "AI Load-Bearing",
        "Backyard Fit",
        "Practical Impact",
        "Judging Memorability",
    ),
}
_DEFAULT_ATTACK_TAGS: tuple[str, ...] = ("General Pressure",)

_NON_ANSWER_PHRASES = frozenset(
    {"ok", "okay", "idk", "i don't know", "dont know", "not sure", "no idea", "yeah", "sure", "fine", "pass"}
)
_STRONG_SIGNAL_KEYWORDS = (
    "%",
    "$",
    "interviewed",
    "surveyed",
    "validated",
    "tested",
    "piloted",
    "revenue",
    "users",
    "customers",
    "students",
    "signups",
    "paying",
)


# ---------------------------------------------------------------------------
# Domain exceptions
# ---------------------------------------------------------------------------


class InvalidWorkflowActionError(Exception):
    """The requested action isn't allowed given the simulation's current
    phase or state (e.g. answering outside PITCH_BATTLE, negotiating a
    deal that was never made available)."""


# ---------------------------------------------------------------------------
# Result types — one workflow call, one small typed bundle of what changed.
# Routes build their Pydantic response from these; no ORM object crosses
# the API boundary unconverted.
# ---------------------------------------------------------------------------


@dataclass
class StartResult:
    session: SimulationSession
    judge_question: BattleQuestionOutput


@dataclass
class AnswerResult:
    session: SimulationSession
    judge_question: BattleQuestionOutput | None = None
    pitch_scorecard: Scorecard | None = None


@dataclass
class RetryResult:
    session: SimulationSession
    feedback: RetryFeedbackOutput


@dataclass
class DealResult:
    session: SimulationSession
    judge_response: DealNegotiationOutput | None = None
    deal_scorecard: Scorecard | None = None
    final_scorecard: Scorecard | None = None


@dataclass
class CompleteResult:
    session: SimulationSession
    final_scorecard: Scorecard
    already_completed: bool = False


# ---------------------------------------------------------------------------
# Pure helpers — no I/O, unit-testable without a database.
# ---------------------------------------------------------------------------


def classify_answer_quality(answer: str) -> str:
    """Rule-based classification, no model call — condensed reimplementation
    of the concept in legacy/core/battle_flow.py::classify_answer_quality.
    Returns "strong" | "partial" | "weak" | "non_answer"."""
    text = answer.strip()
    word_count = len(text.split())
    lower = text.lower()

    if word_count < 4:
        return "non_answer"
    if lower in _NON_ANSWER_PHRASES:
        return "non_answer"
    if any(keyword in lower for keyword in _STRONG_SIGNAL_KEYWORDS):
        return "strong"
    if word_count < 8:
        return "weak"
    return "partial"


def _pick_next_attack_tag(
    persona_type: str, attack_attempts: dict[str, int], completed_attack_tags: list[str]
) -> str:
    """Prefer an untried tag; otherwise the least-attempted tag not yet
    completed; otherwise cycle back to the first tag."""
    tags = ATTACK_TAGS_BY_PERSONA.get(persona_type, _DEFAULT_ATTACK_TAGS)
    for tag in tags:
        if tag not in attack_attempts:
            return tag
    remaining = [tag for tag in tags if tag not in completed_attack_tags]
    if remaining:
        return min(remaining, key=lambda tag: attack_attempts.get(tag, 0))
    return tags[0]


def _allowed_attack_tags(persona_type: str) -> list[str]:
    return list(ATTACK_TAGS_BY_PERSONA.get(persona_type, _DEFAULT_ATTACK_TAGS))


def _decide_next_battle_action(
    persona_type: str,
    active_attack_tag: str,
    attack_attempts: dict[str, int],
    completed_attack_tags: list[str],
    quality: str,
) -> tuple[str, str, dict[str, int], list[str]]:
    """Condensed reimplementation of legacy/core/battle_flow.py's
    decide_next_judge_action: a strong answer, or hitting the per-tag
    attempt limit, advances to a new tag; anything else follows up on the
    same tag. V1's "move_next_tag" and "move_after_limit" outcomes are
    collapsed into one "advance" action here since both have the same net
    effect (mark the tag done, pick the next one) and the only distinction
    that matters to the AI layer is follow_up vs. a fresh question.

    Returns (action, next_attack_tag, updated_attack_attempts, updated_completed_tags).
    action is "follow_up" or "advance".
    """
    attempts = dict(attack_attempts)
    completed = list(completed_attack_tags)
    current_attempts = attempts.get(active_attack_tag, 1)

    if quality == "strong" or current_attempts >= MAX_ATTEMPTS_PER_ATTACK_TAG:
        if active_attack_tag not in completed:
            completed.append(active_attack_tag)
        next_tag = _pick_next_attack_tag(persona_type, attempts, completed)
        attempts[next_tag] = attempts.get(next_tag, 0) + 1
        return "advance", next_tag, attempts, completed

    attempts[active_attack_tag] = current_attempts + 1
    return "follow_up", active_attack_tag, attempts, completed


def _count_asked_tag(
    attack_attempts: dict[str, int], planned_tag: str, asked_tag: str
) -> dict[str, int]:
    """Move the attempt counted for `planned_tag` to the tag the judge really
    asked about. The model sometimes picks another allowed tag. The planned
    one must then stay untried, so it still gets its turn."""
    attempts = dict(attack_attempts)
    if asked_tag != planned_tag:
        attempts[planned_tag] -= 1
        if attempts[planned_tag] == 0:
            del attempts[planned_tag]
        attempts[asked_tag] = attempts.get(asked_tag, 0) + 1
    return attempts


def _persona_type_from_judge_config_version(judge_config_version: str) -> str:
    """"skeptical_vc-v1" -> "skeptical_vc" — same convention SimulationService
    uses to build judge_config_version in the first place."""
    return judge_config_version.rpartition("-v")[0]


def _to_recent_events(events: list[ConversationEvent]) -> list[RecentEvent]:
    return [
        RecentEvent(
            role=event.get("role"),
            content=event.get("content"),
            round=event.get("round"),
            event_type=event.get("event_type"),
        )
        for event in events
    ]


_BATTLE_EVENTS = frozenset({"judge_question", "judge_followup", "founder_answer"})
_DEAL_EVENTS = frozenset({FOUNDER_DEAL_EVENT, JUDGE_DEAL_EVENT})


def _transcript(events: list[ConversationEvent], types: frozenset[str]) -> list[RecentEvent]:
    """The events to score. A founder message sent again after a failed
    request counts once."""
    kept: list[ConversationEvent] = []
    for event in events:
        if event.get("event_type") not in types:
            continue
        repeated = (
            kept
            and event.get("role") == "user"
            and all(kept[-1].get(k) == event.get(k) for k in ("event_type", "round", "content"))
        )
        if not repeated:
            kept.append(event)
    return _to_recent_events(kept)


def _wrong_calculations(answer: str) -> list[str]:
    """Mistakes the judge should not repeat. Models often miss them."""
    return [
        f'WRONG: "{check.quote}". {check.explanation}'
        for check in check_numbers([answer])
        if check.status is CheckStatus.WRONG
    ]


def _question_answered_by(answer: str, events: list[ConversationEvent]) -> str | None:
    """The judge question this battle answer replied to, or None if the
    answer isn't in `events` (the client supplies its text)."""
    question: str | None = None
    for event in events:
        if event.get("event_type") in ("judge_question", "judge_followup"):
            question = event.get("content")
        elif event.get("event_type") == "founder_answer":
            if (event.get("content") or "").strip() == answer.strip():
                return question
    return None


# ---------------------------------------------------------------------------
# SimulationWorkflowService
# ---------------------------------------------------------------------------


class SimulationWorkflowService:
    def __init__(
        self,
        simulations: SimulationService,
        orchestrator: AIOrchestrator,
        scoring: ScoringService,
    ) -> None:
        self.simulations = simulations
        self.orchestrator = orchestrator
        self.scoring = scoring

    # -- start ---------------------------------------------------------

    async def start_simulation(
        self,
        *,
        user_id: uuid.UUID,
        pitch_id: uuid.UUID,
        persona_type: str,
        difficulty: Difficulty,
    ) -> StartResult:
        judge_persona = await self.simulations.judge_personas.get_active_by_persona_type(persona_type)
        if judge_persona is None:
            raise JudgePersonaNotFoundError(persona_type)

        session_row = await self.simulations.start_simulation(
            user_id=user_id,
            pitch_id=pitch_id,
            judge_persona_id=judge_persona.id,
            difficulty=difficulty,
        )

        first_tag = _pick_next_attack_tag(persona_type, {}, [])
        request = BattleQuestionRequest(
            judge_config_version=session_row.judge_config_version,
            difficulty=session_row.difficulty,
            pitch_snapshot=session_row.pitch_snapshot,
            current_phase=session_row.current_phase.value,
            battle_round=1,
            active_attack_tag=first_tag,
            allowed_attack_tags=_allowed_attack_tags(persona_type),
        )
        ai_result = await self.orchestrator.generate_battle_question(request)
        resolved_tag = ai_result.attack_tag or first_tag

        await self.simulations.record_event(
            session_row.id,
            user_id,
            event_type="judge_question",
            role="assistant",
            content=ai_result.question,
            round=1,
            metadata={"attack_tag": resolved_tag, "is_follow_up": False},
            state_patch={"active_attack_tag": resolved_tag, "attack_attempts": {resolved_tag: 1}},
        )
        session_row = await self.simulations.update_runtime_checkpoint(
            session_row.id, user_id, battle_round_count=1
        )

        return StartResult(session=session_row, judge_question=ai_result)

    # -- answer / battle progression ----------------------------------

    async def submit_answer(
        self, simulation_id: uuid.UUID, user_id: uuid.UUID, *, answer: str, input_mode: str | None = None
    ) -> AnswerResult:
        session_row = await self.simulations.get_simulation(simulation_id, user_id)
        self._ensure_active(session_row)
        if session_row.current_phase != SimulationPhase.PITCH_BATTLE:
            raise InvalidWorkflowActionError(
                f"Cannot submit a battle answer from phase {session_row.current_phase.value}"
            )

        if session_row.battle_round_count >= MAX_BATTLE_ROUNDS and (
            scored := await self._scorecard(simulation_id, ScorecardType.PITCH)
        ):
            # Scored before, but the phase change failed. Finish that now; an
            # answer after scoring must not enter the record.
            return await self._leave_battle(session_row, user_id, scored)

        live_state = await self.simulations.get_live_state(simulation_id, user_id) or {}
        active_tag = live_state.get("active_attack_tag") or _DEFAULT_ATTACK_TAGS[0]
        attack_attempts: dict[str, int] = dict(live_state.get("attack_attempts") or {})
        completed_tags: list[str] = list(live_state.get("completed_attack_tags") or [])
        current_round = session_row.battle_round_count

        quality = classify_answer_quality(answer)
        await self.simulations.record_event(
            simulation_id,
            user_id,
            event_type="founder_answer",
            role="user",
            content=answer,
            round=current_round,
            input_mode=input_mode,
            metadata={"quality": quality},
            state_patch={"last_answer_quality": quality},
        )

        if current_round >= MAX_BATTLE_ROUNDS:
            return await self._finish_battle(session_row, user_id, completed_tags)

        persona_type = _persona_type_from_judge_config_version(session_row.judge_config_version)
        action, next_tag, updated_attempts, updated_completed = _decide_next_battle_action(
            persona_type, active_tag, attack_attempts, completed_tags, quality
        )

        recent_events = _to_recent_events(
            await self.simulations.conversations.get_latest_events(simulation_id, limit=20)
        )
        next_round = current_round + 1

        if action == "follow_up":
            followup_request = BattleFollowupRequest(
                judge_config_version=session_row.judge_config_version,
                difficulty=session_row.difficulty,
                pitch_snapshot=session_row.pitch_snapshot,
                current_phase=session_row.current_phase.value,
                battle_round=next_round,
                active_attack_tag=next_tag,
                completed_attack_tags=updated_completed,
                prior_answer=answer,
                recent_events=recent_events,
                number_checks=_wrong_calculations(answer),
            )
            ai_result = await self.orchestrator.generate_battle_followup(followup_request)
        else:
            question_request = BattleQuestionRequest(
                judge_config_version=session_row.judge_config_version,
                difficulty=session_row.difficulty,
                pitch_snapshot=session_row.pitch_snapshot,
                current_phase=session_row.current_phase.value,
                battle_round=next_round,
                active_attack_tag=next_tag,
                completed_attack_tags=updated_completed,
                allowed_attack_tags=_allowed_attack_tags(persona_type),
                recent_events=recent_events,
            )
            ai_result = await self.orchestrator.generate_battle_question(question_request)

        resolved_tag = ai_result.attack_tag or next_tag
        await self.simulations.record_event(
            simulation_id,
            user_id,
            event_type="judge_followup" if action == "follow_up" else "judge_question",
            role="assistant",
            content=ai_result.question,
            round=next_round,
            metadata={"attack_tag": resolved_tag, "is_follow_up": ai_result.is_follow_up},
            state_patch={
                "active_attack_tag": resolved_tag,
                "attack_attempts": _count_asked_tag(updated_attempts, next_tag, resolved_tag),
                "completed_attack_tags": updated_completed,
            },
        )
        session_row = await self.simulations.update_runtime_checkpoint(
            simulation_id, user_id, battle_round_count=next_round
        )

        return AnswerResult(session=session_row, judge_question=ai_result)

    async def _finish_battle(
        self, session_row: SimulationSession, user_id: uuid.UUID, completed_tags: list[str]
    ) -> AnswerResult:
        """Scores the pitch BEFORE transitioning out of PITCH_BATTLE.

        Ordering matters for reliability: PITCH_SCORING's only legal exits
        are RETRY/DEAL/COMPLETED (never back to PITCH_BATTLE), so if the
        AI scoring call failed *after* an already-committed transition into
        PITCH_SCORING, the simulation would be stranded there permanently —
        no scorecard, and no phase left that can produce one. Scoring first
        means a failure here leaves current_phase untouched at
        PITCH_BATTLE, which submit_answer already treats as fully valid and
        retryable (see module docstring / PHASE_16_RELIABILITY.md).
        """
        simulation_id = session_row.id

        recent_events = _transcript(await self._all_events(simulation_id), _BATTLE_EVENTS)
        scoring_request = PitchScoringRequest(
            judge_config_version=session_row.judge_config_version,
            difficulty=session_row.difficulty,
            pitch_snapshot=session_row.pitch_snapshot,
            current_phase=SimulationPhase.PITCH_BATTLE.value,
            battle_round=session_row.battle_round_count,
            completed_attack_tags=completed_tags,
            recent_events=recent_events,
        )
        try:
            pitch_scorecard = await self.scoring.score_pitch(simulation_id, scoring_request)
        except DuplicateScorecardError:
            # Another request scored the same battle first. Its result stands.
            existing = await self._scorecard(simulation_id, ScorecardType.PITCH)
            if existing is None:
                raise
            pitch_scorecard = existing
        return await self._leave_battle(session_row, user_id, pitch_scorecard)

    async def _leave_battle(
        self, session_row: SimulationSession, user_id: uuid.UUID, pitch_scorecard: Scorecard
    ) -> AnswerResult:
        simulation_id = session_row.id
        await self.simulations.reload_for_update(session_row)
        if session_row.current_phase != SimulationPhase.PITCH_BATTLE:
            return AnswerResult(session=session_row, pitch_scorecard=pitch_scorecard)

        deal_status = (
            DealStatus.AVAILABLE
            if pitch_scorecard.overall_score >= DEAL_AVAILABILITY_MIN_PITCH_SCORE
            else DealStatus.NOT_AVAILABLE
        )
        session_row = await self.simulations.transition_phase(
            simulation_id, user_id, SimulationPhase.PITCH_SCORING, deal_status=deal_status
        )
        session_row = await self.simulations.transition_phase(simulation_id, user_id, SimulationPhase.RETRY)

        return AnswerResult(session=session_row, judge_question=None, pitch_scorecard=pitch_scorecard)

    # -- retry -----------------------------------------------------------

    async def submit_retry(
        self, simulation_id: uuid.UUID, user_id: uuid.UUID, *, original_answer: str, retry_answer: str
    ) -> RetryResult:
        session_row = await self.simulations.get_simulation(simulation_id, user_id)
        self._ensure_active(session_row)
        if session_row.current_phase != SimulationPhase.RETRY:
            raise InvalidWorkflowActionError(f"Retry isn't available from phase {session_row.current_phase.value}")

        await self.simulations.record_event(
            simulation_id, user_id, event_type="founder_retry_answer", role="user", content=retry_answer
        )

        events = await self.simulations.conversations.get_latest_events(simulation_id, limit=50)
        request = RetryFeedbackRequest(
            judge_config_version=session_row.judge_config_version,
            difficulty=session_row.difficulty,
            pitch_snapshot=session_row.pitch_snapshot,
            current_phase=SimulationPhase.RETRY.value,
            question=_question_answered_by(original_answer, events),
            original_answer=original_answer,
            retry_answer=retry_answer,
            number_checks=_wrong_calculations(retry_answer),
        )
        ai_result = await self.orchestrator.generate_retry_feedback(request)

        await self.simulations.record_event(
            simulation_id,
            user_id,
            event_type="judge_retry_feedback",
            role="assistant",
            content=ai_result.feedback,
            metadata={"improved": ai_result.improved, "remaining_gap": ai_result.remaining_gap},
        )

        return RetryResult(session=session_row, feedback=ai_result)

    # -- deal --------------------------------------------------------------

    async def submit_deal_action(
        self,
        simulation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        founder_message: str,
        finalize: bool = False,
    ) -> DealResult:
        session_row = await self.simulations.get_simulation(simulation_id, user_id)
        self._ensure_active(session_row)

        if session_row.current_phase == SimulationPhase.RETRY:
            if session_row.deal_status != DealStatus.AVAILABLE:
                raise InvalidWorkflowActionError("Deal negotiation is not available for this simulation")
            session_row = await self.simulations.transition_phase(simulation_id, user_id, SimulationPhase.DEAL)
            deal_round = 1
        elif session_row.current_phase == SimulationPhase.DEAL:
            if scored := await self._scorecard(simulation_id, ScorecardType.DEAL):
                # Scored before, but finishing failed. The negotiation is over.
                return await self._finish_deal(session_row, user_id, scored)
            deal_round = session_row.deal_round_count + 1
        else:
            raise InvalidWorkflowActionError(
                f"Deal negotiation isn't available from phase {session_row.current_phase.value}"
            )

        await self.simulations.record_event(
            simulation_id,
            user_id,
            event_type=FOUNDER_DEAL_EVENT,
            role="user",
            content=founder_message,
            round=deal_round,
        )

        events = await self._all_events(simulation_id)
        record = build_deal_record(session_row.pitch_snapshot, events)
        request = DealNegotiationRequest(
            judge_config_version=session_row.judge_config_version,
            difficulty=session_row.difficulty,
            pitch_snapshot=session_row.pitch_snapshot,
            current_phase=SimulationPhase.DEAL.value,
            deal_round=deal_round,
            founder_offer=founder_message,
            recent_events=_to_recent_events(events),
            deal_record=record.render(),
            number_checks=_wrong_calculations(founder_message),
        )
        ai_result = await self.orchestrator.generate_deal_negotiation(
            request, check=lambda output, _last: record.problem_with(output)
        )

        await self.simulations.record_event(
            simulation_id,
            user_id,
            event_type=JUDGE_DEAL_EVENT,
            role="assistant",
            content=ai_result.response,
            round=deal_round,
            metadata={
                "negotiation_tag": ai_result.negotiation_tag,
                "decision": ai_result.decision.value,
                "terms": dump_terms(ai_result.terms),
            },
        )
        session_row = await self.simulations.update_runtime_checkpoint(
            simulation_id, user_id, deal_round_count=deal_round
        )

        if not finalize:
            return DealResult(session=session_row, judge_response=ai_result)

        # Score BEFORE transitioning to DEAL_SCORING — same reasoning as
        # _finish_battle: DEAL_SCORING's only legal exit is COMPLETED, so a
        # scoring failure after an already-committed transition would
        # strand the simulation with no scorecard and no way back to DEAL.
        # Scoring first keeps current_phase at DEAL (fully negotiable/
        # retryable) until a DEAL scorecard actually exists.
        events = await self._all_events(simulation_id)
        record = build_deal_record(session_row.pitch_snapshot, events)
        deal_scoring_request = DealScoringRequest(
            judge_config_version=session_row.judge_config_version,
            difficulty=session_row.difficulty,
            pitch_snapshot=session_row.pitch_snapshot,
            current_phase=SimulationPhase.DEAL.value,
            deal_round=deal_round,
            recent_events=_transcript(events, _DEAL_EVENTS),
            original_ask=session_row.pitch_snapshot.get("ask"),
            final_terms=record.describe(record.agreed_terms),
            outcome=record.outcome.value,
            deal_record=record.render_for_scoring(),
        )
        try:
            deal_scorecard = await self.scoring.score_deal(
                simulation_id, deal_scoring_request, deal_record=record.as_dict()
            )
        except DuplicateScorecardError:
            existing = await self._scorecard(simulation_id, ScorecardType.DEAL)
            if existing is None:
                raise
            deal_scorecard = existing
        return await self._finish_deal(session_row, user_id, deal_scorecard, ai_result)

    async def _finish_deal(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        deal_scorecard: Scorecard,
        judge_response: DealNegotiationOutput | None = None,
    ) -> DealResult:
        """DealStatus.COMPLETED means the deal phase is over. Whether there was
        an agreement is in the DEAL scorecard (coaching.deal.outcome)."""
        simulation_id = session_row.id
        await self.simulations.reload_for_update(session_row)
        if session_row.current_phase == SimulationPhase.DEAL:
            await self.simulations.transition_phase(
                simulation_id,
                user_id,
                SimulationPhase.DEAL_SCORING,
                deal_status=DealStatus.COMPLETED,
            )

        complete_result = await self.complete_simulation(simulation_id, user_id)

        return DealResult(
            session=complete_result.session,
            judge_response=judge_response,
            deal_scorecard=deal_scorecard,
            final_scorecard=complete_result.final_scorecard,
        )

    # -- complete / finalize -----------------------------------------------

    async def complete_simulation(self, simulation_id: uuid.UUID, user_id: uuid.UUID) -> CompleteResult:
        """Idempotent-safe: calling this again on an already-COMPLETED
        simulation returns its existing FINAL scorecard rather than
        erroring or recomputing it."""
        session_row = await self.simulations.get_simulation(simulation_id, user_id)

        if session_row.status == SimulationStatus.COMPLETED:
            final = await self.scoring.scores.get_by_session_and_type(simulation_id, ScorecardType.FINAL)
            if final is None:
                raise SimulationPersistenceError(
                    f"Simulation {simulation_id} is COMPLETED but has no FINAL scorecard"
                )
            return CompleteResult(session=session_row, final_scorecard=final, already_completed=True)

        self._ensure_active(session_row)

        if session_row.current_phase == SimulationPhase.DEAL:
            raise InvalidWorkflowActionError("Cannot complete: deal negotiation is still in progress")
        if session_row.current_phase not in (
            SimulationPhase.PITCH_SCORING,
            SimulationPhase.RETRY,
            SimulationPhase.DEAL_SCORING,
        ):
            raise InvalidWorkflowActionError(f"Cannot complete from phase {session_row.current_phase.value}")

        deal_status = session_row.deal_status
        if deal_status == DealStatus.AVAILABLE:
            # Deal was offered but the founder is completing without using it.
            session_row = await self.simulations.update_runtime_checkpoint(
                simulation_id, user_id, deal_status=DealStatus.SKIPPED
            )
            deal_status = DealStatus.SKIPPED

        try:
            final = await self.scoring.finalize_score(simulation_id, deal_status=deal_status)
        except DuplicateScorecardError:
            # A FINAL scorecard already exists but status never reached
            # COMPLETED — e.g. a prior call's finalize_score succeeded and
            # then mark_completed failed before this retry. Both writes are
            # local Postgres commits with nothing failure-prone (no AI
            # call) in between, so this window is narrow, but reusing the
            # existing FINAL row rather than erroring means a retry can
            # still finish the job instead of being stuck forever on a
            # duplicate-scorecard error for a scorecard the caller never
            # actually got confirmation of.
            final = await self.scoring.scores.get_by_session_and_type(simulation_id, ScorecardType.FINAL)
            if final is None:
                raise
        session_row = await self.simulations.mark_completed(simulation_id, user_id)

        return CompleteResult(session=session_row, final_scorecard=final, already_completed=False)

    # -- shared reads and guards ---------------------------------------

    async def _all_events(self, simulation_id: uuid.UUID) -> list[ConversationEvent]:
        """The whole conversation: a deal's first offer matters as much as its
        last. PromptBuilder limits what is really sent."""
        document = await self.simulations.conversations.get_by_simulation_id(simulation_id)
        return document["events"] if document else []

    async def _scorecard(
        self, simulation_id: uuid.UUID, scorecard_type: ScorecardType
    ) -> Scorecard | None:
        return await self.scoring.scores.get_by_session_and_type(simulation_id, scorecard_type)

    @staticmethod
    def _ensure_active(session_row: SimulationSession) -> None:
        if session_row.status != SimulationStatus.ACTIVE:
            raise SimulationTerminalError(
                f"Simulation {session_row.id} is {session_row.status.value}, not ACTIVE"
            )
