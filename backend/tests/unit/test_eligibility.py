"""Who may negotiate after the pitch."""

from decimal import Decimal

import pytest

from app.scoring.eligibility import (
    NEEDS_ANSWERS,
    NEEDS_SCORE,
    deal_eligibility,
    is_eligible,
)
from scripts.compare_deal_eligibility import FOUNDERS, _play

FACT = ("business_model.price",)


@pytest.mark.parametrize(
    ("score", "answered", "facts", "needed"),
    [
        (48, 0, (), (NEEDS_ANSWERS,)),
        (60, 1, FACT, (NEEDS_ANSWERS,)),  # one price among five refusals
        (48, 2, (), (NEEDS_ANSWERS,)),
        (48, 2, FACT, ()),
        (48, 3, (), ()),  # plain answers, no numbers yet
        (40, 3, (), ()),
        ("39.99", 6, FACT, (NEEDS_SCORE,)),
        (15, 0, (), (NEEDS_SCORE, NEEDS_ANSWERS)),
    ],
)
def test_rule(score, answered, facts, needed) -> None:
    result = deal_eligibility(Decimal(score), answered, 6, facts)
    assert (result.eligible, result.needed) == (not needed, needed)


def test_no_questions_is_no_conversation() -> None:
    assert not deal_eligibility(Decimal(90), 0, 0, ()).eligible


@pytest.mark.parametrize(("score", "eligible"), [("39.99", False), ("40", True)])
def test_scorecards_without_evidence_keep_the_old_rule(score, eligible) -> None:
    assert is_eligible(Decimal(score), None) is eligible
    assert is_eligible(Decimal(score), {"number_checks": []}) is eligible


def test_saved_decision_stands() -> None:
    assert not is_eligible(Decimal(90), {"deal_eligibility": {"eligible": False}})


@pytest.mark.parametrize("name", FOUNDERS)
def test_invented_founders(name) -> None:
    founder = FOUNDERS[name]
    seen = _play(founder)
    got = deal_eligibility(seen.score, seen.answered, seen.questions, seen.facts).eligible
    assert got is founder.should_negotiate
