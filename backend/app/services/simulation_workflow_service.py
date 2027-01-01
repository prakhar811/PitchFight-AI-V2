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
"Weak" cutoff (40) the deal/final label bands already use. With GROUNDED_AI the
conversation must also hold something to negotiate about — see
app/scoring/eligibility.py.

Repeated requests: a client that got no reply sends its message again, and two
tabs can send at the same moment. Each round therefore gets one judge question
(or deal reply) and one founder message. Two layers make sure of it, and neither
holds a database lock or transaction while the model is working:

- a claim in PostgreSQL (operation_claims.py) lets one request work on a
  simulation at a time, so the same request sent twice asks the model once
- the atomic writes to the conversation (`unless`, `given`) decide what is saved,
  even if a claim expired and two workers are running

A request that finds its round already finished gets the saved reply if it sent
the same message, and an error otherwise.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncGenerator, Collection
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.ai.orchestrator import AIOrchestrator, AIOutputParseError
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
from app.core.config import settings
from app.core.logging import log_event, simulation_context
from app.core.metrics import metrics
from app.models import (
    DealStatus,
    Difficulty,
    Scorecard,
    ScorecardType,
    SimulationPhase,
    SimulationSession,
)
from app.models.enums import SimulationStatus
from app.repositories.conversation_repository import (
    ConversationEvent,
    EventAlreadyRecordedError,
)
from app.scoring.eligibility import is_eligible
from app.scoring.numbers import CheckStatus, check_numbers
from app.scoring.service import DuplicateScorecardError, ScoringService
from app.services.deal_policy import (
    POLICY_VERSION,
    decision_for,
    fallback_reply,
    plan_reply,
    reply_problem,
)
from app.services.deal_record import (
    FOUNDER_DEAL_EVENT,
    JUDGE_DEAL_EVENT,
    DealRecord,
    build_deal_record,
    dump_terms,
)
from app.services.operation_claims import (
    Claim,
    OperationClaims,
    OperationInProgressError,
    fingerprint,
)
from app.services.simulation_service import (
    JudgePersonaNotFoundError,
    SimulationNotFoundError,
    SimulationPersistenceError,
    SimulationService,
    SimulationTerminalError,
)

logger = logging.getLogger(__name__)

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

# How often a start with an Idempotency-Key begins again because a simultaneous
# request with the same key failed.
MAX_START_ATTEMPTS = 3

# A simulation that still has no first question after this long never gets one.
UNSTARTED_AFTER = timedelta(minutes=10)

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


class IdempotencyKeyReusedError(Exception):
    """The same key came with a different start request."""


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
            event_id=event.get("event_id"),
        )
        for event in events
    ]


_JUDGE_BATTLE_EVENTS = ("judge_question", "judge_followup")
_BATTLE_EVENTS = frozenset({*_JUDGE_BATTLE_EVENTS, "founder_answer"})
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


def _find(
    events: list[ConversationEvent], types: Collection[str], **values: object
) -> ConversationEvent | None:
    """The first event of one of these types with exactly these values."""
    for event in events:
        if event["event_type"] in types and all(event.get(k) == v for k, v in values.items()):
            return event
    return None


def _saved_question(event: ConversationEvent) -> BattleQuestionOutput:
    metadata = event.get("metadata") or {}
    return BattleQuestionOutput(
        question=event["content"],
        attack_tag=metadata["attack_tag"],
        is_follow_up=metadata.get("is_follow_up", False),
    )


def _saved_deal_reply(event: ConversationEvent) -> DealNegotiationOutput:
    metadata = event.get("metadata") or {}
    return DealNegotiationOutput(
        response=event["content"],
        decision=metadata["decision"],
        terms=metadata.get("terms"),
        negotiation_tag=metadata.get("negotiation_tag"),
    )


