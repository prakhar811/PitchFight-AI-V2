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
- no Scorecard/scoring logic: the caller passes its rules in as `check`
- no provider construction (AsyncOpenAI, VLLMModelClient, Modal
  credentials, ...) — callers hand this a already-configured ModelRouter

SimulationService (app/services/simulation_service.py) owns persistence
and workflow; it supplies this orchestrator's inputs and decides what to
do with its outputs. Provider/model errors (app/ai/model_errors.py)
propagate unchanged — this module doesn't hide them or retry. Only an unusable
scoring or deal answer gets a second attempt (see MAX_ATTEMPTS).

Each call logs its task, provider, model, latency and token counts, never
prompt or answer text.
"""

import json
import logging
from collections.abc import Callable
from typing import Any, NoReturn, TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.model_client import ModelClient, build_model_request
from app.ai.model_errors import ModelError
from app.ai.model_router import ModelRouter
from app.ai.output_schemas import SCORING_DIMENSIONS, output_json_schema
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
    ModelRequest,
    ModelResponse,
    PitchScoringOutput,
    PitchScoringRequest,
    PromptContext,
    PromptTask,
    RetryFeedbackOutput,
    RetryFeedbackRequest,
)

T = TypeVar("T", bound=BaseModel)

# A caller's own rules for an answer that already fits the schema. Gets the
# answer and whether this was the last attempt; returns what is wrong, in words
# safe to show to users and to the model, or None.
OutputCheck = Callable[[T, bool], str | None]

# Scoring and deal answers get one second attempt when the answer itself is
# unusable, because a rejected scorecard blocks the player. Never after a
# provider failure, and not when the first attempt was slow.
MAX_ATTEMPTS = 2
MAX_SECONDS_BEFORE_SECOND_ATTEMPT = 15.0

# Scores should repeat for the same conversation.
SCORING_TEMPERATURE = 0.0
# A complete scorecard used at most 848 tokens in the Phase 14 live check. When
# the model got stuck on blank lines, it ran to the limit. At 3,000 that took
# 23 seconds, too slow for a second attempt.
SCORING_MAX_TOKENS = 1500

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
        self,
        request: DealNegotiationRequest,
        *,
        model_alias: str | None = None,
        check: OutputCheck[DealNegotiationOutput] | None = None,
    ) -> DealNegotiationOutput:
        """The decision is only a proposal: pass `check` to hold it against the
        offers really made."""
        task_context = {"founder_offer": request.founder_offer} if request.founder_offer else None
        context = _build_context(
            request,
            PromptTask.DEAL_NEGOTIATION,
            task_context=task_context,
            deal_record=request.deal_record,
        )
        return await self._generate_and_parse(
            context, DealNegotiationOutput, model_alias, attempts=MAX_ATTEMPTS, check=check
        )

    async def generate_pitch_scoring(
        self,
        request: PitchScoringRequest,
        *,
        model_alias: str | None = None,
        check: OutputCheck[PitchScoringOutput] | None = None,
    ) -> PitchScoringOutput:
        """Returns the AI's per-dimension evaluation only — no overall/total
        score. Combining dimensions into a numeric total is ScoringEngine's
        job (app/scoring/engine.py), not this orchestrator's."""
        context = _build_context(request, PromptTask.PITCH_SCORING)
        return await self._generate_and_parse(
            context, PitchScoringOutput, model_alias, attempts=MAX_ATTEMPTS, check=check
        )

    async def generate_deal_scoring(
        self,
        request: DealScoringRequest,
        *,
        model_alias: str | None = None,
        check: OutputCheck[DealScoringOutput] | None = None,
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
        context = _build_context(
            request,
            PromptTask.DEAL_SCORING,
            task_context=task_context,
            deal_record=request.deal_record,
        )
        return await self._generate_and_parse(
            context, DealScoringOutput, model_alias, attempts=MAX_ATTEMPTS, check=check
        )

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
        self,
        context: PromptContext,
        output_schema: type[T],
        model_alias: str | None,
        *,
        attempts: int = 1,
        check: OutputCheck[T] | None = None,
    ) -> T:
        scoring = context.task in SCORING_DIMENSIONS
        model_request = build_model_request(
            build_prompt(context),
            json_schema=output_json_schema(context.task),
            temperature=SCORING_TEMPERATURE if scoring else None,
            max_tokens=SCORING_MAX_TOKENS if scoring else None,
        )
        client = self._router.get_client(model_alias)

        attempt_request = model_request
        for attempt in range(1, attempts + 1):
            response = await self._call(client, attempt_request, context.task)
            slow = (response.latency_ms or 0) > MAX_SECONDS_BEFORE_SECOND_ATTEMPT * 1000
            last = attempt == attempts or slow
            try:
                output = _parse_structured_output(response, output_schema, context.task)
                if check and (problem := check(output, last)):
                    raise AIOutputParseError(
                        f"The AI returned an invalid {context.task.value} answer: {problem}",
                        raw_output=response.content,
                    )
                return output
            except AIOutputParseError as exc:
                logger.warning(
                    "AI answer rejected task=%s attempt=%s reason=%s",
                    context.task.value,
                    attempt,
                    exc,
                )
                if last:
                    raise
                attempt_request = model_request.model_copy(
                    update={
                        "user_prompt": f"{model_request.user_prompt}\n\n=== CORRECTION ===\n"
                        f"{exc}. Write the complete answer again and fix this."
                    }
                )
        raise AssertionError("unreachable: the last attempt returns or raises")

    async def _call(
        self, client: ModelClient, request: ModelRequest, task: PromptTask
    ) -> ModelResponse:
        try:
            response = await client.generate(request)
        except ModelError as exc:
            logger.warning("AI call failed task=%s error=%s", task.value, type(exc).__name__)
            raise
        logger.info(
            "AI call task=%s provider=%s model=%s latency_ms=%s input_tokens=%s "
            "output_tokens=%s finish_reason=%s request_id=%s",
            task.value,
            response.provider,
            response.model,
            None if response.latency_ms is None else round(response.latency_ms),
            response.usage.input_tokens,
            response.usage.output_tokens,
            response.finish_reason,
            response.request_id,
        )
        return response


