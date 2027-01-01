"""SimulationSession response schema.

Exposes durable relational metadata only — conversation history, retry
content, and other in-progress state live in MongoDB/Redis and are not
part of this schema.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.ai.schemas import DealDecision, DealTerms
from app.models.enums import DealStatus, Difficulty, SimulationPhase, SimulationStatus
from app.schemas.common import RequiredText, Storable
from app.schemas.scorecard import ScorecardRead


class SimulationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    pitch_id: uuid.UUID | None
    judge_persona_id: uuid.UUID
    pitch_snapshot: dict[str, Any]
    judge_config_version: str
    difficulty: Difficulty
    status: SimulationStatus
    current_phase: SimulationPhase
    battle_round_count: int
    deal_round_count: int
    deal_status: DealStatus
    deal_type: str | None
    started_at: datetime
    completed_at: datetime | None
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Phase 15 — simulation workflow API request/response schemas.
# ---------------------------------------------------------------------------


class StartSimulationRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "pitch_id": "3f0c6a52-5b1e-4f0e-9a43-0d6f6f1f2a11",
                    "persona_type": "skeptical_vc",
                    "difficulty": "JUDGE",
                }
            ]
        }
    )

    pitch_id: uuid.UUID
    persona_type: Annotated[str, StringConstraints(min_length=1, max_length=64), Storable]
    difficulty: Difficulty


class AnswerActionRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"answer": "42 of 60 trial users came back in week two.", "round": 1}]})

    answer: RequiredText
    input_mode: Literal["text", "voice"] | None = None
    round: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description="The round being answered: `battle_round_count` from the latest state. "
        "With it, a late or repeated request can't answer the next question by accident.",
    )


class RetryActionRequest(BaseModel):
    """`original_answer` is the exact text of a saved battle answer."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "original_answer": "We have some users.",
                    "retry_answer": "We have 60 trial users, and 42 came back in week two.",
                }
            ]
        }
    )

    original_answer: RequiredText
    retry_answer: RequiredText


class DealActionRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"message": "$25k for 4%", "finalize": False, "round": 1}]})

    message: RequiredText
    finalize: bool = Field(
        default=False, description="Score the deal and complete the simulation after this message."
    )
    round: int | None = Field(
        default=None,
        ge=1,
        le=1000,
        description="The round this message opens: `deal_round_count` + 1 from the latest state.",
    )


class JudgeQuestionRead(BaseModel):
    """Mirrors app.ai.schemas.BattleQuestionOutput."""

    model_config = ConfigDict(from_attributes=True)

    question: str
    attack_tag: str
    is_follow_up: bool
    expected_evidence: list[str] = []


class RetryFeedbackRead(BaseModel):
    """Mirrors app.ai.schemas.RetryFeedbackOutput."""

    model_config = ConfigDict(from_attributes=True)

    feedback: str
    improved: bool
    remaining_gap: str | None = None


class DealResponseRead(BaseModel):
    """Mirrors app.ai.schemas.DealNegotiationOutput."""

    model_config = ConfigDict(from_attributes=True)

    response: str
    decision: DealDecision
    terms: DealTerms | None = None
    negotiation_tag: str | None = None


class SimulationStateRead(BaseModel):
    """Durable Postgres fields plus the live Redis working state, when
    available (None once a simulation has ended and its cache has expired
    or been cleared — durable fields above still fully describe it)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: SimulationStatus
    current_phase: SimulationPhase
    difficulty: Difficulty
    judge_config_version: str
    battle_round_count: int
    deal_round_count: int
    deal_status: DealStatus
    active_attack_tag: str | None = None
    attack_attempts: dict[str, int] = {}
    completed_attack_tags: list[str] = []
    last_answer_quality: str | None = None
    started_at: datetime
    completed_at: datetime | None
    # Added for the frontend (Phase 17 final integration): a hard refresh
    # on any /arena/* route needs the judge persona and immutable pitch
    # snapshot to render at all — neither was previously exposed by this
    # endpoint. All three are read straight off the same session row
    # already loaded for the rest of this schema; no new query, no schema
    # migration, same derivation `list_simulations` already uses inline.
    pitch_id: uuid.UUID | None = None
    persona_type: str | None = None
    pitch_snapshot: dict[str, Any] = {}

    @classmethod
    def from_session_and_state(
        cls, session_row: Any, live_state: dict[str, Any] | None
    ) -> "SimulationStateRead":
        base = cls.model_validate(session_row)
        state = live_state or {}
        return base.model_copy(
            update={
                "active_attack_tag": state.get("active_attack_tag"),
                "attack_attempts": state.get("attack_attempts") or {},
                "completed_attack_tags": state.get("completed_attack_tags") or [],
                "last_answer_quality": state.get("last_answer_quality"),
                "pitch_id": session_row.pitch_id,
                "persona_type": session_row.judge_config_version.rpartition("-v")[0],
                "pitch_snapshot": session_row.pitch_snapshot or {},
            }
        )


class StartSimulationResponse(BaseModel):
    simulation: SimulationStateRead
    judge_question: JudgeQuestionRead


class AnswerActionResponse(BaseModel):
    simulation: SimulationStateRead
    judge_question: JudgeQuestionRead | None = None
    pitch_scorecard: ScorecardRead | None = None


class RetryActionResponse(BaseModel):
    simulation: SimulationStateRead
    feedback: RetryFeedbackRead


class DealActionResponse(BaseModel):
    simulation: SimulationStateRead
    judge_response: DealResponseRead | None = None
    deal_scorecard: ScorecardRead | None = None
    final_scorecard: ScorecardRead | None = None


class CompleteActionResponse(BaseModel):
    simulation: SimulationStateRead
    final_scorecard: ScorecardRead
    already_completed: bool = False


class ConversationEventRead(BaseModel):
    """API-safe event shape — never exposes a Mongo ObjectId (events are
    keyed by a plain UUID string, assigned by MongoConversationRepository,
    not by Mongo's own _id)."""

    sequence: int
    phase: str | None = None
    event_type: str
    role: str | None = None
    content: str | None = None
    round: int | None = None
    input_mode: str | None = None
    metadata: dict[str, Any] = {}
    created_at: datetime | None = None


class ConversationReplayResponse(BaseModel):
    simulation_id: uuid.UUID
    events: list[ConversationEventRead]
    next_after: int | None = Field(
        default=None, description="Send it as `after` for the next page. Null on the last page."
    )


class SimulationHistoryItem(BaseModel):
    id: uuid.UUID
    pitch_id: uuid.UUID | None
    startup_name: str | None = None
    persona_type: str
    difficulty: Difficulty
    status: SimulationStatus
    current_phase: SimulationPhase
    final_score: Decimal | None = None
    started_at: datetime
    completed_at: datetime | None


class SimulationHistoryResponse(BaseModel):
    items: list[SimulationHistoryItem]
    limit: int
    offset: int


class ScorecardListResponse(BaseModel):
    pitch: ScorecardRead | None = None
    deal: ScorecardRead | None = None
    final: ScorecardRead | None = None
