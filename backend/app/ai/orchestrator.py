"""AIOrchestrator — coordinates PromptBuilder -> ModelRouter -> ModelClient
for each PromptTask, returning typed PitchFight results.

    typed request (BattleQuestionRequest, DealNegotiationRequest, ...)
        v
    PromptContext            (this module builds it)
        v
    build_prompt()           (existing PromptBuilder — untouched)
        v
    BuiltPrompt
        v
    build_model_request()    (existing Phase 11 helper — untouched)
        v
    ModelRequest
        v
    ModelRouter.get_client(alias)   (existing — untouched)
        v
    ModelClient.generate()
        v
    ModelResponse.content (JSON text)
        v
    parsed + validated typed output (BattleQuestionOutput / etc.)
        v
    battle tasks: attack tag checked against what the caller allows

Pure AI computation only:
- no SQL, MongoDB, or Redis reads or writes
- no simulation phase transitions or round-count decisions
- no Scorecard/scoring logic
- no provider construction (AsyncOpenAI, VLLMModelClient, Modal
  credentials, ...) — callers hand this a already-configured ModelRouter

SimulationService (app/services/simulation_service.py) owns persistence
and workflow; it supplies this orchestrator's inputs and decides what to
do with its outputs. Provider/model errors (app/ai/model_errors.py)
propagate unchanged — this module doesn't hide them or retry.

Each call logs its task, provider, model, latency and token counts, never
prompt or answer text.
"""

import json
import logging
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.model_client import build_model_request
from app.ai.model_errors import ModelError
from app.ai.model_router import ModelRouter
from app.ai.prompt_builder import build_prompt
from app.ai.schemas import (
    BaseGenerationRequest,
    BattleFollowupRequest,
    BattleQuestionOutput,
    BattleQuestionRequest,
    DealNegotiationOutput,
    DealNegotiationRequest,
    DealScoringOutput,
    DealScoringRequest,
    ModelResponse,
    PitchScoringOutput,
    PitchScoringRequest,
    PromptContext,
    PromptTask,
    RetryFeedbackOutput,
    RetryFeedbackRequest,
)

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger(__name__)


class AIOutputParseError(Exception):
    """The model's response wasn't valid JSON, didn't match the task's output
    schema, or used an attack tag the caller doesn't allow. Raised instead of
    silently accepting malformed output.

    The message can reach API clients, so it never quotes the model.
    `raw_output` has the full text, for debugging only."""

    def __init__(self, message: str, *, raw_output: str = "") -> None:
        super().__init__(message)
        self.raw_output = raw_output


