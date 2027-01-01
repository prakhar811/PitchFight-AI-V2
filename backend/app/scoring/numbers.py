"""Money, percentage and offer parsing, and the few calculations PitchFight
can verify in code.

Plain Python on fixed patterns: nothing a founder or a model writes is ever
evaluated. Four claims are checked, only when one message states every operand
and the result:

- price times quantity ("48 trucks at $20 a month, so $960 a month")
- a share ("112 of 300, so 37%")
- a valuation ("$200k for 10% at a $2M valuation")
- a yearly figure from a shorter period ("$240 a month, $2,880 annualized")

A claim is WRONG only if no reasonable reading makes it right. If something
needed is missing, such as a period, it is UNCLEAR. All other arithmetic is
left to the model's judgment.
"""

import enum
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple

from app.ai.prompt_builder import MAX_TEXT_CHARS

# Only the part of a message the model also sees is read. Answers have no length
# limit in the API, and these patterns get slow on very long hostile text.
MAX_CHECKED_CHARS = MAX_TEXT_CHARS

_NUMBER = r"\d+(?:,\d+)*(?:\.\d+)?"
_SCALES = {
    "k": 10**3, "thousand": 10**3,
    "lakh": 10**5, "lakhs": 10**5,
    "m": 10**6, "mn": 10**6, "million": 10**6,
    "cr": 10**7, "crore": 10**7, "crores": 10**7,
    "b": 10**9, "bn": 10**9, "billion": 10**9,
}  # fmt: skip
_SCALE = "(?:" + "|".join(sorted(_SCALES, key=len, reverse=True)) + r")\b"
_SYMBOL = r"(?:[$€£₹]|\brs\.?|\busd|\binr)"
MONEY = rf"{_SYMBOL}\s?{_NUMBER}(?:\s?{_SCALE})?"
# In an offer, "25k for 4%" and "25,000 for 4%" are money without a symbol.
_OFFER_MONEY = rf"(?:{MONEY}|\b{_NUMBER}\s?{_SCALE}|\b\d{{1,3}}(?:,\d+)+)"
PERCENT = r"\d+(?:\.\d+)?\s?(?:%|percent\b|per cent\b)"

_METRIC = (
    r"(?:growth|grew|growing|retention|retain\w*|churn|margins?|conversion|discount|interest|"
    r"revenue|users?|students?|customers?|accuracy|month|week|mom|yoy)"
)
_NOT_A_METRIC = rf"(?!\s*(?:of\s+(?:our\s+|the\s+)?)?{_METRIC}\b)"
_FOR = r"(?:for|at|in\s+exchange\s+for|in\s+return\s+for|against)"
_PAIR = re.compile(
    rf"(?P<m1>{_OFFER_MONEY})(?:\s+(?:now|today|upfront|cash|in\s+cash|total|seed|pre-seed))?"
    rf"\s+{_FOR}\s+(?:(?:a|an|just|only)\s+)?(?P<p1>{PERCENT}){_NOT_A_METRIC}"
    rf"|(?P<p2>{PERCENT})(?:\s+(?:of\s+)?(?:equity|stake|ownership|the\s+(?:company|business)))?"
    rf"\s+{_FOR}\s+(?P<m2>{_OFFER_MONEY})(?!\s*(?:pre|post|valuation|cap\b))",
    re.IGNORECASE,
)


class Pair(NamedTuple):
    """An amount and an equity share stated together."""

    amount: Decimal
    equity_percent: Decimal
    start: int
    end: int


def parse_money(text: str) -> Decimal:
    number = re.search(_NUMBER, text)
    assert number is not None
    scale = text[number.end() :].strip().lower()
    return Decimal(number.group().replace(",", "")) * _SCALES.get(scale, 1)


def parse_percent(text: str) -> Decimal:
    number = re.search(_NUMBER, text)
    assert number is not None
    return Decimal(number.group())


def find_offers(text: str) -> list[Pair]:
    return [
        Pair(
            parse_money(match["m1"] or match["m2"]),
            parse_percent(match["p1"] or match["p2"]),
            match.start(),
            match.end(),
        )
        for match in _PAIR.finditer(text)
    ]


def find_money(text: str) -> list[Decimal]:
    return [parse_money(m.group()) for m in re.finditer(_OFFER_MONEY, text, re.IGNORECASE)]


def find_equity_percents(text: str) -> list[Decimal]:
    """Percentages that aren't obviously a metric such as "6% growth"."""
    pattern = re.compile(rf"{PERCENT}{_NOT_A_METRIC}", re.IGNORECASE)
    return [parse_percent(m.group()) for m in pattern.finditer(text)]


def format_number(value: Decimal) -> str:
    """25000 -> "25,000", 4.50 -> "4.5"."""
    text = f"{value:,.2f}"
    return text.rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


