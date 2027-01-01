"""AI-layer typed structures.

- PromptBuilder's input (PromptContext) and output (BuiltPrompt).
- Small structured output contracts describing what a future ModelClient
  should eventually parse from a model response (not parsed yet).
- Provider-neutral model request/response types (ModelRequest,
  ModelResponse, ModelResponseFormat, TokenUsage) — the Phase 11 model
  abstraction layer's shared vocabulary. See app/ai/model_client.py.

No LLM calls happen here and no real model response is parsed here — these
are intent/contract types only.
"""

import enum
from decimal import Decimal
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models.enums import Difficulty

# Text the player or the workflow depends on: a blank answer is not an answer.
NonBlankStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _real_number(value: Any) -> Any:
    """Pydantic would read true as 1 and "70" as 70. Neither is a score."""
    if isinstance(value, bool | str):
        raise ValueError("must be a number")
    return value


def _drop_blank(items: Any) -> Any:
    if isinstance(items, list):
        return [item for item in items if not (isinstance(item, str) and not item.strip())]
    return items


TextList = Annotated[list[str], BeforeValidator(_drop_blank)]


class PromptTask(str, enum.Enum):
    """Centralized set of supported prompt tasks — callers select one of
    these, never an arbitrary filesystem path."""

    BATTLE_QUESTION = "BATTLE_QUESTION"
    BATTLE_FOLLOWUP = "BATTLE_FOLLOWUP"
    RETRY_FEEDBACK = "RETRY_FEEDBACK"
    DEAL_NEGOTIATION = "DEAL_NEGOTIATION"
    PITCH_SCORING = "PITCH_SCORING"
    DEAL_SCORING = "DEAL_SCORING"
    # Used instead of the three above when GROUNDED_AI is on.
    DEAL_REPLY = "DEAL_REPLY"
    PITCH_CHECKLIST = "PITCH_CHECKLIST"
    DEAL_CHECKLIST = "DEAL_CHECKLIST"


class RecentEvent(BaseModel):
    """One already-selected conversation event, as rendered into a prompt.

    Deliberately narrower than Mongo's ConversationEvent — only the fields
    useful as model context, never raw Mongo internals or arbitrary metadata.
    """

    role: str | None = None
    content: str | None = None
    round: int | None = None
    event_type: str | None = None
    # Links a scored sentence to the saved event. Never rendered.
    event_id: str | None = None


class DealOption(BaseModel):
    """One thing the judge may do now, worked out by app/services/deal_policy.py."""

    model_config = ConfigDict(frozen=True)

    id: str
    decision: "DealDecision"
    terms: "DealTerms | None" = None
    offer: str = ""  # the terms in words, such as "$25,000 for 7%"
    when: str  # when it fits, for the model


class PromptContext(BaseModel):
    """Everything PromptBuilder needs to compose one prompt.

    Supplied entirely by the caller (a future SimulationService/
    AIOrchestrator) — PromptBuilder never queries PostgreSQL, MongoDB, or
    Redis itself, and never decides the next simulation phase.
    """

    model_config = ConfigDict(frozen=True)

    judge_config_version: str
    difficulty: Difficulty
    task: PromptTask

    pitch_snapshot: dict[str, Any]

    current_phase: str
    battle_round: int = 0
    deal_round: int = 0
    active_attack_tag: str | None = None
    completed_attack_tags: list[str] = []
    # The tags this judge may use. When given, a battle question with any other
    # tag is rejected. The caller owns the vocabulary.
    allowed_attack_tags: list[str] = []

    recent_events: list[RecentEvent] = []

    # Small extra context specific to one task (e.g. the original answer
    # being retried, or the founder's latest deal offer). Free-form on
    # purpose — PromptBuilder renders it generically, it doesn't interpret it.
    task_context: dict[str, Any] | None = None

    # Facts the application worked out itself, so not untrusted content.
    deal_record: str | None = None
    number_checks: list[str] = []
    claim_checks: list[str] = []
    deal_options: list[DealOption] = []
    # The founder's sentences with their numbers. Replaces the pitch and the
    # conversation in the prompt.
    ledger: str | None = None


