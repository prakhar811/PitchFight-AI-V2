"""The rubric as the model sees it, and the JSON schemas sent to providers
that can enforce one.

The names must match app/scoring/engine.py's weights, which own the rubric;
test_output_schemas.py checks that. A schema guarantees shape at most, and
vLLM can skip it silently in some setups, so every answer is still validated.
Number limits are left out because not every backend supports them.
"""

from typing import Any

from app.ai.checklists import CHECKLISTS, check_names
from app.ai.schemas import DealDecision, DealOption, PromptTask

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

# What the founder did at each level, so that a number means the same thing every
# time. The bands are the ones the rubric always used (0-39 weak, 40-59
# developing, 60-79 solid, 80-100 strong). Below 20 is kept for "nothing of the
# kind was said": the Phase 14 live scorecards gave 10 to founders who had named
# another offer or a signing date.
DEAL_LEVELS: dict[str, tuple[str, str, str, str, str]] = {
    "anchoring": (
        "never named terms",
        "named terms, then dropped them or only pleaded",
        "named clear terms, with little reason for them",
        "named clear terms and defended them or moved for a stated reason",
        "specific terms, defended with facts through every round",
    ),
    "evidence": (
        "no facts at all",
        "only vague claims, or facts left in the pitch and not used in the negotiation",
        "one specific number or fact used in the negotiation",
        "several specific numbers or facts used to support the terms",
        "specific facts answer the judge's main objection directly",
    ),
    "concession_control": (
        "gave up everything asked for, at once",
        "gave ground and asked for nothing",
        "gave little or no ground, without offering a trade",
        "asked for something in return for a concession, or moved in a small reasoned step",
        "every concession was traded, and the result beat the judge's first terms",
    ),
    "alternatives": (
        "no other option mentioned",
        "only hinted at other options",
        "mentioned another option, without using it",
        "used another offer or option to support their position",
        "compared a specific alternative with the judge's terms",
    ),
    "value_articulation": (
        "gave no reason for the terms",
        "asked for the terms because they need the money",
        "gave one general reason",
        "linked the terms to traction, progress or what the money achieves",
        "explained with specifics why the terms are fair to both sides",
    ),
    "closing": (
        "made no move toward an end",
        "only accepted, or let the talk stop",
        "restated an offer that the judge could accept",
        "proposed a concrete offer or next step that could close the deal",
        "proposed who does what by when",
    ),
}
DEAL_LEVEL_RANGES = ("0-19", "20-39", "40-59", "60-79", "80-100")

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


def _checklist_schema(task: PromptTask) -> dict[str, Any]:
    checklist = CHECKLISTS[task]
    points = {
        "type": "array",
        "items": _object(
            {"about": {"type": "string", "enum": check_names(checklist)}, "text": _TEXT}
        ),
    }
    return _object(
        {
            "dimensions": _object(
                {
                    name: _object(
                        {"checks": _object({c.key: _TEXTS for c in checks if not c.decided})}
                    )
                    for name, checks in checklist.items()
                }
            ),
            "strengths": points,
            "weaknesses": points,
            "feedback": _TEXT,
        }
    )


def output_json_schema(
    task: PromptTask, options: list[DealOption] | None = None
) -> dict[str, Any] | None:
    """None for tasks that work well enough with "answer in JSON"."""
    if task in CHECKLISTS:
        return _checklist_schema(task)
    if task is PromptTask.DEAL_REPLY:
        option: dict[str, Any] = _TEXT | ({"enum": [o.id for o in options]} if options else {})
        return _object(
            {
                "option": option,
                "response": _TEXT,
                "negotiation_tag": {"anyOf": [_TEXT, {"type": "null"}]},
            }
        )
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
        # A model writes these in order. The score comes last, so that it follows
        # from the quotes and the reason instead of being defended by them.
        dimension = _object({"evidence": _TEXTS, "reason": _TEXT, "score": {"type": "number"}})
        return _object(
            {
                "dimensions": _object({name: dimension for name in dimensions}),
                "strengths": _TEXTS,
                "weaknesses": _TEXTS,
                "feedback": _TEXT,
            }
        )
    return None