class CheckStatus(str, enum.Enum):
    CORRECT = "CORRECT"
    WRONG = "WRONG"
    UNCLEAR = "UNCLEAR"


@dataclass(frozen=True)
class NumberCheck:
    kind: str
    status: CheckStatus
    quote: str  # the founder's words
    explanation: str  # written here, from parsed numbers only

    def as_dict(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "status": self.status.value,
            "quote": self.quote,
            "explanation": self.explanation,
        }


# Words that turn what follows into a result of what came before.
_SO = (
    r"(?:=|\bso\b|\bequals?\b|\bmakes?\b|\bmaking\b|\bgives?\b|\bgiving\b|\btotals?\b|"
    r"\bthat['’]s\b|\bthat is\b|\bwhich is\b|\bis\b|\bor\b|\bmeans\b)"
)
_ABOUT = r"(?:(?:about|roughly|around|approximately|nearly|almost|only|just|~)\s*)?"
_GAP = r"[^\d$€£₹.;!?\n]{0,40}?"  # never crosses a sentence or another number
_TAIL = r"(?P<tail>[^\d$€£₹.;,!?\n]{0,25})"

_PRICE_TIMES_QUANTITY = re.compile(
    rf"(?<![\d.,$€£₹])(?P<quantity>\d+(?:,\d+)*)\s*(?:[a-z][\w-]*\s+){{0,3}}?"
    rf"(?P<verb>at|[x×*]|times|(?:each\s+)?pay(?:ing)?)\s*(?P<price>{MONEY})"
    rf"(?P<between>{_GAP}{_SO}{_GAP})(?P<total>{MONEY}){_TAIL}",
    re.IGNORECASE,
)
_SHARE = re.compile(
    rf"(?<![\d.,$€£₹])(?P<part>\d+(?:,\d+)*)\s+(?:out\s+)?of\s+(?:the\s+|our\s+)?"
    rf"(?P<whole>\d+(?:,\d+)*)\b(?!\s*%){_GAP}(?:{_SO}|,|\()\s*{_ABOUT}"
    rf"(?P<percent>{PERCENT}){_NOT_A_METRIC}",
    re.IGNORECASE,
)
_VALUATION = re.compile(
    rf"(?P<v1>{MONEY})\s*(?:(?P<k1>pre|post)[- ]?(?:money)?\s*)?valuation"
    rf"|valu(?:ation\s+of|ation\s+is|es|ed|ing)\s+(?:(?:us|it|the\s+company)\s+)?(?:at\s+)?"
    rf"{_ABOUT}(?P<v2>{MONEY})(?:\s*(?P<k2>pre|post)\b)?",
    re.IGNORECASE,
)
_ANNUALIZED = re.compile(
    rf"(?P<price>{MONEY})(?P<between>\s*(?:a|per|every|/|each)?\s*(?:day|week|month|quarter)\w*"
    rf"\s*[,(]?\s*(?:{_SO})?\s*){_ABOUT}(?P<total>{MONEY}){_TAIL}",
    re.IGNORECASE,
)

_PERIODS = (
    ("year", r"\b(?:years?|yearly|annual\w*|arr)\b"),
    ("quarter", r"\b(?:quarters?|quarterly)\b"),
    ("month", r"\b(?:months?|monthly|mrr)\b"),
    ("week", r"\b(?:weeks?|weekly)\b"),
    ("day", r"\b(?:days?|daily)\b"),
)
_PER_YEAR = {"year": 1, "quarter": 4, "month": 12, "week": 52, "day": 365}


def _period(text: str) -> str | None:
    return next((name for name, p in _PERIODS if re.search(p, text, re.IGNORECASE)), None)


def _factor(price_period: str | None, total_period: str | None) -> Decimal | None:
    """What a price per one period is multiplied by to get the other period,
    or None if only one of the two is stated."""
    if price_period == total_period:
        return Decimal(1)
    if price_period is None or total_period is None:
        return None
    return Decimal(_PER_YEAR[price_period]) / _PER_YEAR[total_period]


def _close(expected: Decimal, stated: Decimal) -> bool:
    """Equal, allowing the stated figure to be rounded (at most 5% off)."""
    return abs(expected - stated) <= abs(expected) * Decimal("0.05")


def _close_percent(expected: Decimal, stated: Decimal) -> bool:
    return abs(expected - stated) < 1


def check_numbers(texts: Iterable[str]) -> list[NumberCheck]:
    """Check every claim in these founder texts. Each text is read alone, so a
    price from one answer is never combined with a total from another."""
    found: list[NumberCheck] = []
    for text in texts:
        for check in _check_text(text[:MAX_CHECKED_CHARS]):
            if check not in found:
                found.append(check)
    return found


