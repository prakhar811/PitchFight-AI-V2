"""Offer parsing and the calculations the application checks itself."""

import time
from decimal import Decimal

import pytest

from app.scoring.numbers import CheckStatus, check_numbers, find_offers, format_number
from app.services.deal_record import DealRecord


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$25k for 4%", [("25000", "4")]),
        ("I'll offer 5% equity for $50k.", [("50000", "5")]),
        ("25,000 for 12.5 percent", [("25000", "12.5")]),
        ("₹50 lakh at 10%", [("5000000", "10")]),
        ("10% of the company in exchange for $1.5M", [("1500000", "10")]),
        ("$100k now for 6% and $100k for 6% later", [("100000", "6"), ("100000", "6")]),
        ("$25k for 4.5%, capped at $1.2M", [("25000", "4.5")]),
        ("10% at a $2M valuation", []),
        ("$20 at 37% margin", []),
        ("48 trucks for 4% growth", []),
        ("We make $960 a month from 48 trucks.", []),
    ],
)
def test_offers_are_an_amount_with_a_share(text, expected) -> None:
    found = [(p.amount, p.equity_percent) for p in find_offers(text)]
    assert found == [(Decimal(a), Decimal(e)) for a, e in expected]


def _only(text: str):
    checks = check_numbers([text])
    assert len(checks) == 1, checks
    return checks[0]


@pytest.mark.parametrize(
    "text",
    [
        "48 trucks at $20 a month, so $960 a month",
        "48 trucks at $20 a month, so about $1k a month",
        "48 trucks at $20 a month, which is $11,520 a year",
        "40 students pay $6 a month, so $240 a month",
        "40 students pay $240 a month, so $2,880 a year",  # $240 in all
        "112 of 300, so 37%",
        "112 of 300 students came back in week four, about 37%",
        "$200k for 10% at a $2M valuation",
        "$200k for 10% at a $1.8M pre-money valuation",
        "$240 a month, $2,880 annualized",
    ],
)
def test_right_calculations(text) -> None:
    assert _only(text).status is CheckStatus.CORRECT


@pytest.mark.parametrize(
    ("text", "right_answer"),
    [
        ("48 trucks at $20 a month, so $9,600 a month.", "960"),  # seen in the live evaluation
        ("48 x $20 = $9,600", "960"),
        ("48 trucks at $20 per truck per month, that's $20,000 a year", "11,520"),
        ("112 of 300, so 61%", "37.3%"),
        ("We want $200k for 10% at a $5M valuation", "2,000,000"),
        ("$240 a month, or $11,500 annualized", "2,880"),
    ],
)
def test_wrong_calculations_come_with_the_right_answer(text, right_answer) -> None:
    check = _only(text)
    assert check.status is CheckStatus.WRONG
    assert right_answer in check.explanation


def test_missing_period_is_unclear_not_wrong() -> None:
    check = _only("48 trucks at $20 a month, so $9,600")
    assert check.status is CheckStatus.UNCLEAR
    assert "period" in check.explanation


def test_yearly_total_without_any_period_is_unclear_not_wrong() -> None:
    assert _only("200 users at $10, so $24,000.").status is CheckStatus.UNCLEAR
    assert _only("200 users at $10, so $5,000.").status is CheckStatus.WRONG
    assert _only("200 users at $10, so $2,000.").status is CheckStatus.CORRECT


# Written after the checks, without looking at the patterns (Phase 16).
@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("60 clinics at $150 a month, so $9,000 a month.", "CORRECT"),
        ("60 clinics at $150 a month, so $12,000 a month.", "WRONG"),
        ("25 schools pay $1,200 a year, that's $30,000 a year.", "CORRECT"),
        ("25 schools at $1,200 a year, which is $2,500 a month.", "CORRECT"),
        ("25 schools at $1,200 a year, which is $30,000 a month.", "WRONG"),
        ("18 of 24 pilots renewed, so 75%.", "CORRECT"),
        ("18 of 24 pilots renewed, so 85%.", "WRONG"),
        ("9 out of 12 doctors, or 75%, still use it.", "CORRECT"),
        ("We want $500k for 10% at a $5M post-money valuation.", "CORRECT"),
        ("We want $500k for 10% at a $8M valuation.", "WRONG"),
        ("$3,000 a month, $36,000 annualized.", "CORRECT"),
        ("$3,000 a month, $30,000 annualized.", "WRONG"),
        ("Rs 2 lakh for 4% at a Rs 50 lakh valuation", "CORRECT"),
        ("1,200 riders at ₹99 a month, so about ₹1.2 lakh a month.", "CORRECT"),
        ("5 x $40 = $250", "WRONG"),
        ("We grew 20% a month and have 300 users.", None),
        ("Churn fell from 8% to 5% in 3 months.", None),
        ("We expect $3,000 a month to become $90,000 a year.", None),
        ("3 of our 5 founders are engineers, and 40% of sales are online.", None),
    ],
)
def test_held_out_claims(text, status) -> None:
    assert [c.status.value for c in check_numbers([text])] == ([status] if status else [])


def test_ambiguous_price_is_unclear_not_wrong() -> None:
    assert _only("40 students pay $6 a month, so $900 a month").status is CheckStatus.UNCLEAR


@pytest.mark.parametrize(
    "text",
    [
        "48 trucks, $20 per truck per month",
        "3 of 12 customers left but revenue grew 40%",
        "112 of 300, 40% growth since May",
        "$10k a month, and $200k a year is our goal",
        "We have 300 signups. We raised $20.",
        "__import__('os').system('x') 2**99999",
        "",
    ],
)
def test_unrelated_numbers_are_not_checked(text) -> None:
    assert check_numbers([text]) == []


def test_figures_from_different_answers_are_never_combined() -> None:
    assert check_numbers(["48 trucks at $20 a month", "so $9,600 a month"]) == []


def test_the_quote_keeps_the_founders_numbers() -> None:
    assert _only("48 trucks at $20 a month, so $9,600 a month").quote.startswith("48 trucks at $20")


def test_long_hostile_text_is_fast() -> None:
    for hostile in ("1,111 of ", "$1 a month ", "9", "9,", "9 a ", "$1 for "):
        start = time.perf_counter()
        check_numbers([hostile * 20_000])
        record = DealRecord()
        record.add_founder_message(hostile * 20_000)
        assert time.perf_counter() - start < 1


def test_format_number() -> None:
    assert [format_number(Decimal(v)) for v in ("25000", "4.50", "0.5")] == ["25,000", "4.5", "0.5"]