def _build_context(
    request: BaseGenerationRequest,
    task: PromptTask,
    *,
    task_context: dict[str, Any] | None = None,
    deal_record: str | None = None,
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
        deal_record=deal_record,
        number_checks=request.number_checks,
    )


def _reject_constant(name: str) -> NoReturn:
    """json.loads accepts NaN and Infinity, which aren't JSON or scores."""
    raise ValueError(f"{name} is not valid JSON")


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


def _describe_problem(error: Any) -> str:
    """Our own field names, error types and messages only: the values, and the
    keys inside `dimensions`, are the model's."""
    path = [str(error["loc"][0]) if error["loc"] else "answer"]
    if len(error["loc"]) > 2 and error["loc"][0] == "dimensions":
        path.append(str(error["loc"][2]))
    message = str(error["ctx"]["error"]) if error["type"] == "value_error" else error["type"]
    return f"{' '.join(path)} ({message})"


def _parse_structured_output(response: ModelResponse, schema: type[T], task: PromptTask) -> T:
    def invalid(reason: str) -> AIOutputParseError:
        return AIOutputParseError(
            f"The AI returned an invalid {task.value} answer: {reason}",
            raw_output=response.content,
        )

    try:
        data = json.loads(response.content, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as exc:
        cut_off = response.finish_reason == "length"
        raise invalid(
            "it was cut off before the end" if cut_off else "it is not valid JSON"
        ) from exc

    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        problems = {_describe_problem(error) for error in exc.errors()}
        raise invalid(", ".join(sorted(problems))) from exc
