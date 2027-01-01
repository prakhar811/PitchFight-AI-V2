"""FakeModelClient — deterministic in-process ModelClient.

No GPU, no network, no external credentials. By default it answers each
PitchFight AI task with fixed, schema-valid content, so the whole simulation
(battle, retry, deal, scoring) can be played locally with
MODEL_DEFAULT_ALIAS=fake. Tests can set one exact response instead.
"""

import asyncio
import json
import re
import time
import uuid
from typing import Any

from app.ai.checklists import CHECKLISTS
from app.ai.model_client import ModelClient
from app.ai.schemas import ModelRequest, ModelResponse, PromptTask, TokenUsage

DEFAULT_PROVIDER = "fake"
DEFAULT_MODEL = "fake-model-v1"

# PromptBuilder renders the focus area to ask about as this line.
_ACTIVE_TAG_LINE = re.compile(r"^Active attack tag: (?!\(none\))(.+)$", re.MULTILINE)


_PITCH_LINE = re.compile(r"^(?:Problem|Solution|Traction|Ask): (?!\(not provided\))(.+)$", re.MULTILINE)
_FOUNDER_LINE = re.compile(r"^\[.*\| user\] (.+)$", re.MULTILINE)
# Lines of app/services/deal_record.py's DealRecord.render().
_TERMS = r": \D{1,2}([\d,.]+) for ([\d.]+)%"


def _dimensions(prompt: str, **scores: int) -> dict[str, Any]:
    # A real quote, because the app drops any other.
    said = _FOUNDER_LINE.findall(prompt) or _PITCH_LINE.findall(prompt)
    evidence = [said[0].strip()] if said else []
    return {
        name: {"score": score, "reason": "Fake score for local development.", "evidence": evidence}
        for name, score in scores.items()
    }


def _negotiate(prompt: str) -> dict[str, Any]:
    """Accept what is settled, hold an earlier offer, else ask for two points
    more than the founder offers."""

    def terms(label: str) -> dict[str, float] | None:
        match = re.search(rf"^{label}{_TERMS}", prompt, re.MULTILINE)
        if match is None:
            return None
        return {"amount": float(match[1].replace(",", "")), "equity_percent": float(match[2])}

    offer, standing, agreed = (
        terms(label) for label in ("Founder's current offer", "Your standing offer", "Agreed terms")
    )
    if agreed is None and "accepts your standing offer" in prompt:
        agreed = standing
    answer: dict[str, Any]
    if agreed:
        answer = {"decision": "ACCEPT", "terms": agreed, "response": "Agreed on those terms."}
    elif offer and "ACCEPT, REJECT or COUNTER" in prompt or "several offers" in prompt:
        counter = standing or offer or {"amount": 25000.0, "equity_percent": 10.0}
        if counter == offer:
            counter = offer | {"equity_percent": min(offer["equity_percent"] + 2, 99.0)}
        answer = {
            "decision": "COUNTER",
            "terms": counter,
            "response": f"That's too low for the risk. ${counter['amount']:,.0f} "
            f"for {counter['equity_percent']:g}%.",
        }
    else:
        answer = {"decision": "DISCUSS", "terms": None, "response": "What terms do you propose?"}
    return answer | {"negotiation_tag": "equity"}


_OPTION_LINE = re.compile(r"^- (\w+): [A-Z]+(?: (\D{1,2}[\d,.]+ for [\d.]+%))?\. ", re.MULTILINE)
_SENTENCE = re.compile(r"^([AP]\d+\.\d+) \(.*?\) (.*)$", re.MULTILINE)


def _reply(prompt: str) -> dict[str, Any]:
    """The first option, which is the judge's best one."""
    option = _OPTION_LINE.search(prompt)
    name, offer = option.groups() if option else ("talk", None)
    text = f"My answer is {offer}." if offer else "Tell me more about your numbers."
    return {"option": name, "response": text, "negotiation_tag": "equity"}


def _checklist(task: PromptTask, prompt: str) -> dict[str, Any]:
    """Cites every founder sentence for every check. The application keeps the
    ones that fit, so the score still depends on what the founder wrote."""
    ids = [id_ for id_, _ in _SENTENCE.findall(prompt)]
    return {
        "dimensions": {
            name: {"checks": {c.key: ids for c in checks if not c.decided}}
            for name, checks in CHECKLISTS[task].items()
        },
        "strengths": [],
        "weaknesses": [],
        "feedback": "Fake feedback: no model judged this.",
    }


