"""Who may negotiate after the pitch (GROUNDED_AI).

The score alone let founders in who had said nothing of substance: a well
filled-in pitch form is worth up to 48 points. So the score stays as it was,
and a second question is asked about the conversation only: did the founder give
the judge something to negotiate about?

    score of 40 or more
    AND (direct answers to half the questions
         OR direct answers to a third, one of them with a fact about the business)

The first way is for founders who have no numbers yet but answer plainly.
docs/research/DEAL_ELIGIBILITY.md compares this with the alternatives.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

MIN_PITCH_SCORE = Decimal(40)
HALF = Decimal(1) / 2
THIRD = Decimal(1) / 3

# They need something specific about the business. What only the pitch form says
# doesn't count here.
FACTS = (
    "objection_handling.backed",
    "problem_understanding.proof",
    "differentiation.proof",
    "market_awareness.size",
    "business_model.price",
    "business_model.paying",
)
NEEDS_SCORE = f"a pitch score of at least {MIN_PITCH_SCORE}"
NEEDS_ANSWERS = (
    "direct answers to at least half of the questions, or to a third of them with a specific fact"
)


@dataclass(frozen=True)
class Eligibility:
    eligible: bool
    # For the founder: what would have opened the deal phase.
    needed: tuple[str, ...]
    answered: int
    questions: int
    facts: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "eligible": self.eligible,
            "needed": list(self.needed),
            "answered": self.answered,
            "questions": self.questions,
            "facts": list(self.facts),
        }


def deal_eligibility(
    score: Decimal, answered: int, questions: int, facts: Collection[str]
) -> Eligibility:
    """`answered` are questions with a direct answer, `facts` the FACTS that a
    sentence from the conversation shows."""
    share = Decimal(answered) / questions if questions else Decimal(0)
    needed = [NEEDS_SCORE] if score < MIN_PITCH_SCORE else []
    if not (share >= HALF or (share >= THIRD and facts)):
        needed.append(NEEDS_ANSWERS)
    return Eligibility(not needed, tuple(needed), answered, questions, tuple(facts))


def is_eligible(score: Decimal, coaching: Mapping[str, Any] | None) -> bool:
    """What was decided when the scorecard was made. Scorecards without cited
    evidence (GROUNDED_AI off) have only their score."""
    decided = (coaching or {}).get("deal_eligibility")
    return bool(decided["eligible"]) if decided else score >= MIN_PITCH_SCORE