_ROUND_OVER = "This round was already played with a different message. Load the latest state."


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
        *,
        claim_lease_seconds: float | None = None,
    ) -> None:
        self.simulations = simulations
        self.orchestrator = orchestrator
        self.scoring = scoring
        self.claims = OperationClaims(
            simulations.session,
            lease_seconds=claim_lease_seconds or settings.operation_lease_seconds,
        )

    @asynccontextmanager
    async def _claimed(
        self, session_row: SimulationSession, request: str
    ) -> AsyncGenerator[Claim, None]:
        """Only this request works on the simulation inside the block. Starts
        with a fresh row, since another request may just have changed it."""
        with simulation_context(session_row.id):
            claim = await self.claims.acquire(session_row.id, request)
            if claim.waited:
                metrics.count("workflow_events_total", event="waited_for_same_request")
            try:
                await self.simulations.session.refresh(session_row)
                yield claim
            except BaseException:
                await self.claims.release(claim, failed=True)
                raise
            await self.claims.release(claim)

    async def _before_model_call(self) -> None:
        """Ends the read transaction, so that a slow model doesn't hold one of
        the few database connections."""
        await self.simulations.release()

    # -- start ---------------------------------------------------------

    async def start_simulation(
        self,
        *,
        user_id: uuid.UUID,
        pitch_id: uuid.UUID,
        persona_type: str,
        difficulty: Difficulty,
        idempotency_key: str | None = None,
    ) -> StartResult:
        """The same `idempotency_key` always means the same simulation: sending
        a start again after a timeout returns it instead of making another."""
        request = fingerprint("start", pitch_id, persona_type, difficulty.value)
        for _ in range(MAX_START_ATTEMPTS):
            session_row = (
                await self.simulations.sessions.get_by_idempotency_key(user_id, idempotency_key)
                if idempotency_key
                else None
            )
            if session_row is None:
                session_row = await self._create_simulation(
                    user_id, pitch_id, persona_type, difficulty, idempotency_key, request
                )
            elif session_row.request_fingerprint != request:
                raise IdempotencyKeyReusedError(
                    "This Idempotency-Key was already used for a different start request"
                )
            if session_row is None:
                continue  # created by a simultaneous request with this key
            try:
                async with self._claimed(session_row, request) as claim:
                    return await self._first_question(session_row, user_id, persona_type, claim)
            except SimulationNotFoundError:
                # The request that created it failed and removed it again.
                if not idempotency_key:
                    raise
        raise OperationInProgressError("This simulation could not be started. Try again.")

    async def _create_simulation(
        self,
        user_id: uuid.UUID,
        pitch_id: uuid.UUID,
        persona_type: str,
        difficulty: Difficulty,
        idempotency_key: str | None,
        request: str,
    ) -> SimulationSession | None:
        """None if a simultaneous request with the same key was first."""
        judge_persona = await self.simulations.judge_personas.get_active_by_persona_type(persona_type)
        if judge_persona is None:
            raise JudgePersonaNotFoundError(persona_type)

        await self.simulations.sessions.abandon_unstarted(user_id, UNSTARTED_AFTER)
        try:
            return await self.simulations.start_simulation(
                user_id=user_id,
                pitch_id=pitch_id,
                judge_persona_id=judge_persona.id,
                difficulty=difficulty,
                idempotency_key=idempotency_key,
                request_fingerprint=request if idempotency_key else None,
            )
        except SimulationPersistenceError as exc:
            if isinstance(exc.__cause__, IntegrityError) and "idempotency_key" in str(
                exc.__cause__.orig
            ):
                return None
            raise

    async def _first_question(
        self, session_row: SimulationSession, user_id: uuid.UUID, persona_type: str, claim: Claim
    ) -> StartResult:
        simulation_id = session_row.id
        asked = _find(await self._all_events(simulation_id), _JUDGE_BATTLE_EVENTS, round=1)
        if asked is not None:
            session_row = await self._reach_round(session_row, user_id, battle=1)
            return StartResult(session=session_row, judge_question=_saved_question(asked))
        self._ensure_active(session_row)
        try:
            return await self._ask_first_question(session_row, user_id, persona_type)
        except Exception:
            # The client never learns this simulation's ID, so it would stay in
            # the history as an active battle nobody can play.
            await self._discard(claim, user_id)
            raise

    async def _discard(self, claim: Claim, user_id: uuid.UUID) -> None:
        try:
            await self.simulations.session.rollback()
            await self.claims.confirm(claim)
            await self.simulations.delete_simulation(claim.simulation_id, user_id)
        except Exception as exc:
            # The original error is the one to report.
            logger.error(
                "Could not remove the unstarted simulation %s: %s",
                claim.simulation_id,
                type(exc).__name__,
            )

    async def _ask_first_question(
        self, session_row: SimulationSession, user_id: uuid.UUID, persona_type: str
    ) -> StartResult:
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
        await self._before_model_call()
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
            unless=[{"event_type": t, "round": 1} for t in _JUDGE_BATTLE_EVENTS],
        )
        session_row = await self.simulations.update_runtime_checkpoint(
            session_row.id, user_id, battle_round_count=1
        )

        self._event("simulation_started", session_row.id)
        return StartResult(session=session_row, judge_question=ai_result)

    @staticmethod
    def _event(event: str, simulation_id: uuid.UUID, **fields: object) -> None:
        metrics.count("workflow_events_total", event=event)
        with simulation_context(simulation_id):
            log_event(logger, logging.INFO, event, **fields)

    # -- answer / battle progression ----------------------------------

    async def submit_answer(
        self,
        simulation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        answer: str,
        input_mode: str | None = None,
        round: int | None = None,
    ) -> AnswerResult:
        """`round` is the round the client believes it is answering."""
        session_row = await self.simulations.get_simulation(simulation_id, user_id)
        seen_round = round or session_row.battle_round_count
        async with self._claimed(session_row, fingerprint("answer", seen_round, answer)) as claim:
            return await self._play_answer(
                session_row,
                user_id,
                claim,
                answer=answer,
                input_mode=input_mode,
                # While waiting, the same request moved the battle on. This one
                # still answers the question it was written for.
                round=seen_round if claim.waited else round,
            )

    async def _play_answer(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        claim: Claim,
        *,
        answer: str,
        input_mode: str | None,
        round: int | None,
    ) -> AnswerResult:
        simulation_id = session_row.id
        self._ensure_active(session_row)
        if session_row.current_phase != SimulationPhase.PITCH_BATTLE:
            if round == MAX_BATTLE_ROUNDS and (
                scored := await self._scorecard(simulation_id, ScorecardType.PITCH)
            ):
                events = await self._all_events(simulation_id)
                if _find(events, ("founder_answer",), round=round, content=answer):
                    return AnswerResult(session=session_row, pitch_scorecard=scored)
            raise InvalidWorkflowActionError(
                f"Cannot submit a battle answer from phase {session_row.current_phase.value}"
            )

        if session_row.battle_round_count >= MAX_BATTLE_ROUNDS and (
            scored := await self._scorecard(simulation_id, ScorecardType.PITCH)
        ):
            # Scored before, but the phase change failed. Finish that now; an
            # answer after scoring must not enter the record.
            return await self._leave_battle(session_row, user_id, scored)

        current_round = session_row.battle_round_count
        if current_round == 0:
            raise InvalidWorkflowActionError(
                "This simulation has no question to answer. Start a new one."
            )
        events = await self._all_events(simulation_id)
        if _find(events, _JUDGE_BATTLE_EVENTS, round=current_round + 1):
            # The next question was saved, but the round count wasn't.
            return await self._question_already_asked(
                session_row, user_id, events, answer, round or current_round
            )
        if round is not None and round != current_round:
            return await self._question_already_asked(session_row, user_id, events, answer, round)

        live_state = await self.simulations.get_live_state(simulation_id, user_id) or {}
        active_tag = live_state.get("active_attack_tag") or _DEFAULT_ATTACK_TAGS[0]
        attack_attempts: dict[str, int] = dict(live_state.get("attack_attempts") or {})
        completed_tags: list[str] = list(live_state.get("completed_attack_tags") or [])

        quality = classify_answer_quality(answer)
        saved_answer = await self._save_founder_message(
            session_row,
            user_id,
            event_type="founder_answer",
            content=answer,
            round=current_round,
            unless_replied=[
                {"event_type": t, "round": current_round + 1} for t in _JUDGE_BATTLE_EVENTS
            ],
            input_mode=input_mode,
            metadata={"quality": quality},
            state_patch={"last_answer_quality": quality},
        )
        if saved_answer is None:
            return await self._question_already_asked(
                session_row, user_id, await self._all_events(simulation_id), answer, current_round
            )

        if current_round >= MAX_BATTLE_ROUNDS:
            return await self._finish_battle(session_row, user_id, completed_tags, claim)

        persona_type = _persona_type_from_judge_config_version(session_row.judge_config_version)
        action, next_tag, updated_attempts, updated_completed = _decide_next_battle_action(
            persona_type, active_tag, attack_attempts, completed_tags, quality
        )

        recent_events = _to_recent_events(
            await self.simulations.conversations.get_latest_events(simulation_id, limit=20)
        )
        next_round = current_round + 1

        await self._before_model_call()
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
        try:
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
                unless=[{"event_type": t, "round": next_round} for t in _JUDGE_BATTLE_EVENTS],
                given={"event_id": saved_answer["event_id"]},
            )
        except EventAlreadyRecordedError:
            events = await self._all_events(simulation_id)
            return await self._question_already_asked(
                session_row, user_id, events, answer, current_round
            )
        session_row = await self._reach_round(session_row, user_id, battle=next_round)

        return AnswerResult(session=session_row, judge_question=ai_result)

    async def _save_founder_message(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        *,
        event_type: str,
        content: str,
        round: int,
        unless_replied: list[dict[str, Any]],
        **details: Any,
    ) -> ConversationEvent | None:
        """Makes this the founder's one message of the round. Returns None if
        the judge has already replied.

        A message that got no reply, because the model failed, can be sent again
        or changed. The new text then takes its place, so that the judge and the
        scorer never see two messages for one round."""
        simulation_id = session_row.id
        fields: dict[str, Any] = {
            "event_type": event_type,
            "role": "user",
            "content": content,
            "round": round,
            **details,
        }
        try:
            return await self.simulations.record_event(
                simulation_id,
                user_id,
                **fields,
                unless=[{"event_type": event_type, "round": round}, *unless_replied],
            )
        except EventAlreadyRecordedError:
            events = await self._all_events(simulation_id)
        saved = [e for e in events if e["event_type"] == event_type and e.get("round") == round]
        if not saved:
            return None
        if saved[-1].get("content") == content:
            replied = any(
                all(e.get(key) == value for key, value in match.items())
                for e in events
                for match in unless_replied
            )
            return None if replied else saved[-1]
        try:
            return await self.simulations.record_event(
                simulation_id, user_id, **fields, unless=unless_replied, replaces=saved[-1]
            )
        except EventAlreadyRecordedError:
            return None

    async def _question_already_asked(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        events: list[ConversationEvent],
        answer: str,
        round: int,
    ) -> AnswerResult:
        """The saved reply to an answer that was already processed."""
        next_question = _find(events, _JUDGE_BATTLE_EVENTS, round=round + 1)
        if next_question is not None:
            session_row = await self._reach_round(session_row, user_id, battle=round + 1)
        if next_question is None or not _find(
            events, ("founder_answer",), round=round, content=answer
        ):
            raise InvalidWorkflowActionError(_ROUND_OVER)
        return AnswerResult(session=session_row, judge_question=_saved_question(next_question))

    async def _reach_round(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        *,
        battle: int = 0,
        deal: int = 0,
    ) -> SimulationSession:
        """Save the round count, unless another request already did."""
        await self.simulations.reload_for_update(session_row)
        if battle > session_row.battle_round_count:
            return await self.simulations.update_runtime_checkpoint(
                session_row.id, user_id, battle_round_count=battle
            )
        if deal > session_row.deal_round_count:
            return await self.simulations.update_runtime_checkpoint(
                session_row.id, user_id, deal_round_count=deal
            )
        await self.simulations.release()
        return session_row

    async def _finish_battle(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        completed_tags: list[str],
        claim: Claim,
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
            pitch_scorecard = await self.scoring.score_pitch(
                simulation_id, scoring_request, confirm=lambda: self.claims.confirm(claim)
            )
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
            await self.simulations.release()
            return AnswerResult(session=session_row, pitch_scorecard=pitch_scorecard)

        deal_status = (
            DealStatus.AVAILABLE
            if is_eligible(pitch_scorecard.overall_score, pitch_scorecard.coaching)
            else DealStatus.NOT_AVAILABLE
        )
        session_row = await self.simulations.transition_phase(
            simulation_id, user_id, SimulationPhase.PITCH_SCORING, deal_status=deal_status
        )
        session_row = await self.simulations.transition_phase(simulation_id, user_id, SimulationPhase.RETRY)

        self._event("pitch_scored", simulation_id, deal_status=deal_status.value)
        return AnswerResult(session=session_row, judge_question=None, pitch_scorecard=pitch_scorecard)

    # -- retry -----------------------------------------------------------

    async def submit_retry(
        self, simulation_id: uuid.UUID, user_id: uuid.UUID, *, original_answer: str, retry_answer: str
    ) -> RetryResult:
        session_row = await self.simulations.get_simulation(simulation_id, user_id)
        request = fingerprint("retry", original_answer, retry_answer)
        async with self._claimed(session_row, request):
            return await self._coach_retry(
                session_row, user_id, original_answer=original_answer, retry_answer=retry_answer
            )

    async def _coach_retry(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        *,
        original_answer: str,
        retry_answer: str,
    ) -> RetryResult:
        simulation_id = session_row.id
        self._ensure_active(session_row)
        if session_row.current_phase != SimulationPhase.RETRY:
            raise InvalidWorkflowActionError(f"Retry isn't available from phase {session_row.current_phase.value}")

        events = await self._all_events(simulation_id)
        original = next(
            (
                e
                for e in events
                if e["event_type"] == "founder_answer"
                and (e.get("content") or "").strip() == original_answer.strip()
            ),
            None,
        )
        if original is None:
            raise InvalidWorkflowActionError("original_answer isn't an answer from this battle")

        # The same new answer to the same question is one attempt. Sending it
        # again returns its feedback, or asks for it if that failed.
        answered_round = original.get("round")
        attempt = _find(
            events, ("founder_retry_answer",), round=answered_round, content=retry_answer
        )
        if attempt is None:
            used = sum(e["event_type"] == "founder_retry_answer" for e in events)
            if used >= settings.MAX_RETRY_ATTEMPTS:
                raise InvalidWorkflowActionError(
                    f"All {settings.MAX_RETRY_ATTEMPTS} retries of this simulation are used"
                )
            attempt = await self.simulations.record_event(
                simulation_id,
                user_id,
                event_type="founder_retry_answer",
                role="user",
                content=retry_answer,
                round=answered_round,
            )
        elif saved := next(
            (
                e
                for e in events
                if e["event_type"] == "judge_retry_feedback"
                and (e.get("metadata") or {}).get("answer_event_id") == attempt["event_id"]
            ),
            None,
        ):
            details = saved["metadata"]
            return RetryResult(
                session=session_row,
                feedback=RetryFeedbackOutput(
                    feedback=saved["content"],
                    improved=details["improved"],
                    remaining_gap=details.get("remaining_gap"),
                ),
            )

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
        await self._before_model_call()
        ai_result = await self.orchestrator.generate_retry_feedback(request)

        await self.simulations.record_event(
            simulation_id,
            user_id,
            event_type="judge_retry_feedback",
            role="assistant",
            content=ai_result.feedback,
            round=answered_round,
            metadata={
                "improved": ai_result.improved,
                "remaining_gap": ai_result.remaining_gap,
                "answer_event_id": attempt["event_id"],
            },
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
        round: int | None = None,
    ) -> DealResult:
        """`round` is the round the client believes this message opens."""
        session_row = await self.simulations.get_simulation(simulation_id, user_id)
        seen_round = round or session_row.deal_round_count + 1
        request = fingerprint("deal", seen_round, founder_message, finalize)
        async with self._claimed(session_row, request) as claim:
            return await self._play_deal(
                session_row,
                user_id,
                claim,
                founder_message=founder_message,
                finalize=finalize,
                round=seen_round if claim.waited else round,
            )

    async def _play_deal(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        claim: Claim,
        *,
        founder_message: str,
        finalize: bool,
        round: int | None,
    ) -> DealResult:
        simulation_id = session_row.id
        if session_row.status == SimulationStatus.COMPLETED and finalize:
            finished = await self._finished_deal(session_row, founder_message)
            if finished:
                return finished
        self._ensure_active(session_row)

        if session_row.current_phase == SimulationPhase.RETRY:
            # Another request may be completing the simulation right now.
            await self.simulations.reload_for_update(session_row)
            self._ensure_active(session_row)

        if session_row.current_phase == SimulationPhase.RETRY:
            if session_row.deal_status != DealStatus.AVAILABLE:
                raise InvalidWorkflowActionError("Deal negotiation is not available for this simulation")
            if round not in (None, 1):
                raise InvalidWorkflowActionError("The first deal round is 1")
            session_row = await self.simulations.transition_phase(simulation_id, user_id, SimulationPhase.DEAL)
        elif session_row.current_phase == SimulationPhase.DEAL:
            await self.simulations.release()
            if scored := await self._scorecard(simulation_id, ScorecardType.DEAL):
                # Scored before, but finishing failed. The negotiation is over.
                reply = self._deal_reply_to(
                    await self._all_events(simulation_id),
                    founder_message,
                    session_row.deal_round_count,
                )
                return await self._finish_deal(session_row, user_id, scored, reply)
        else:
            raise InvalidWorkflowActionError(
                f"Deal negotiation isn't available from phase {session_row.current_phase.value}"
            )

        deal_round, reply = await self._negotiate(
            session_row, user_id, founder_message, finalize=finalize, round=round
        )
        session_row = await self._reach_round(session_row, user_id, deal=deal_round)
        if not finalize:
            return DealResult(session=session_row, judge_response=reply)
        await self.claims.renew(claim)
        return await self._score_deal(session_row, user_id, deal_round, reply, claim)

    async def _finished_deal(
        self, session_row: SimulationSession, founder_message: str
    ) -> DealResult | None:
        """The saved results, if this message is the one that ended the deal."""
        events = await self._all_events(session_row.id)
        reply = self._deal_reply_to(events, founder_message, session_row.deal_round_count)
        deal = await self._scorecard(session_row.id, ScorecardType.DEAL)
        final = await self._scorecard(session_row.id, ScorecardType.FINAL)
        if not (reply and deal and final):
            return None
        return DealResult(
            session=session_row, judge_response=reply, deal_scorecard=deal, final_scorecard=final
        )

    @staticmethod
    def _deal_reply_to(
        events: list[ConversationEvent], founder_message: str, round: int
    ) -> DealNegotiationOutput | None:
        """The judge's saved reply, if this message was part of that round."""
        reply = _find(events, (JUDGE_DEAL_EVENT,), round=round)
        said = _find(events, (FOUNDER_DEAL_EVENT,), round=round, content=founder_message)
        return _saved_deal_reply(reply) if reply and said else None

    async def _negotiate(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        founder_message: str,
        *,
        finalize: bool,
        round: int | None,
    ) -> tuple[int, DealNegotiationOutput]:
        """Plays one round, or finds the saved reply if it was played before.
        Returns the round and the judge's reply."""
        simulation_id = session_row.id
        events = await self._all_events(simulation_id)
        saved_rounds = session_row.deal_round_count
        last_round = saved_rounds
        if _find(events, (JUDGE_DEAL_EVENT,), round=saved_rounds + 1):
            # The reply was saved, but the round count wasn't.
            last_round = saved_rounds + 1
            await self._reach_round(session_row, user_id, deal=last_round)

        deal_round = last_round + 1
        last_reply = self._deal_reply_to(events, founder_message, last_round)
        if last_reply and finalize and round in (None, last_round, deal_round):
            # The judge already replied to this. Only the scoring is left.
            return last_round, last_reply
        if round is None:
            if last_round > saved_rounds:
                # The client may not have seen the last reply.
                if last_reply:
                    return last_round, last_reply
                raise InvalidWorkflowActionError(_ROUND_OVER)
        elif round != deal_round:
            reply = self._deal_reply_to(events, founder_message, round)
            if reply is None or finalize:
                raise InvalidWorkflowActionError(_ROUND_OVER)
            return round, reply

        if deal_round > settings.MAX_DEAL_ROUNDS and not finalize:
            raise InvalidWorkflowActionError(
                f"All {settings.MAX_DEAL_ROUNDS} deal rounds are used. Send your last message "
                "with finalize to end the deal."
            )
        saved_message = await self._save_founder_message(
            session_row,
            user_id,
            event_type=FOUNDER_DEAL_EVENT,
            content=founder_message,
            round=deal_round,
            unless_replied=[{"event_type": JUDGE_DEAL_EVENT, "round": deal_round}],
        )
        events = await self._all_events(simulation_id)
        if saved_message is None:
            return deal_round, self._saved_or_conflict(events, founder_message, deal_round)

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
        notes: dict[str, Any] = {}
        if settings.GROUNDED_AI:
            ai_result, notes = await self._reply_from_policy(session_row, record, request)
        else:
            await self._before_model_call()
            ai_result = await self.orchestrator.generate_deal_negotiation(
                request, check=lambda output, last: record.problem_with(output, last_attempt=last)
            )

        try:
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
                    **notes,
                },
                unless=[{"event_type": JUDGE_DEAL_EVENT, "round": deal_round}],
                given={"event_id": saved_message["event_id"]},
            )
        except EventAlreadyRecordedError:
            events = await self._all_events(simulation_id)
            return deal_round, self._saved_or_conflict(events, founder_message, deal_round)
        return deal_round, ai_result

    async def _reply_from_policy(
        self, session_row: SimulationSession, record: DealRecord, request: DealNegotiationRequest
    ) -> tuple[DealNegotiationOutput, dict[str, Any]]:
        """The policy works out the options, the model picks one and words it.
        Returns the reply and how it came about, for the saved event."""
        pitch = await self._scorecard(session_row.id, ScorecardType.PITCH)
        options = plan_reply(
            record,
            session_row.judge_config_version.rpartition("-v")[0],
            session_row.difficulty,
            pitch.overall_score if pitch else None,
        )
        request = request.model_copy(
            update={"options": options, "deal_record": record.render(situation=False)}
        )
        notes: dict[str, Any] = {"policy": POLICY_VERSION}
        await self._before_model_call()
        try:
            reply = await self.orchestrator.generate_deal_reply(
                request, check=lambda output, _last: reply_problem(record, options, output)
            )
        except AIOutputParseError:
            # Only bad wording ends here. Provider failures still reach the client.
            metrics.count("deal_fallback_replies_total")
            return fallback_reply(record, options), notes | {"option": options[0].id, "fallback": True}
        option = next(o for o in options if o.id == reply.option)
        return decision_for(option, reply), notes | {"option": option.id}

    def _saved_or_conflict(
        self, events: list[ConversationEvent], founder_message: str, round: int
    ) -> DealNegotiationOutput:
        reply = self._deal_reply_to(events, founder_message, round)
        if reply is None:
            raise InvalidWorkflowActionError(_ROUND_OVER)
        return reply

    async def _score_deal(
        self,
        session_row: SimulationSession,
        user_id: uuid.UUID,
        deal_round: int,
        reply: DealNegotiationOutput,
        claim: Claim,
    ) -> DealResult:
        simulation_id = session_row.id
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
            founder_cues=record.describe_cues(),
            decided_checks=record.decided_checks(),
        )
        try:
            deal_scorecard = await self.scoring.score_deal(
                simulation_id,
                deal_scoring_request,
                deal_record=record.as_dict(),
                record_check=record.score_problems,
                cue_check=record.missed_cues,
                confirm=lambda: self.claims.confirm(claim),
            )
        except DuplicateScorecardError:
            existing = await self._scorecard(simulation_id, ScorecardType.DEAL)
            if existing is None:
                raise
            deal_scorecard = existing
        return await self._finish_deal(session_row, user_id, deal_scorecard, reply)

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
        # A deal could be starting right now. Only one of the two may win.
        await self.simulations.reload_for_update(session_row)

        if session_row.status == SimulationStatus.COMPLETED:
            await self.simulations.release()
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
        await self.simulations.reload_for_update(session_row)
        if session_row.status == SimulationStatus.COMPLETED:
            await self.simulations.release()
            return CompleteResult(session=session_row, final_scorecard=final, already_completed=True)
        session_row = await self.simulations.mark_completed(simulation_id, user_id)
        self._event("simulation_completed", simulation_id, deal_status=deal_status.value)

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