def _answer_task(request: ModelRequest) -> dict[str, Any]:
    """A valid answer for the task named in the request's metadata.

    The shapes are app/ai/schemas.py's output models, and the dimension names
    app/scoring/engine.py's rubrics. test_fake_model_client.py checks both
    for every PromptTask, so a new task can't be forgotten here.
    """
    tag_line = _ACTIVE_TAG_LINE.search(request.user_prompt)
    tag = tag_line.group(1).strip() if tag_line else "General Pressure"

    match request.metadata.get("task"):
        case PromptTask.BATTLE_FOLLOWUP:
            return {
                "question": f"That didn't settle it. What number backs up your answer on {tag}?",
                "attack_tag": tag,
                "is_follow_up": True,
                "expected_evidence": ["A specific number"],
            }
        case PromptTask.RETRY_FEEDBACK:
            return {
                "feedback": "Clearer than the first answer. Add one number to support it.",
                "improved": True,
                "remaining_gap": "No supporting number yet.",
            }
        case PromptTask.DEAL_NEGOTIATION:
            return _negotiate(request.user_prompt)
        case PromptTask.DEAL_REPLY:
            return _reply(request.user_prompt)
        case PromptTask.PITCH_CHECKLIST | PromptTask.DEAL_CHECKLIST as task:
            return _checklist(PromptTask(task), request.user_prompt)
        case PromptTask.PITCH_SCORING:
            # Above eligibility.MIN_PITCH_SCORE, so the deal phase opens.
            dimensions = _dimensions(
                request.user_prompt,
                clarity=75,
                problem_understanding=70,
                market_awareness=65,
                differentiation=70,
                business_model=60,
                objection_handling=65,
            )
        case PromptTask.DEAL_SCORING:
            dimensions = _dimensions(
                request.user_prompt,
                anchoring=65,
                evidence=60,
                # The app questions a good score here if the founder just gave in.
                concession_control=(
                    20 if "accepted the judge's first counter" in request.user_prompt else 60
                ),
                alternatives=55,
                value_articulation=65,
                closing=60,
            )
        case _:  # BATTLE_QUESTION, and requests that name no task
            return {
                "question": f"What evidence do you have on {tag}?",
                "attack_tag": tag,
                "is_follow_up": False,
                "expected_evidence": ["A specific number"],
            }
    return {
        "dimensions": dimensions,
        "strengths": ["Fake strength for local development."],
        "weaknesses": ["Fake weakness for local development."],
        "feedback": "Fake feedback: no model judged this.",
    }


class FakeModelClient(ModelClient):
    """Returns a deterministic response: a valid answer for the request's
    task, or exactly `response_content` when that is given.

    Records the last request and a call count for test assertions. Can
    optionally simulate latency or a failure (timeout/unavailable/malformed
    — pass the exception class you want raised, e.g. `fail_with=ModelTimeoutError`).
    """

    def __init__(
        self,
        *,
        response_content: str | None = None,
        provider: str = DEFAULT_PROVIDER,
        model: str = DEFAULT_MODEL,
        usage: TokenUsage | None = None,
        simulated_latency_seconds: float = 0.0,
        fail_with: type[Exception] | None = None,
    ) -> None:
        self.response_content = response_content
        self.provider = provider
        self.model = model
        self.usage = usage if usage is not None else TokenUsage()
        self.simulated_latency_seconds = simulated_latency_seconds
        self.fail_with = fail_with

        self.last_request: ModelRequest | None = None
        self.call_count = 0

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.last_request = request
        self.call_count += 1

        start = time.perf_counter()
        if self.simulated_latency_seconds:
            await asyncio.sleep(self.simulated_latency_seconds)

        if self.fail_with is not None:
            raise self.fail_with("Simulated failure from FakeModelClient")

        content = self.response_content
        if content is None:
            content = json.dumps(_answer_task(request))

        latency_ms = (time.perf_counter() - start) * 1000

        return ModelResponse(
            content=content,
            provider=self.provider,
            model=self.model,
            finish_reason="stop",
            usage=self.usage,
            latency_ms=latency_ms,
            request_id=str(uuid.uuid4()),
            raw_metadata={"fake": True},
        )