def _check_text(text: str) -> list[NumberCheck]:
    checks = []
    multiplied: list[tuple[int, int]] = []
    for match in _PRICE_TIMES_QUANTITY.finditer(text):
        multiplied.append(match.span())
        checks.append(_check_price_times_quantity(match))
    for match in _ANNUALIZED.finditer(text):
        if not any(start < match.end() and match.start() < end for start, end in multiplied):
            if check := _check_annualized(match):
                checks.append(check)
    for match in _SHARE.finditer(text):
        part, whole = (Decimal(match[name].replace(",", "")) for name in ("part", "whole"))
        if 0 < part <= whole:
            expected, stated = part / whole * 100, parse_percent(match["percent"])
            checks.append(
                _result(
                    "share",
                    match.group(),
                    _close_percent(expected, stated),
                    f"{format_number(part)} of {format_number(whole)} is "
                    f"{expected:.1f}%, not {format_number(stated)}%",
                )
            )
    for sentence in re.split(r"[;!?\n]+|\.(?!\d)", text):
        if check := _check_valuation(sentence):
            checks.append(check)
    return checks


def _result(kind: str, quote: str, correct: bool, if_wrong: str) -> NumberCheck:
    return NumberCheck(
        kind,
        CheckStatus.CORRECT if correct else CheckStatus.WRONG,
        quote.strip(" ,"),
        "The calculation is right." if correct else if_wrong + ".",
    )


def _check_price_times_quantity(match: re.Match[str]) -> NumberCheck:
    quantity = Decimal(match["quantity"].replace(",", ""))
    price, total = parse_money(match["price"]), parse_money(match["total"])
    price_period, total_period = _period(match["between"]), _period(match["tail"])
    factor = _factor(price_period, total_period)
    product = quantity * price

    # "40 students pay $240 a month" may mean $240 in all, so that reading and
    # every period are tried before anything is called wrong.
    # With no period at all, a yearly total may be meant too.
    unstated = price_period is None and total_period is None
    if unstated and any(_close(product * f, total) for f in (4, 12, 52)):
        factor = None
    factors = [factor] if factor is not None else [Decimal(1), Decimal(4), Decimal(12)]
    readings = [product * f for f in factors]
    each = not match["verb"].lower().startswith("pay")
    if not each:
        readings += [price * f for f in factors]
    if any(_close(reading, total) for reading in readings) and not (unstated and factor is None):
        return _result("price_times_quantity", match.group(), True, "")
    if factor is None or not each:
        missing = "the period" if factor is None else "whether the price is per customer"
        return NumberCheck(
            "price_times_quantity",
            CheckStatus.UNCLEAR,
            match.group().strip(" ,"),
            f"This can't be checked: the founder didn't say {missing}.",
        )
    per = f" per {total_period}" if total_period else ""
    times = f" x {format_number(factor)}" if factor != 1 else ""
    return _result(
        "price_times_quantity",
        match.group(),
        False,
        f"{format_number(quantity)} x {format_number(price)}{times} is "
        f"{format_number(product * factor)}{per}, not {format_number(total)}",
    )


def _check_annualized(match: re.Match[str]) -> NumberCheck | None:
    factor = _factor(_period(match["between"]), _period(match["tail"]))
    if factor is None or factor == 1:
        return None  # two separate figures, not a conversion
    price, total = parse_money(match["price"]), parse_money(match["total"])
    expected = price * factor
    if not _close(expected, total) and not re.search(
        r"annuali[sz]ed|run rate|\barr\b", match["tail"], re.IGNORECASE
    ):
        return None  # may be a forecast
    return _result(
        "annualized",
        match.group(),
        _close(expected, total),
        f"{format_number(price)} x {format_number(factor)} is {format_number(expected)} "
        f"per year, not {format_number(total)}",
    )


def _check_valuation(sentence: str) -> NumberCheck | None:
    offers, valuations = find_offers(sentence), list(_VALUATION.finditer(sentence))
    if len(offers) != 1 or len(valuations) != 1 or not 0 < offers[0].equity_percent <= 100:
        return None
    amount, equity, *_ = offers[0]
    stated = parse_money(valuations[0]["v1"] or valuations[0]["v2"])
    kind = (valuations[0]["k1"] or valuations[0]["k2"] or "").lower()
    after = implied_valuation(amount, equity)
    readings = {"post": [after], "pre": [after - amount]}.get(kind, [after, after - amount])
    return _result(
        "valuation",
        sentence,
        any(_close(reading, stated) for reading in readings),
        f"{format_number(amount)} for {format_number(equity)}% values the company at "
        f"{format_number(after)} after the investment, not {format_number(stated)}",
    )


def implied_valuation(amount: Decimal, equity_percent: Decimal) -> Decimal:
    """Post-money valuation."""
    return amount / equity_percent * 100
