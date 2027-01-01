"""The rubric as the model sees it, and the JSON schemas sent to providers
that can enforce one.

The names must match app/scoring/engine.py's weights, which own the rubric;
test_output_schemas.py checks that. A schema guarantees shape at most, and
vLLM can skip it silently in some setups, so every answer is still validated.
Number limits are left out because not every backend supports them.
"""

from typing import Any

from app.ai.schemas import DealDecision, PromptTask

PITCH_DIMENSIONS: dict[str, str] = {
    "clarity": "could a stranger say what it is, who it is for and what it does?",
    "problem_understanding": "does the founder know the problem and the people who have it?",
    "market_awareness": "do they know the market, its size and the competitors?",
    "differentiation": "is there a clear reason to choose this over the alternatives?",
    "business_model": "who pays, how much, and does it add up?",
    "objection_handling": "did they answer the judge's challenges directly?",
}

# Meanings from V1 (legacy/core/deal_scoring_engine.py).
DEAL_DIMENSIONS: dict[str, str] = {
    "anchoring": "did they name specific terms and hold a clear position?",
    "evidence": "did they back their terms with proof, such as traction or metrics?",
    "concession_control": "did they trade concessions for something, or give ground freely?",
    "alternatives": "did they show other options or leverage, in any wording?",
    "value_articulation": "did they explain why the terms are fair?",
    "closing": "did they push toward a concrete next step or commitment?",
}

SCORING_DIMENSIONS: dict[PromptTask, dict[str, str]] = {
    PromptTask.PITCH_SCORING: PITCH_DIMENSIONS,
    PromptTask.DEAL_SCORING: DEAL_DIMENSIONS,
}

_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def output_json_schema(task: PromptTask) -> dict[str, Any] | None:
    """None for tasks that work well enough with "answer in JSON"."""
    if task is PromptTask.DEAL_NEGOTIATION:
        terms = _object({"amount": {"type": "number"}, "equity_percent": {"type": "number"}})
        return _object(
            {
                "decision": {"type": "string", "enum": [d.value for d in DealDecision]},
                "terms": {"anyOf": [terms, {"type": "null"}]},
                "response": _TEXT,
                "negotiation_tag": {"anyOf": [_TEXT, {"type": "null"}]},
            }
        )
    if dimensions := SCORING_DIMENSIONS.get(task):
        dimension = _object({"score": {"type": "number"}, "reason": _TEXT, "evidence": _TEXTS})
        return _object(
            {
                "dimensions": _object({name: dimension for name in dimensions}),
                "strengths": _TEXTS,
                "weaknesses": _TEXTS,
                "feedback": _TEXT,
            }
        )
    return None
