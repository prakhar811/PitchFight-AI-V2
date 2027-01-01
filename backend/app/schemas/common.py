"""Shared pieces of the API schemas: limits, checked text types, errors."""

from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, BeforeValidator, StringConstraints

from app.ai.prompt_builder import MAX_TEXT_CHARS

# Prompts use the first MAX_TEXT_CHARS of each text. Accepting more would mean
# judging a founder on an answer the judge never fully saw.
MAX_MESSAGE_CHARS = MAX_TEXT_CHARS
MAX_NAME_CHARS = 255  # the database column
MAX_OFFSET = 1_000_000


def _storable(text: str) -> str:
    """Two things PostgreSQL can't store: NUL, and half of a surrogate pair."""
    if "\x00" in text or any("\ud800" <= char <= "\udfff" for char in text):
        raise ValueError("contains characters that can't be saved")
    return text


def _not_blank(text: str) -> str:
    if not text.strip():
        raise ValueError("must not be blank")
    return text


def _blank_to_none(value: Any) -> Any:
    return None if isinstance(value, str) and not value.strip() else value


Storable = AfterValidator(_storable)
# Saved exactly as sent: never trimmed, never shortened.
RequiredText = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_MESSAGE_CHARS), Storable, AfterValidator(_not_blank)
]
RequiredName = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_NAME_CHARS), Storable, AfterValidator(_not_blank)
]
OptionalText = Annotated[
    Annotated[str, StringConstraints(max_length=MAX_MESSAGE_CHARS), Storable] | None,
    BeforeValidator(_blank_to_none),
]


class ErrorResponse(BaseModel):
    """Every error except 422, whose `detail` is a list of field problems."""

    detail: str
    # Why it failed, for programs. Only on AI, storage, limit and retry errors.
    code: str | None = None


class CriterionResult(BaseModel):
    """One rubric criterion's result within a Scorecard's `dimensions` JSONB.

    Criterion names are persona/rubric-specific and therefore not modeled
    as fixed fields — `dimensions` on ScorecardRead stays a
    `dict[str, CriterionResult]` so any criterion key is accepted.
    """

    score: float
    weight: float
    reason: str
    evidence: list[str] = []
    # Only on scorecards made with GROUNDED_AI: how many of the four checks were
    # met, the sentences that show each one, and what was missing.
    level: int | None = None
    refs: dict[str, list[str]] | None = None
    missing: list[str] | None = None
