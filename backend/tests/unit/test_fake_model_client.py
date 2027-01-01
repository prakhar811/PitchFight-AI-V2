"""FakeModelClient tests: deterministic response, recorded request/call
count, and simulated failure modes. No network, no GPU."""

import inspect

import pytest

from app.ai.model_client import ModelClient
from app.ai.model_errors import ModelTimeoutError, ModelUnavailableError
from app.ai.providers import FakeModelClient
from app.ai.schemas import (
    BattleQuestionOutput,
    ChecklistOutput,
    DealNegotiationOutput,
    DealReplyOutput,
    DealScoringOutput,
    ModelRequest,
    PitchScoringOutput,
    PromptTask,
    RetryFeedbackOutput,
    TokenUsage,
)
from app.scoring.engine import ScoringEngine


def _request(**overrides) -> ModelRequest:
    defaults = {"system_prompt": "sys", "user_prompt": "usr"}
    defaults.update(overrides)
    return ModelRequest(**defaults)


def test_fake_client_implements_model_client() -> None:
    assert isinstance(FakeModelClient(), ModelClient)


def test_generate_is_a_coroutine_function() -> None:
    assert inspect.iscoroutinefunction(FakeModelClient().generate)


async def test_generate_returns_configured_content() -> None:
    client = FakeModelClient(response_content='{"question": "Why now?"}')
    response = await client.generate(_request())
    assert response.content == '{"question": "Why now?"}'


async def test_generate_receives_the_exact_request() -> None:
    client = FakeModelClient()
    request = _request(system_prompt="SYSTEM", user_prompt="USER")
    await client.generate(request)
    assert client.last_request is request


async def test_response_has_provider_and_model_identity() -> None:
    client = FakeModelClient(provider="fake", model="fake-model-v1")
    response = await client.generate(_request())
    assert response.provider == "fake"
    assert response.model == "fake-model-v1"


async def test_configured_usage_round_trips() -> None:
    usage = TokenUsage(input_tokens=10, output_tokens=5, total_tokens=15)
    client = FakeModelClient(usage=usage)
    response = await client.generate(_request())
    assert response.usage == usage


async def test_call_count_increments_per_call() -> None:
    client = FakeModelClient()
    await client.generate(_request())
    await client.generate(_request())
    assert client.call_count == 2


async def test_default_usage_is_all_none() -> None:
    client = FakeModelClient()
    response = await client.generate(_request())
    assert response.usage == TokenUsage()


async def test_response_includes_latency_and_request_id() -> None:
    client = FakeModelClient()
    response = await client.generate(_request())
    assert response.latency_ms is not None
    assert response.latency_ms >= 0
    assert response.request_id


# ---------------------------------------------------------------------------
# Simulated failure modes
# ---------------------------------------------------------------------------


async def test_simulated_timeout_failure() -> None:
    client = FakeModelClient(fail_with=ModelTimeoutError)
    with pytest.raises(ModelTimeoutError):
        await client.generate(_request())


async def test_simulated_unavailable_failure() -> None:
    client = FakeModelClient(fail_with=ModelUnavailableError)
    with pytest.raises(ModelUnavailableError):
        await client.generate(_request())


async def test_simulated_failure_still_records_the_request() -> None:
    client = FakeModelClient(fail_with=ModelUnavailableError)
    request = _request()
    with pytest.raises(ModelUnavailableError):
        await client.generate(request)
    assert client.last_request is request
    assert client.call_count == 1


# ---------------------------------------------------------------------------
# Default answers — what MODEL_DEFAULT_ALIAS=fake serves in local development
# ---------------------------------------------------------------------------

_OUTPUT_SCHEMAS = {
    PromptTask.BATTLE_QUESTION: BattleQuestionOutput,
    PromptTask.BATTLE_FOLLOWUP: BattleQuestionOutput,
    PromptTask.RETRY_FEEDBACK: RetryFeedbackOutput,
    PromptTask.DEAL_NEGOTIATION: DealNegotiationOutput,
    PromptTask.PITCH_SCORING: PitchScoringOutput,
    PromptTask.DEAL_SCORING: DealScoringOutput,
    PromptTask.DEAL_REPLY: DealReplyOutput,
    PromptTask.PITCH_CHECKLIST: ChecklistOutput,
    PromptTask.DEAL_CHECKLIST: ChecklistOutput,
}


async def _default_answer(task: PromptTask, user_prompt: str = "usr"):
    request = _request(user_prompt=user_prompt, metadata={"task": task.value})
    response = await FakeModelClient().generate(request)
    return _OUTPUT_SCHEMAS[task].model_validate_json(response.content, strict=True)


@pytest.mark.parametrize("task", PromptTask)
async def test_default_answer_matches_the_schema_of_every_task(task) -> None:
    await _default_answer(task)


async def test_default_scores_satisfy_the_scoring_rubrics() -> None:
    ScoringEngine.score_pitch(await _default_answer(PromptTask.PITCH_SCORING))
    ScoringEngine.score_deal(await _default_answer(PromptTask.DEAL_SCORING))


async def test_battle_answers_use_the_requested_attack_tag() -> None:
    prompt = "Battle round: 2\nActive attack tag: Revenue Logic\nCompleted attack tags: (none)"
    question = await _default_answer(PromptTask.BATTLE_QUESTION, prompt)
    followup = await _default_answer(PromptTask.BATTLE_FOLLOWUP, prompt)
    assert (question.attack_tag, question.is_follow_up) == ("Revenue Logic", False)
    assert (followup.attack_tag, followup.is_follow_up) == ("Revenue Logic", True)


async def test_battle_answer_without_an_active_tag_still_has_one() -> None:
    answer = await _default_answer(PromptTask.BATTLE_QUESTION, "Active attack tag: (none)")
    assert answer.attack_tag == "General Pressure"