class AIOrchestrator:
    """Depends only on a pre-configured ModelRouter — never constructs a
    provider client itself. Model alias selection ("fake", "nemotron", ...)
    is an explicit, optional, per-call argument; the default comes from
    however the router itself was configured (see ModelRouter.default_alias)."""

    def __init__(self, router: ModelRouter) -> None:
        self._router = router

    async def generate_battle_question(
        self, request: BattleQuestionRequest, *, model_alias: str | None = None
    ) -> BattleQuestionOutput:
        context = _build_context(request, PromptTask.BATTLE_QUESTION)
        return await self._generate_battle_output(
            context, model_alias, allowed_tags=request.allowed_attack_tags, is_follow_up=False
        )

    async def generate_battle_followup(
        self, request: BattleFollowupRequest, *, model_alias: str | None = None
    ) -> BattleQuestionOutput:
        context = _build_context(
            request,
            PromptTask.BATTLE_FOLLOWUP,
            task_context={"prior_answer": request.prior_answer},
        )
        # A follow-up stays on the topic it follows up on.
        active_tag = request.active_attack_tag
        return await self._generate_battle_output(
            context,
            model_alias,
            allowed_tags=[active_tag] if active_tag else request.allowed_attack_tags,
            is_follow_up=True,
        )

    async def generate_retry_feedback(
        self, request: RetryFeedbackRequest, *, model_alias: str | None = None
    ) -> RetryFeedbackOutput:
        context = _build_context(
            request,
            PromptTask.RETRY_FEEDBACK,
            task_context=({"question": request.question} if request.question else {})
            | {
                "original_answer": request.original_answer,
                "retry_answer": request.retry_answer,
            },
        )
        return await self._generate_and_parse(context, RetryFeedbackOutput, model_alias)

    async def generate_deal_negotiation(
        self, request: DealNegotiationRequest, *, model_alias: str | None = None
    ) -> DealNegotiationOutput:
        task_context = {"founder_offer": request.founder_offer} if request.founder_offer else None
        context = _build_context(request, PromptTask.DEAL_NEGOTIATION, task_context=task_context)
        return await self._generate_and_parse(context, DealNegotiationOutput, model_alias)

    async def generate_pitch_scoring(
        self, request: PitchScoringRequest, *, model_alias: str | None = None
    ) -> PitchScoringOutput:
        """Returns the AI's per-dimension evaluation only — no overall/total
        score. Combining dimensions into a numeric total is ScoringEngine's
        job (app/scoring/engine.py), not this orchestrator's."""
        context = _build_context(request, PromptTask.PITCH_SCORING)
        return await self._generate_and_parse(context, PitchScoringOutput, model_alias)

    async def generate_deal_scoring(
        self, request: DealScoringRequest, *, model_alias: str | None = None
    ) -> DealScoringOutput:
        """Returns the AI's per-dimension evaluation only — same contract
        as generate_pitch_scoring, see its docstring."""
        task_context = {
            key: value
            for key, value in {
                "original_ask": request.original_ask,
                "final_terms": request.final_terms,
                "outcome": request.outcome,
            }.items()
            if value is not None
        } or None
        context = _build_context(request, PromptTask.DEAL_SCORING, task_context=task_context)
        return await self._generate_and_parse(context, DealScoringOutput, model_alias)

    # -- shared plumbing ----------------------------------------------------

    async def _generate_battle_output(
        self,
        context: PromptContext,
        model_alias: str | None,
        *,
        allowed_tags: list[str],
        is_follow_up: bool,
    ) -> BattleQuestionOutput:
        output = await self._generate_and_parse(context, BattleQuestionOutput, model_alias)
        tag = output.attack_tag
        if allowed_tags:
            by_lowercase = {allowed.lower(): allowed for allowed in allowed_tags}
            if tag.lower() not in by_lowercase:
                logger.warning("AI answer rejected task=%s reason=attack tag", context.task.value)
                raise AIOutputParseError(
                    f"The AI returned an invalid {context.task.value} answer: "
                    "its attack tag is not one of the allowed tags",
                    raw_output=output.model_dump_json(),
                )
            tag = by_lowercase[tag.lower()]
        # Which task ran decides this, not the model: in the Phase 12
        # evaluation, models mislabelled 4 of 30 valid answers.
        return output.model_copy(update={"attack_tag": tag, "is_follow_up": is_follow_up})

    async def _generate_and_parse(
        self, context: PromptContext, output_schema: type[T], model_alias: str | None
    ) -> T:
        built_prompt = build_prompt(context)
        model_request = build_model_request(built_prompt)

        client = self._router.get_client(model_alias)
        try:
            response = await client.generate(model_request)
        except ModelError as exc:
            logger.warning(
                "AI call failed task=%s error=%s", context.task.value, type(exc).__name__
            )
            raise
        logger.info(
            "AI call task=%s provider=%s model=%s latency_ms=%s input_tokens=%s "
            "output_tokens=%s finish_reason=%s request_id=%s",
            context.task.value,
            response.provider,
            response.model,
            None if response.latency_ms is None else round(response.latency_ms),
            response.usage.input_tokens,
            response.usage.output_tokens,
            response.finish_reason,
            response.request_id,
        )

        try:
            return _parse_structured_output(response, output_schema, context.task)
        except AIOutputParseError as exc:
            logger.warning("AI answer rejected task=%s reason=%s", context.task.value, exc)
            raise


def _build_context(
    request: BaseGenerationRequest, task: PromptTask, *, task_context: dict[str, Any] | None = None
) -> PromptContext:
    return PromptContext(
        judge_config_version=request.judge_config_version,
        difficulty=request.difficulty,
        task=task,
        pitch_snapshot=request.pitch_snapshot,
        current_phase=request.current_phase,
        battle_round=request.battle_round,
        deal_round=request.deal_round,
        active_attack_tag=request.active_attack_tag,
        completed_attack_tags=request.completed_attack_tags,
        allowed_attack_tags=request.allowed_attack_tags,
        recent_events=request.recent_events,
        task_context=task_context,
    )


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """json.loads object_pairs_hook: a model that emits the same JSON key
    twice (e.g. two "clarity" entries in a scoring `dimensions` object) is
    malformed output, not a value to silently collapse to "last one wins"."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key in model JSON output: {key!r}")
        result[key] = value
    return result


def _parse_structured_output(response: ModelResponse, schema: type[T], task: PromptTask) -> T:
    def invalid(reason: str) -> AIOutputParseError:
        return AIOutputParseError(
            f"The AI returned an invalid {task.value} answer: {reason}",
            raw_output=response.content,
        )

    try:
        data = json.loads(response.content, object_pairs_hook=_reject_duplicate_keys)
    except (ValueError, RecursionError) as exc:
        cut_off = response.finish_reason == "length"
        raise invalid(
            "it was cut off before the end" if cut_off else "it is not valid JSON"
        ) from exc

    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        # Our field names and error types only; the values are the model's.
        problems = {
            f"{error['loc'][0] if error['loc'] else 'answer'} ({error['type']})"
            for error in exc.errors()
        }
        raise invalid(", ".join(sorted(problems))) from exc
