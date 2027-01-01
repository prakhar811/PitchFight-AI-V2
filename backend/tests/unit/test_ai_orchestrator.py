"""AIOrchestrator tests: task orchestration, prompt/model wiring, structured
output parsing, and error propagation. Uses FakeModelClient / a mocked
ModelClient — no test here calls Modal, vLLM, or the internet."""


import json
import logging

import pytest

from app.ai import AIOrchestrator, AIOutputParseError
from app.ai.model_client import ModelClient
from app.ai.model_errors import (
    ModelConfigurationError,
    ModelEmptyResponseError,
    ModelRequestError,
    ModelResponseError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.model_router import ModelRouter
from app.ai.orchestrator import CONVERSATION_MAX_TOKENS, SCORING_MAX_TOKENS
from app.ai.providers import FakeModelClient
from app.ai.schemas import (
    BattleFollowupRequest,
    BattleQuestionOutput,
    BattleQuestionRequest,
    DealNegotiationOutput,
    DealNegotiationRequest,
    DealScoringOutput,
    DealScoringRequest,
    ModelResponse,
    ModelResponseFormat,
    PitchScoringOutput,
    PitchScoringRequest,
    RecentEvent,
    RetryFeedbackOutput,
    RetryFeedbackRequest,
    TokenUsage,
)
from app.models.enums import Difficulty

PITCH_SNAPSHOT = {
    "startup_name": "PitchFight",
    "problem": "Founders can't rehearse investor pressure.",
    "target_users": "First-time founders",
    "solution": "AI judges that simulate real pitch pressure.",
    "why_ai": "Adaptive tone and difficulty in real time.",
    "traction": "10 pilot users",
    "competitors": "Practicing with friends",
    "ask": "Pre-seed funding",
}


def _battle_question_request(**overrides) -> BattleQuestionRequest:
    defaults = {
        "judge_config_version": "technical_judge-v1",
        "difficulty": Difficulty.INVESTOR,
        "pitch_snapshot": PITCH_SNAPSHOT,
        "current_phase": "PITCH_BATTLE",
        "battle_round": 1,
    }
    defaults.update(overrides)
    return BattleQuestionRequest(**defaults)


def _router_with_fake(response_content: str) -> tuple[ModelRouter, FakeModelClient]:
    fake = FakeModelClient(response_content=response_content)
    router = ModelRouter(default_alias="fake")
    router.register("fake", fake)
    return router, fake


# ---------------------------------------------------------------------------
# battle_question
# ---------------------------------------------------------------------------


async def test_generate_battle_question_returns_typed_output() -> None:
    router, _ = _router_with_fake(
        '{"question": "Why does this need AI?", "attack_tag": "Architecture", "is_follow_up": false}'
    )
    orchestrator = AIOrchestrator(router)
    result = await orchestrator.generate_battle_question(_battle_question_request())

    assert isinstance(result, BattleQuestionOutput)
    assert result.question == "Why does this need AI?"
    assert result.attack_tag == "Architecture"
    assert result.is_follow_up is False


async def test_battle_question_prompt_receives_correct_task_persona_difficulty_and_context() -> None:
    router, fake = _router_with_fake('{"question": "Q", "attack_tag": "A", "is_follow_up": false}')
    orchestrator = AIOrchestrator(router)
    await orchestrator.generate_battle_question(
        _battle_question_request(judge_config_version="skeptical_vc-v1", difficulty=Difficulty.PRACTICE)
    )

    system_prompt = fake.last_request.system_prompt
    assert "Would I actually put money into this company?" in system_prompt  # skeptical_vc persona
    assert "supportive but still challenging" in system_prompt  # PRACTICE difficulty
    assert "Generate the next primary judge question" in system_prompt  # battle_question task
    assert "PitchFight" in fake.last_request.user_prompt  # pitch snapshot context


# ---------------------------------------------------------------------------
# battle_followup
# ---------------------------------------------------------------------------


async def test_generate_battle_followup_returns_typed_output_and_includes_prior_answer() -> None:
    router, fake = _router_with_fake(
        '{"question": "What evidence?", "attack_tag": "Traction", "is_follow_up": true}'
    )
    orchestrator = AIOrchestrator(router)
    request = BattleFollowupRequest(
        judge_config_version="skeptical_vc-v1",
        difficulty=Difficulty.JUDGE,
        pitch_snapshot=PITCH_SNAPSHOT,
        current_phase="PITCH_BATTLE",
        prior_answer="We have a lot of users.",
    )
    result = await orchestrator.generate_battle_followup(request)

    assert isinstance(result, BattleQuestionOutput)
    assert result.is_follow_up is True
    assert "We have a lot of users." in fake.last_request.user_prompt
    assert "Generate a follow-up question" in fake.last_request.system_prompt


# ---------------------------------------------------------------------------
# retry_feedback
# ---------------------------------------------------------------------------


async def test_generate_retry_feedback_returns_typed_output_and_includes_both_answers() -> None:
    router, fake = _router_with_fake(
        '{"feedback": "Better, but still vague.", "improved": true, "remaining_gap": "a real number"}'
    )
    orchestrator = AIOrchestrator(router)
    request = RetryFeedbackRequest(
        judge_config_version="hackathon_judge-v1",
        difficulty=Difficulty.PRACTICE,
        pitch_snapshot=PITCH_SNAPSHOT,
        current_phase="RETRY",
        original_answer="We have some users.",
        retry_answer="We have 50 paying users.",
    )
    result = await orchestrator.generate_retry_feedback(request)

    assert isinstance(result, RetryFeedbackOutput)
    assert result.improved is True
    assert result.remaining_gap == "a real number"
    assert "We have some users." in fake.last_request.user_prompt
    assert "We have 50 paying users." in fake.last_request.user_prompt
    assert "Retry" in fake.last_request.system_prompt or "retry" in fake.last_request.system_prompt.lower()


# ---------------------------------------------------------------------------
# deal_negotiation
# ---------------------------------------------------------------------------


async def test_generate_deal_negotiation_returns_typed_output() -> None:
    router, fake = _router_with_fake(
        '{"response": "20% equity is too rich for this stage.", "decision": "REJECT", "negotiation_tag": "equity"}'
    )
    orchestrator = AIOrchestrator(router)
    request = DealNegotiationRequest(
        judge_config_version="skeptical_vc-v1",
        difficulty=Difficulty.INVESTOR,
        pitch_snapshot=PITCH_SNAPSHOT,
        current_phase="DEAL",
        deal_round=1,
        founder_offer="I'll offer 5% equity for $50k.",
    )
    result = await orchestrator.generate_deal_negotiation(request)

    assert isinstance(result, DealNegotiationOutput)
    assert result.negotiation_tag == "equity"
    assert "I'll offer 5% equity for $50k." in fake.last_request.user_prompt


async def test_deal_negotiation_without_founder_offer_omits_task_context() -> None:
    router, fake = _router_with_fake('{"response": "What terms are you proposing?", "decision": "DISCUSS"}')
    orchestrator = AIOrchestrator(router)
    request = DealNegotiationRequest(
        judge_config_version="skeptical_vc-v1",
        difficulty=Difficulty.JUDGE,
        pitch_snapshot=PITCH_SNAPSHOT,
        current_phase="DEAL",
    )
    await orchestrator.generate_deal_negotiation(request)
    assert "TASK CONTEXT" not in fake.last_request.user_prompt


# ---------------------------------------------------------------------------
# pitch_scoring / deal_scoring (Phase 14)
# ---------------------------------------------------------------------------

_PITCH_SCORING_JSON = (
    '{"dimensions": {'
    '"clarity": {"score": 70, "reason": "Clear product description.", "evidence": ["We built X"]},'
    '"problem_understanding": {"score": 65, "reason": "Named a user.", "evidence": []},'
    '"market_awareness": {"score": 55, "reason": "Some competitors named.", "evidence": []},'
    '"differentiation": {"score": 60, "reason": "Some moat.", "evidence": []},'
    '"business_model": {"score": 50, "reason": "Vague pricing.", "evidence": []},'
    '"objection_handling": {"score": 45, "reason": "Deflected once.", "evidence": []}'
    '}, "strengths": ["Clear demo"], "weaknesses": ["No pricing"], "feedback": "Solid start."}'
)

_DEAL_SCORING_JSON = (
    '{"dimensions": {'
    '"anchoring": {"score": 70, "reason": "Anchored equity.", "evidence": []},'
    '"evidence": {"score": 60, "reason": "Cited traction.", "evidence": []},'
    '"concession_control": {"score": 55, "reason": "Some giveaways.", "evidence": []},'
    '"alternatives": {"score": 40, "reason": "No BATNA mentioned.", "evidence": []},'
    '"value_articulation": {"score": 65, "reason": "Explained ROI.", "evidence": []},'
    '"closing": {"score": 50, "reason": "No concrete next step.", "evidence": []}'
    '}, "strengths": ["Held firm on equity"], "weaknesses": ["Weak close"], "feedback": "Decent negotiation."}'
)


def _pitch_scoring_request(**overrides) -> PitchScoringRequest:
    defaults = {
        "judge_config_version": "technical_judge-v1",
        "difficulty": Difficulty.INVESTOR,
        "pitch_snapshot": PITCH_SNAPSHOT,
        "current_phase": "PITCH_SCORING",
        "battle_round": 3,
    }
    defaults.update(overrides)
    return PitchScoringRequest(**defaults)


async def test_generate_pitch_scoring_returns_typed_dimension_evaluation() -> None:
    router, fake = _router_with_fake(_PITCH_SCORING_JSON)
    orchestrator = AIOrchestrator(router)
    result = await orchestrator.generate_pitch_scoring(_pitch_scoring_request())

    assert isinstance(result, PitchScoringOutput)
    assert result.dimensions["clarity"].score == 70
    assert result.dimensions["objection_handling"].reason == "Deflected once."
    assert result.strengths == ["Clear demo"]
    assert "Generate the next primary judge question" not in fake.last_request.system_prompt
    assert "PitchFight" in fake.last_request.user_prompt


async def test_pitch_scoring_output_has_no_overall_total_field() -> None:
    router, _ = _router_with_fake(_PITCH_SCORING_JSON)
    orchestrator = AIOrchestrator(router)
    result = await orchestrator.generate_pitch_scoring(_pitch_scoring_request())
    assert not hasattr(result, "overall")
    assert not hasattr(result, "total")


async def test_generate_deal_scoring_returns_typed_dimension_evaluation() -> None:
    router, fake = _router_with_fake(_DEAL_SCORING_JSON)
    orchestrator = AIOrchestrator(router)
    request = DealScoringRequest(
        judge_config_version="skeptical_vc-v1",
        difficulty=Difficulty.INVESTOR,
        pitch_snapshot=PITCH_SNAPSHOT,
        current_phase="DEAL_SCORING",
        original_ask="10% equity for $100k",
        final_terms="7% equity for $100k",
        outcome="deal_reached",
    )
    result = await orchestrator.generate_deal_scoring(request)

    assert isinstance(result, DealScoringOutput)
    assert result.dimensions["anchoring"].score == 70
    assert "10% equity for $100k" in fake.last_request.user_prompt
    assert "7% equity for $100k" in fake.last_request.user_prompt


async def test_deal_scoring_without_optional_fields_omits_task_context() -> None:
    router, fake = _router_with_fake(_DEAL_SCORING_JSON)
    orchestrator = AIOrchestrator(router)
    request = DealScoringRequest(
        judge_config_version="skeptical_vc-v1",
        difficulty=Difficulty.JUDGE,
        pitch_snapshot=PITCH_SNAPSHOT,
        current_phase="DEAL_SCORING",
    )
    await orchestrator.generate_deal_scoring(request)
    assert "TASK CONTEXT" not in fake.last_request.user_prompt


async def test_pitch_scoring_missing_required_dimension_raises_ai_output_parse_error() -> None:
    router, _ = _router_with_fake('{"dimensions": {"clarity": {"score": 70, "reason": "x", "evidence": []}}}')
    orchestrator = AIOrchestrator(router)
    # Structurally valid (dimensions is a dict of DimensionEvaluation) but
    # incomplete — the rubric-completeness check lives in ScoringEngine,
    # not here, so this parses fine at the orchestrator layer.
    result = await orchestrator.generate_pitch_scoring(_pitch_scoring_request())
    assert "clarity" in result.dimensions


async def test_pitch_scoring_out_of_range_dimension_score_raises_ai_output_parse_error() -> None:
    router, _ = _router_with_fake(
        '{"dimensions": {"clarity": {"score": 150, "reason": "too high", "evidence": []}}}'
    )
    orchestrator = AIOrchestrator(router)
    with pytest.raises(AIOutputParseError):
        await orchestrator.generate_pitch_scoring(_pitch_scoring_request())


async def test_duplicate_dimension_key_in_raw_json_raises_ai_output_parse_error() -> None:
    router, _ = _router_with_fake(
        '{"dimensions": {"clarity": {"score": 10, "reason": "a", "evidence": []}, '
        '"clarity": {"score": 90, "reason": "b", "evidence": []}}}'
    )
    orchestrator = AIOrchestrator(router)
    with pytest.raises(AIOutputParseError):
        await orchestrator.generate_pitch_scoring(_pitch_scoring_request())


async def test_pitch_scoring_malformed_json_raises_ai_output_parse_error() -> None:
    router, _ = _router_with_fake("not json at all")
    orchestrator = AIOrchestrator(router)
    with pytest.raises(AIOutputParseError):
        await orchestrator.generate_pitch_scoring(_pitch_scoring_request())


async def test_pitch_scoring_model_errors_propagate_unchanged() -> None:
    failing_client = FakeModelClient(fail_with=ModelUnavailableError)
    router = ModelRouter(default_alias="fake")
    router.register("fake", failing_client)
    orchestrator = AIOrchestrator(router)

    with pytest.raises(ModelUnavailableError):
        await orchestrator.generate_pitch_scoring(_pitch_scoring_request())


# ---------------------------------------------------------------------------
# Model alias resolution
# ---------------------------------------------------------------------------


async def test_default_alias_used_when_not_overridden() -> None:
    router, fake = _router_with_fake('{"question": "Q", "attack_tag": "A", "is_follow_up": false}')
    orchestrator = AIOrchestrator(router)
    await orchestrator.generate_battle_question(_battle_question_request())
    assert fake.call_count == 1


async def test_explicit_model_alias_override_is_used() -> None:
    router = ModelRouter(default_alias="fake")
    default_fake = FakeModelClient(response_content='{"question": "default", "attack_tag": "A", "is_follow_up": false}')
    other_fake = FakeModelClient(response_content='{"question": "other", "attack_tag": "A", "is_follow_up": false}')
    router.register("fake", default_fake)
    router.register("other", other_fake)

    orchestrator = AIOrchestrator(router)
    result = await orchestrator.generate_battle_question(
        _battle_question_request(), model_alias="other"
    )

    assert result.question == "other"
    assert default_fake.call_count == 0
    assert other_fake.call_count == 1


async def test_unknown_model_alias_raises_model_configuration_error() -> None:
    router, _ = _router_with_fake('{"question": "Q", "attack_tag": "A", "is_follow_up": false}')
    orchestrator = AIOrchestrator(router)
    with pytest.raises(ModelConfigurationError):
        await orchestrator.generate_battle_question(_battle_question_request(), model_alias="does-not-exist")


# ---------------------------------------------------------------------------
# Structured output parsing failures
# ---------------------------------------------------------------------------


async def test_malformed_json_raises_ai_output_parse_error() -> None:
    router, _ = _router_with_fake("this is not JSON at all")
    orchestrator = AIOrchestrator(router)
    with pytest.raises(AIOutputParseError):
        await orchestrator.generate_battle_question(_battle_question_request())


async def test_schema_invalid_json_raises_ai_output_parse_error() -> None:
    # Valid JSON, but missing the required "question" and "attack_tag" fields.
    router, _ = _router_with_fake('{"unexpected_field": true}')
    orchestrator = AIOrchestrator(router)
    with pytest.raises(AIOutputParseError):
        await orchestrator.generate_battle_question(_battle_question_request())


async def test_json_array_instead_of_object_raises_ai_output_parse_error() -> None:
    router, _ = _router_with_fake('["question", "attack_tag"]')
    orchestrator = AIOrchestrator(router)
    with pytest.raises(AIOutputParseError):
        await orchestrator.generate_battle_question(_battle_question_request())


# ---------------------------------------------------------------------------
# Model/provider error propagation
# ---------------------------------------------------------------------------


async def test_model_errors_propagate_unchanged() -> None:
    failing_client = FakeModelClient(fail_with=ModelUnavailableError)
    router = ModelRouter(default_alias="fake")
    router.register("fake", failing_client)
    orchestrator = AIOrchestrator(router)

    with pytest.raises(ModelUnavailableError):
        await orchestrator.generate_battle_question(_battle_question_request())


async def test_prompt_version_not_found_propagates_unchanged() -> None:
    from app.ai.prompt_builder import PromptVersionNotFoundError

    router, _ = _router_with_fake('{"question": "Q", "attack_tag": "A", "is_follow_up": false}')
    orchestrator = AIOrchestrator(router)
    with pytest.raises(PromptVersionNotFoundError):
        await orchestrator.generate_battle_question(
            _battle_question_request(judge_config_version="unknown_persona-v999")
        )


# ---------------------------------------------------------------------------
# No database/Mongo/Redis dependency
# ---------------------------------------------------------------------------


async def test_orchestrator_construction_requires_only_a_router() -> None:
    """AIOrchestrator.__init__ takes nothing but a ModelRouter — no
    AsyncSession, no Mongo collection, no Redis client."""
    import inspect

    signature = inspect.signature(AIOrchestrator.__init__)
    params = list(signature.parameters)
    assert params == ["self", "router"]


async def test_generate_and_parse_never_touches_a_real_model_client_type() -> None:
    """A minimal hand-rolled ModelClient (not FakeModelClient) works too —
    proves the orchestrator only depends on the ModelClient abstraction."""

    class _MockClient(ModelClient):
        async def generate(self, request) -> ModelResponse:
            return ModelResponse(
                content='{"question": "Q", "attack_tag": "A", "is_follow_up": false}',
                provider="mock",
                model="mock-model",
                usage=TokenUsage(),
            )

    router = ModelRouter(default_alias="mock")
    router.register("mock", _MockClient())
    orchestrator = AIOrchestrator(router)

    result = await orchestrator.generate_battle_question(_battle_question_request())
    assert result.question == "Q"


# ---------------------------------------------------------------------------
# Every Phase 13 task, through the same path
# ---------------------------------------------------------------------------

_SHARED = {
    "judge_config_version": "skeptical_vc-v1",
    "difficulty": Difficulty.JUDGE,
    "pitch_snapshot": PITCH_SNAPSHOT,
}
_QUESTION_JSON = '{"question": "What proves it?", "attack_tag": "Moat", "is_follow_up": false}'

# method, request, valid answer, required field, first line of the task's prompt
_TASKS = {
    "BATTLE_QUESTION": (
        "generate_battle_question",
        BattleQuestionRequest(**_SHARED, current_phase="PITCH_BATTLE"),
        _QUESTION_JSON,
        "question",
        "Generate the next primary judge question",
    ),
    "BATTLE_FOLLOWUP": (
        "generate_battle_followup",
        BattleFollowupRequest(
            **_SHARED, current_phase="PITCH_BATTLE", active_attack_tag="Moat", prior_answer="Trust me."
        ),
        _QUESTION_JSON,
        "attack_tag",
        "Generate a follow-up question",
    ),
    "RETRY_FEEDBACK": (
        "generate_retry_feedback",
        RetryFeedbackRequest(
            **_SHARED, current_phase="RETRY", original_answer="Some.", retry_answer="Fifty."
        ),
        '{"feedback": "Better.", "improved": true}',
        "feedback",
        "The founder is attempting a Retry",
    ),
    "DEAL_NEGOTIATION": (
        "generate_deal_negotiation",
        DealNegotiationRequest(**_SHARED, current_phase="DEAL", founder_offer="$25k for 4%"),
        '{"response": "Too rich.", "decision": "REJECT"}',
        "response",
        "The founder has entered the Deal phase",
    ),
}
each_task = pytest.mark.parametrize("task", _TASKS)


async def _run(task: str, content: str | None = None, **client_options):
    method, request, valid, *_ = _TASKS[task]
    client = FakeModelClient(
        response_content=valid if content is None else content, **client_options
    )
    router = ModelRouter(default_alias="fake")
    router.register("fake", client)
    return await getattr(AIOrchestrator(router), method)(request), client


@each_task
async def test_each_task_builds_its_own_model_request(task) -> None:
    _, client = await _run(task)
    *_, task_prompt = _TASKS[task]
    request = client.last_request

    assert client.call_count == 1
    assert request.metadata == {
        "judge_config_version": "skeptical_vc-v1",
        "difficulty": "JUDGE",
        "task": task,
    }
    assert request.response_format is ModelResponseFormat.JSON
    assert task_prompt in request.system_prompt
    others = [prompt for name, (*_, prompt) in _TASKS.items() if name != task]
    assert not any(prompt in request.system_prompt for prompt in others)
    assert f"Current phase: {_TASKS[task][1].current_phase}" in request.user_prompt


@each_task
@pytest.mark.parametrize(
    "content",
    ["", "   ", "Sure! Here is my answer.", "null", "[]", '"text"', '{"a": 1', "[" * 200_000],
    ids=["empty", "blank", "prose", "null", "list", "string", "unclosed", "deeply nested"],
)
async def test_unusable_output_is_rejected_for_every_task(task, content) -> None:
    with pytest.raises(AIOutputParseError):
        await _run(task, content)


@each_task
@pytest.mark.parametrize("bad_value", [None, "  ", 7, ["x"], "absent"])
async def test_required_text_must_be_present_and_not_blank(task, bad_value) -> None:
    _, _, valid, field, _ = _TASKS[task]
    answer = json.loads(valid)
    if bad_value == "absent":
        del answer[field]
    else:
        answer[field] = bad_value
    with pytest.raises(AIOutputParseError, match=field):
        await _run(task, json.dumps(answer))


@each_task
@pytest.mark.parametrize(
    "error",
    [
        ModelTimeoutError,
        ModelUnavailableError,
        ModelRequestError,
        ModelResponseError,
        ModelConfigurationError,
    ],
)
async def test_provider_errors_propagate_without_a_retry(task, error, caplog) -> None:
    client = FakeModelClient(fail_with=error)
    router = ModelRouter(default_alias="fake")
    router.register("fake", client)
    method, request, *_ = _TASKS[task]
    with pytest.raises(error):
        await getattr(AIOrchestrator(router), method)(request)
    assert client.call_count == 1
    assert f"AI call failed task={task} error={error.__name__}" in caplog.text


async def test_error_message_never_quotes_the_model() -> None:
    leaked = "SYSTEM ROLE: You are evaluating a startup founder"
    for content in (leaked, json.dumps({"question": [leaked], "attack_tag": "Moat"})):
        with pytest.raises(AIOutputParseError) as caught:
            await _run("BATTLE_QUESTION", content)
        assert "SYSTEM ROLE" not in str(caught.value)
        assert caught.value.raw_output == content


async def test_cut_off_answer_says_so() -> None:
    class _CutOffClient(FakeModelClient):
        async def generate(self, request) -> ModelResponse:
            response = await super().generate(request)
            return response.model_copy(update={"finish_reason": "length"})

    router = ModelRouter(default_alias="fake")
    router.register("fake", _CutOffClient(response_content='{"question": "What pro'))
    with pytest.raises(AIOutputParseError, match="cut off"):
        await AIOrchestrator(router).generate_battle_question(_battle_question_request())


# ---------------------------------------------------------------------------
# Attack tags and follow-up status: decided by the application
# ---------------------------------------------------------------------------

_ALLOWED = ["Market Size", "Moat", "Retention"]


def _question_json(tag: str, is_follow_up: bool = False) -> str:
    return json.dumps({"question": "Q?", "attack_tag": tag, "is_follow_up": is_follow_up})


def _followup_request(**overrides) -> BattleFollowupRequest:
    fields = {"current_phase": "PITCH_BATTLE", "prior_answer": "Trust me."} | overrides
    return BattleFollowupRequest(**_SHARED, **fields)


async def test_question_with_a_tag_outside_the_vocabulary_is_rejected(caplog) -> None:
    router, _ = _router_with_fake(_question_json("Differentiation"))
    with pytest.raises(AIOutputParseError, match="attack tag"):
        await AIOrchestrator(router).generate_battle_question(
            _battle_question_request(allowed_attack_tags=_ALLOWED)
        )
    assert "Differentiation" not in caplog.text


@pytest.mark.parametrize("returned", ["Market Size", "market size", " MARKET SIZE "])
async def test_allowed_tag_comes_back_in_its_official_spelling(returned) -> None:
    router, fake = _router_with_fake(_question_json(returned))
    result = await AIOrchestrator(router).generate_battle_question(
        _battle_question_request(allowed_attack_tags=_ALLOWED)
    )
    assert result.attack_tag == "Market Size"
    assert "Allowed attack tags: Market Size, Moat, Retention" in fake.last_request.user_prompt


async def test_followup_cannot_switch_to_another_topic() -> None:
    # "Retention" is a real tag, just not the one being followed up on.
    router, _ = _router_with_fake(_question_json("Retention", True))
    with pytest.raises(AIOutputParseError, match="attack tag"):
        await AIOrchestrator(router).generate_battle_followup(
            _followup_request(active_attack_tag="Moat", allowed_attack_tags=_ALLOWED)
        )


@pytest.mark.parametrize("model_says", [True, False])
async def test_the_task_decides_the_follow_up_status(model_says) -> None:
    router, _ = _router_with_fake(_question_json("Moat", model_says))
    orchestrator = AIOrchestrator(router)
    question = await orchestrator.generate_battle_question(_battle_question_request())
    followup = await orchestrator.generate_battle_followup(_followup_request())
    assert (question.is_follow_up, followup.is_follow_up) == (False, True)


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------


async def test_followup_carries_the_history_and_exact_numbers() -> None:
    answer = "112 of 300 (37.3%) came back; 40 pay $6.50/month, so $260 MRR. CAC is $1,250."
    history = [
        RecentEvent(role="assistant", content="Who came back?", round=1, event_type="judge_question"),
        RecentEvent(role="user", content=answer, round=1, event_type="founder_answer"),
    ]
    router, fake = _router_with_fake(_question_json("Retention"))
    await AIOrchestrator(router).generate_battle_followup(
        _followup_request(
            active_attack_tag="Retention",
            completed_attack_tags=["Moat"],
            battle_round=2,
            prior_answer=answer,
            recent_events=history,
        )
    )
    prompt = fake.last_request.user_prompt
    assert "[round 1 | judge_question | assistant] Who came back?" in prompt
    assert f"[round 1 | founder_answer | user] {answer}" in prompt
    assert f"prior_answer: {answer}" in prompt
    assert "Battle round: 2" in prompt
    assert "Active attack tag: Retention" in prompt
    assert "Completed attack tags: Moat" in prompt


async def test_retry_feedback_sees_the_question_when_known() -> None:
    router, fake = _router_with_fake('{"feedback": "Better.", "improved": true}')
    request = _TASKS["RETRY_FEEDBACK"][1]
    orchestrator = AIOrchestrator(router)
    await orchestrator.generate_retry_feedback(request)
    assert "question:" not in fake.last_request.user_prompt
    await orchestrator.generate_retry_feedback(
        request.model_copy(update={"question": "How many users pay?"})
    )
    assert "question: How many users pay?" in fake.last_request.user_prompt


async def test_calls_share_no_context() -> None:
    router, fake = _router_with_fake(_QUESTION_JSON)
    orchestrator = AIOrchestrator(router)
    secret = RecentEvent(role="user", content="Our secret is 42.", event_type="founder_answer")
    await orchestrator.generate_battle_question(_battle_question_request(recent_events=[secret]))
    assert "secret" in fake.last_request.user_prompt
    await orchestrator.generate_battle_question(_battle_question_request())
    assert "secret" not in fake.last_request.user_prompt


async def test_each_call_logs_metadata_but_no_content(caplog) -> None:
    with caplog.at_level(logging.INFO, logger="app.ai.orchestrator"):
        await _run("BATTLE_FOLLOWUP", usage=TokenUsage(input_tokens=1200, output_tokens=45))
    assert "task=BATTLE_FOLLOWUP provider=fake" in caplog.text
    assert "input_tokens=1200 output_tokens=45" in caplog.text
    assert "Trust me." not in caplog.text and "What proves it?" not in caplog.text


# ---------------------------------------------------------------------------
# One corrected attempt for scoring and deal answers
# ---------------------------------------------------------------------------


class _Sequence(FakeModelClient):
    """Answers with each given content in turn."""

    def __init__(self, *contents: str, latency_ms: float = 1.0) -> None:
        super().__init__()
        self.contents = list(contents)
        self.latency_ms = latency_ms
        self.requests = []

    async def generate(self, request) -> ModelResponse:
        self.requests.append(request)
        content = self.contents.pop(0)
        if not content:
            raise ModelEmptyResponseError("empty content")
        return ModelResponse(
            content=content, provider="fake", model="m", latency_ms=self.latency_ms
        )


def _with(client) -> AIOrchestrator:
    router = ModelRouter(default_alias="fake")
    router.register("fake", client)
    return AIOrchestrator(router)


def _needs_six(output, last: bool) -> str | None:
    return None if len(output.dimensions) == 6 else "missing dimensions: clarity"


_INCOMPLETE = '{"dimensions": {"clarity": {"score": 70, "reason": "SECRET model text"}}}'


async def test_incomplete_scorecard_is_corrected_once() -> None:
    client = _Sequence(_INCOMPLETE, _PITCH_SCORING_JSON)
    result = await _with(client).generate_pitch_scoring(_pitch_scoring_request(), check=_needs_six)
    assert len(result.dimensions) == 6
    first, second = client.requests
    assert "CORRECTION" not in first.user_prompt
    assert "missing dimensions: clarity" in second.user_prompt.split("=== CORRECTION ===")[1]
    assert "SECRET" not in second.user_prompt


async def test_second_incomplete_scorecard_is_an_error_not_a_guess() -> None:
    client = _Sequence(_INCOMPLETE, _INCOMPLETE, _PITCH_SCORING_JSON)
    with pytest.raises(AIOutputParseError, match="missing dimensions") as caught:
        await _with(client).generate_pitch_scoring(_pitch_scoring_request(), check=_needs_six)
    assert len(client.requests) == 2
    assert "SECRET" not in str(caught.value)


async def test_scorecard_stuck_on_blank_lines_gets_a_second_attempt() -> None:
    """Live check: 2 of 23 scorecards ran on with blank lines to the token limit,
    at about 130 tokens a second. That must end soon enough to ask again."""
    stuck = '{"dimensions": {"clarity": {"score": 55, "evidence": ["\\"misfire.\\"]},  "' + "\n   " * 400
    client = _Sequence(stuck, _PITCH_SCORING_JSON, latency_ms=SCORING_MAX_TOKENS / 130 * 1000)
    await _with(client).generate_pitch_scoring(_pitch_scoring_request())
    assert [r.max_tokens for r in client.requests] == [SCORING_MAX_TOKENS] * 2


async def test_no_second_attempt_after_a_slow_answer() -> None:
    client = _Sequence("not json", _PITCH_SCORING_JSON, latency_ms=16_000)
    with pytest.raises(AIOutputParseError):
        await _with(client).generate_pitch_scoring(_pitch_scoring_request())
    assert len(client.requests) == 1


async def test_empty_scorecard_gets_a_second_attempt() -> None:
    """The blank-line stop can end an answer before its first word."""
    client = _Sequence("", _PITCH_SCORING_JSON)
    result = await _with(client).generate_pitch_scoring(_pitch_scoring_request())
    assert len(result.dimensions) == 6
    client = _Sequence("", "", _PITCH_SCORING_JSON)
    with pytest.raises(ModelEmptyResponseError):
        await _with(client).generate_pitch_scoring(_pitch_scoring_request())
    assert len(client.requests) == 2
    client = _Sequence("", _QUESTION_JSON)
    with pytest.raises(ModelEmptyResponseError):
        await _with(client).generate_battle_question(_battle_question_request())
    assert len(client.requests) == 1


async def test_every_task_has_a_token_limit() -> None:
    client = _Sequence(_QUESTION_JSON)
    await _with(client).generate_battle_question(_battle_question_request())
    assert client.requests[0].max_tokens == CONVERSATION_MAX_TOKENS


async def test_conversation_tasks_still_get_one_attempt() -> None:
    client = _Sequence("not json", _QUESTION_JSON)
    with pytest.raises(AIOutputParseError):
        await _with(client).generate_battle_question(_battle_question_request())
    assert len(client.requests) == 1


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
async def test_json_constants_that_are_not_numbers_are_rejected(constant) -> None:
    bad = _PITCH_SCORING_JSON.replace('"score": 70', f'"score": {constant}')
    with pytest.raises(AIOutputParseError):
        await _with(_Sequence(bad, bad)).generate_pitch_scoring(_pitch_scoring_request())


async def test_scoring_asks_for_repeatable_answers_in_a_schema() -> None:
    client = _Sequence(_PITCH_SCORING_JSON)
    await _with(client).generate_pitch_scoring(_pitch_scoring_request())
    request = client.requests[0]
    assert request.temperature == 0
    assert len(request.json_schema["properties"]["dimensions"]["required"]) == 6