class BuiltPrompt(BaseModel):
    """PromptBuilder's output, ready for the future ModelClient phase.

    system_prompt: instructions (base rules, safety, persona, difficulty,
    task, output format) — never simulation-specific untrusted content.
    user_prompt: the pitch, current state, and recent conversation —
    clearly delimited as untrusted simulation content.
    """

    system_prompt: str
    user_prompt: str
    metadata: dict[str, Any]


# ---------------------------------------------------------------------------
# Structured output contracts — describe what a future ModelClient should
# eventually parse. Not used to parse anything in this phase. Deliberately
# small and task-specific rather than one shared shape for every task.
# ---------------------------------------------------------------------------


class BattleQuestionOutput(BaseModel):
    """Expected output shape for BATTLE_QUESTION / BATTLE_FOLLOWUP."""

    question: NonBlankStr
    attack_tag: NonBlankStr
    is_follow_up: bool = False
    expected_evidence: list[str] = []


class RetryFeedbackOutput(BaseModel):
    """Expected output shape for RETRY_FEEDBACK. Coaching only — no score."""

    feedback: NonBlankStr
    improved: bool
    remaining_gap: str | None = None


class DealDecision(str, enum.Enum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"  # this offer, not the whole negotiation
    COUNTER = "COUNTER"
    DISCUSS = "DISCUSS"  # no decision: a question, or nothing new on offer


class DealReplyOutput(BaseModel):
    """Expected output shape for DEAL_REPLY."""

    option: NonBlankStr
    response: NonBlankStr
    negotiation_tag: str | None = None


class DealTerms(BaseModel):
    """Money for a share of the company, in the currency of the pitch."""

    model_config = ConfigDict(frozen=True)

    amount: Decimal = Field(gt=0, allow_inf_nan=False)
    equity_percent: Decimal = Field(gt=0, lt=100, allow_inf_nan=False)


DealOption.model_rebuild()
PromptContext.model_rebuild()


class DealNegotiationOutput(BaseModel):
    """Expected output shape for DEAL_NEGOTIATION.

    The decision is a proposal. app/services/deal_record.py checks it against
    the offers really made before the workflow saves it."""

    response: NonBlankStr
    decision: DealDecision
    # What is accepted or offered. Always None for REJECT and DISCUSS.
    terms: DealTerms | None = None
    negotiation_tag: str | None = None

    @model_validator(mode="after")
    def _terms_fit_decision(self) -> Self:
        if self.decision in (DealDecision.ACCEPT, DealDecision.COUNTER):
            if self.terms is None:
                raise ValueError("this decision needs terms")
        else:
            self.terms = None
        return self


# ---------------------------------------------------------------------------
# Scoring (Phase 14) structured output contracts.
#
# The model evaluates each rubric dimension and supplies a score/reason/
# evidence per dimension — that's it. It never supplies (and these schemas
# never define a field for) an overall/total score: the deterministic
# ScoringEngine (app/scoring/engine.py) computes that in Python from these
# per-dimension scores, so there is nothing here for it to "trust" or
# "ignore" — an extra field the model invents anyway is dropped by
# Pydantic's default extra="ignore" behavior.
# ---------------------------------------------------------------------------


class DimensionEvaluation(BaseModel):
    """One rubric dimension's AI-supplied evaluation. `score` is validated
    to the 0-100 range here; which dimension keys are actually required for
    a given rubric (pitch vs deal) is a scoring-domain concern, checked by
    app/scoring/engine.py, not here."""

    score: Annotated[float, BeforeValidator(_real_number)] = Field(
        ge=0, le=100, allow_inf_nan=False
    )
    reason: NonBlankStr
    evidence: TextList = []


class GradedDimension(DimensionEvaluation):
    """Made by app/scoring/checklist.py. Never parsed from a model."""

    level: int
    refs: dict[str, list[str]]
    missing: list[str]


class ChecklistDimension(BaseModel):
    """Which founder sentences show each check. An empty list: not shown."""

    checks: dict[str, TextList]


class AssessedPoint(BaseModel):
    about: NonBlankStr  # "dimension.check"
    text: str = ""  # a comment. What the founder did is stated by the application


class ChecklistOutput(BaseModel):
    """Expected output shape for PITCH_CHECKLIST and DEAL_CHECKLIST. No number
    in it is a score: app/scoring/checklist.py works those out."""

    dimensions: dict[str, ChecklistDimension]
    strengths: list[AssessedPoint] = []
    weaknesses: list[AssessedPoint] = []
    feedback: str | None = None


class PitchScoringOutput(BaseModel):
    """Expected output shape for PITCH_SCORING. `dimensions` keys are
    validated against the pitch rubric by ScoringEngine, not here."""

    dimensions: dict[str, DimensionEvaluation]
    strengths: TextList = []
    weaknesses: TextList = []
    feedback: str | None = None


class DealScoringOutput(BaseModel):
    """Expected output shape for DEAL_SCORING. `dimensions` keys are
    validated against the deal rubric by ScoringEngine, not here."""

    dimensions: dict[str, DimensionEvaluation]
    strengths: TextList = []
    weaknesses: TextList = []
    feedback: str | None = None


# ---------------------------------------------------------------------------
# AIOrchestrator (Phase 13) inputs — one typed request per supported task.
# Everything here is content/context only; which model alias handles the
# call is a separate, orthogonal concern (see AIOrchestrator's method
# signatures), not a field on these schemas.
# ---------------------------------------------------------------------------


class BaseGenerationRequest(BaseModel):
    """Fields shared by every AIOrchestrator task-generation request —
    mirrors PromptContext minus `task` (each orchestrator method already
    implies its own task) and minus `task_context` (task-specific
    subclasses below expose their own typed extra fields instead of a
    free-form dict)."""

    model_config = ConfigDict(frozen=True)

    judge_config_version: str
    difficulty: Difficulty

    pitch_snapshot: dict[str, Any]

    current_phase: str
    battle_round: int = 0
    deal_round: int = 0
    active_attack_tag: str | None = None
    completed_attack_tags: list[str] = []
    # The tags this judge may use. When given, a battle question with any other
    # tag is rejected. The caller owns the vocabulary.
    allowed_attack_tags: list[str] = []

    recent_events: list[RecentEvent] = []

    # Calculations the application checked (app/scoring/numbers.py).
    number_checks: list[str] = []
    # Used by the checklists only, see app/scoring/ledger.py.
    claim_checks: list[str] = []
    ledger: str | None = None


class BattleQuestionRequest(BaseGenerationRequest):
    """No task-specific fields — a fresh primary question needs only the
    shared simulation context."""


class BattleFollowupRequest(BaseGenerationRequest):
    # The founder's most recent answer, being followed up on.
    prior_answer: str


class RetryFeedbackRequest(BaseGenerationRequest):
    # What the judge had asked. None when the caller can't tell.
    question: str | None = None
    original_answer: str
    retry_answer: str


class DealNegotiationRequest(BaseGenerationRequest):
    founder_offer: str | None = None
    # The offers really made, from app/services/deal_record.py.
    deal_record: str | None = None
    # What the judge may do now. Needed for generate_deal_reply only.
    options: list[DealOption] = []


class PitchScoringRequest(BaseGenerationRequest):
    """No task-specific fields — the full battle Q&A (and any retry
    exchange) needed to score a pitch already flows through the shared
    pitch_snapshot/recent_events/active+completed_attack_tags fields."""


class DealScoringRequest(BaseGenerationRequest):
    """Deal-specific scoring context. The negotiation conversation itself
    flows through the shared recent_events field (same pattern as
    DealNegotiationRequest) — these are the extra facts a transcript alone
    doesn't carry."""

    original_ask: str | None = None
    final_terms: str | None = None
    outcome: str | None = None
    deal_record: str | None = None
    # Founder sentences found by keyword, by label. Untrusted, like any quote.
    founder_cues: dict[str, str] = {}
    # Checks the deal record settles, "dimension.check" (checklists only).
    decided_checks: dict[str, bool] = {}


# ---------------------------------------------------------------------------
# Model abstraction layer — provider-neutral request/response vocabulary.
# No OpenAI message IDs, no Anthropic blocks, no Nemotron chat-template
# tokens, no Modal request types. A provider implementation adapts these,
# not the other way around.
# ---------------------------------------------------------------------------


class ModelResponseFormat(str, enum.Enum):
    """What shape of output the caller wants back. Not JSON-schema
    enforcement — just "plain text" vs "structured JSON". The provider
    implementation decides how best to request/enforce that later."""

    TEXT = "TEXT"
    JSON = "JSON"


class TokenUsage(BaseModel):
    """Token accounting for one generation call. Fields are None when a
    provider doesn't report them — never a fabricated count."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


class ModelRequest(BaseModel):
    """Provider-neutral generation request. One ModelClient consumes one
    of these and returns one ModelResponse."""

    model_config = ConfigDict(frozen=True)

    system_prompt: str
    user_prompt: str

    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None

    # How long the caller is willing to wait, streaming included. None uses
    # the provider client's configured default (MODEL_REQUEST_TIMEOUT).
    timeout_seconds: float | None = None

    response_format: ModelResponseFormat = ModelResponseFormat.TEXT
    # The exact shape wanted, for providers that can enforce one. A help, not
    # a guarantee: callers still validate the answer.
    json_schema: dict[str, Any] | None = None

    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("temperature")
    @classmethod
    def _validate_temperature(cls, value: float | None) -> float | None:
        if value is not None and value < 0:
            raise ValueError("temperature must be >= 0")
        return value

    @field_validator("max_tokens")
    @classmethod
    def _validate_max_tokens(cls, value: int | None) -> int | None:
        if value is not None and value <= 0:
            raise ValueError("max_tokens must be > 0")
        return value

    @field_validator("top_p")
    @classmethod
    def _validate_top_p(cls, value: float | None) -> float | None:
        if value is not None and not (0 <= value <= 1):
            raise ValueError("top_p must be between 0 and 1")
        return value

    @field_validator("timeout_seconds")
    @classmethod
    def _validate_timeout_seconds(cls, value: float | None) -> float | None:
        if value is not None and value <= 0:
            raise ValueError("timeout_seconds must be > 0")
        return value


class ModelResponse(BaseModel):
    """Provider-neutral generation result. raw_metadata is an optional
    escape hatch for diagnostics — never the main way callers read output."""

    content: str

    provider: str
    model: str

    finish_reason: str | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)

    latency_ms: float | None = None
    request_id: str | None = None

    raw_metadata: dict[str, Any] = Field(default_factory=dict)


class ModelStreamChunk(BaseModel):
    """One piece of a streamed generation.

    Every chunk but the last carries only `content_delta`. The last chunk
    has `is_final=True` and carries the totals; receiving it is the only
    proof that the generation completed. A stream that breaks raises a
    ModelError instead of ending early.
    """

    content_delta: str = ""
    is_final: bool = False

    provider: str
    model: str

    # Set on the final chunk only.
    finish_reason: str | None = None
    usage: TokenUsage | None = None
    ttft_ms: float | None = None
    latency_ms: float | None = None
    request_id: str | None = None


class ModelHealth(BaseModel):
    """Result of ModelClient.check_health(). `detail` is safe to log: it
    never contains credentials."""

    healthy: bool
    provider: str
    model: str
    latency_ms: float | None = None
    detail: str | None = None
