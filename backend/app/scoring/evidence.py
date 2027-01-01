"""Checks that evidence quoted in a scorecard was really said.

Sources are the founder's own words in this one simulation: the pitch and
their messages. A quote from anywhere else (the judge, another simulation, the
model's imagination) has no match and is dropped.

A reason is the model's opinion and can't be proven. But a number or a quoted
phrase inside it is a claim of fact, so unsupported_claims() looks for those in
everything the model was shown. That finds invented facts stated as numbers or
quotes, not every invented fact.
"""

import re
from collections.abc import Iterable, Mapping
from decimal import Decimal

from app.ai.prompt_builder import PITCH_SNAPSHOT_LABELS
from app.ai.schemas import (
    BaseGenerationRequest,
    DealScoringOutput,
    DimensionEvaluation,
    PitchScoringOutput,
)
from app.scoring.numbers import find_money, format_number

# Above this, a score claims real merit ("Solid" or better), so it should
# point at something the founder said.
EVIDENCE_REQUIRED_ABOVE = 50

_TOKEN = re.compile(r"[$€£₹]?\d+(?:,\d+)*(?:\.\d+)?%?|[^\W\d_]+")
_QUOTED = re.compile(r"\"([^\"]+)\"|“([^”]+)”|(?<!\w)'([^']{6,})'(?!\w)")

# Models sometimes leave quote marks or JSON brackets around a quote.
_AROUND_QUOTE = " \t\r\n\"“”[]{},"


def founder_texts(request: BaseGenerationRequest) -> list[str]:
    """Everything the founder wrote in this simulation, pitch first."""
    pitch = [str(value) for value in request.pitch_snapshot.values() if value]
    said = [e.content for e in request.recent_events if e.role in ("user", "founder") and e.content]
    return pitch + said


def evidence_sources(request: BaseGenerationRequest) -> list[str]:
    """founder_texts, plus pitch fields the way the prompt shows them
    ("Competitors: Notion"), since models quote the label too."""
    labelled = [
        f"{label}: {request.pitch_snapshot[field]}"
        for field, label in PITCH_SNAPSHOT_LABELS
        if request.pitch_snapshot.get(field)
    ]
    return founder_texts(request) + labelled


def _normalize(text: str) -> str:
    """Case, punctuation and spacing don't matter; words and numbers do."""
    tokens = [token.replace(",", "") for token in _TOKEN.findall(text.casefold())]
    return f" {' '.join(tokens)} "


def _said(quote: str, sources: list[str]) -> bool:
    parts = [p for p in (_normalize(part) for part in re.split(r"\.{3}|…", quote)) if p.strip()]
    words = " ".join(parts).split()
    if len(words) < 2 and not any(char.isdigit() for char in "".join(words)):
        return False  # one common word proves nothing
    return any(all(part in source for part in parts) for source in sources)


def verified_quotes(evidence: Iterable[str], sources: Iterable[str]) -> list[str]:
    """The quotes the founder really said. Commentary around a quote is cut."""
    normalized = [_normalize(source) for source in sources]
    kept: list[str] = []
    for item in evidence:
        quotes = [next(filter(None, groups)) for groups in _QUOTED.findall(item)]
        for quote in quotes if quotes and not _said(item, normalized) else [item]:
            quote = quote.strip(_AROUND_QUOTE)
            if quote and quote not in kept and _said(quote, normalized):
                kept.append(quote)
    return kept


def shown_texts(request: BaseGenerationRequest) -> list[str]:
    """Everything a reason may repeat: both sides of the conversation, the
    pitch, and what the application worked out."""
    said = [event.content for event in request.recent_events if event.content]
    record = getattr(request, "deal_record", None)
    return evidence_sources(request) + said + request.number_checks + ([record] if record else [])


_DIGITS = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")
# "2 points", "one of 3 questions": counts, not facts worth a second request.
_SMALL = 10
_SCORE_WORDS = re.compile(r"\b(?:score[sd]?|out of 100|/\s*100)\b", re.IGNORECASE)


def _values(text: str) -> set[str]:
    """Numbers as plain text, so "25,000", "25000" and "25000.0" are the same."""
    found = (n.replace(",", "") for n in _DIGITS.findall(text))
    values = {(n.rstrip("0").rstrip(".") if "." in n else n).lstrip("0") or "0" for n in found}
    # "$25k" and "25,000" are the same amount.
    return values | {format_number(amount).replace(",", "") for amount in find_money(text)}


def _close_to_said(quote: str, sources: list[str]) -> bool:
    """Reasons often bend a quote to fit the sentence ("plans the week for you"
    for "we plan the week for you"). That is no invention, so most of the words
    in one place are enough here. Evidence is held to the exact text."""
    words = _normalize(quote).split()
    return any(sum(f" {word} " in source for word in words) >= 0.6 * len(words) for source in sources)


def unsupported_claims(output: PitchScoringOutput | DealScoringOutput, shown: list[str]) -> list[str]:
    """Numbers and quoted phrases the model states as fact, but was never shown.

    Feedback is left out: "aim for 50%" is advice, not a claim. A number that
    follows from others by arithmetic is listed too, since nothing here can
    tell a right derivation from an invention."""
    reasons = (d.reason for d in output.dimensions.values())
    return unsupported_in([*reasons, *output.strengths, *output.weaknesses], shown)


def unsupported_in(texts: Iterable[str], shown: list[str]) -> list[str]:
    known = set().union(*(_values(text) for text in shown)) if shown else set()
    normalized = [_normalize(text) for text in shown]
    found: list[str] = []
    for text in texts:
        if not _SCORE_WORDS.search(text):
            found += sorted(n for n in _values(text) - known if Decimal(n) > _SMALL)
        for groups in _QUOTED.findall(text):
            quote = next(filter(None, groups)).strip(_AROUND_QUOTE + ".!?")
            if len(quote.split()) > 1 and not _close_to_said(quote, normalized):
                found.append(f'"{quote}"')
    return list(dict.fromkeys(found))


def keep_verified_evidence(
    dimensions: Mapping[str, DimensionEvaluation], sources: list[str]
) -> dict[str, DimensionEvaluation]:
    return {
        key: dimension.model_copy(
            update={"evidence": verified_quotes(dimension.evidence, sources)}
        )
        for key, dimension in dimensions.items()
    }


def dimensions_without_evidence(dimensions: Mapping[str, DimensionEvaluation]) -> list[str]:
    """Dimensions that score well without a single verified quote."""
    return sorted(
        key
        for key, dimension in dimensions.items()
        if dimension.score > EVIDENCE_REQUIRED_ABOVE and not dimension.evidence
    )
