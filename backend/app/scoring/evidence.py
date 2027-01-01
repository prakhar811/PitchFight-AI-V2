"""Checks that evidence quoted in a scorecard was really said.

Sources are the founder's own words in this one simulation: the pitch and
their messages. A quote from anywhere else (the judge, another simulation, the
model's imagination) has no match and is dropped.
"""

import re
from collections.abc import Iterable, Mapping

from app.ai.prompt_builder import PITCH_SNAPSHOT_LABELS
from app.ai.schemas import BaseGenerationRequest, DimensionEvaluation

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
