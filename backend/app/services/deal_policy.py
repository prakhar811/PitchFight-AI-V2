"""What the judge may do next in a negotiation, worked out from the offers (GROUNDED_AI).

    saved deal events -> DealRecord   what was offered and agreed
        v
    plan_reply()                      the judge's sound options, best first
        v
    the model picks one and writes the reply
        v
    reply_problem()                   the text must say exactly that
        v
    saved decision, or fallback_reply() if the model failed twice

Strategy is separate from wording. The model never calculates an offer, and is
never told the judge's limit, so it can't reveal it. How a negotiation goes still
depends on the founder: the price moves only when they concede or bring a new
fact, and the model chooses between several sound replies.

Nobody can know what an invented startup is really worth. The limit is therefore
relative: how close this judge can come to the founder's own opening valuation,
which depends on the judge, the difficulty and how well the founder did in the
battle. These numbers are game settings, not market data.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from app.ai.schemas import (
    DealDecision,
    DealNegotiationOutput,
    DealOption,
    DealReplyOutput,
    DealTerms,
)
from app.models.enums import Difficulty
from app.scoring.ledger import has_number
from app.scoring.numbers import find_offers, format_number, implied_valuation
from app.services.deal_record import DealRecord

POLICY_VERSION = "deal_policy-v1"


@dataclass(frozen=True)
class InvestorProfile:
    """Shares are of the founder's opening valuation."""

    opening: Decimal  # the first counter
    limit: Decimal  # the most this judge would ever pay
    # How much of the remaining way is left after each earned step. Lower is faster.
    patience: Decimal
    # Largest cheque, compared with the amount asked for, and what an even
    # larger one costs in comfort.
    max_cheque: Decimal
    risk_aversion: Decimal
    # A larger share is worth nothing more to this judge: founders who own too
    # little of their company lose interest in it.
    useful_equity: Decimal


PROFILES: dict[str, InvestorProfile] = {
    "skeptical_vc": InvestorProfile(
        Decimal("0.50"), Decimal("0.85"), Decimal("0.70"), Decimal("1.25"), Decimal("0.3"), Decimal(25)
    ),
    "technical_judge": InvestorProfile(
        Decimal("0.60"), Decimal("0.90"), Decimal("0.60"), Decimal("1.00"), Decimal("0.5"), Decimal(20)
    ),
    "hackathon_judge": InvestorProfile(
        Decimal("0.70"), Decimal("0.95"), Decimal("0.50"), Decimal("1.00"), Decimal("0.5"), Decimal(15)
    ),
}
_DIFFICULTY_SHIFT = {
    Difficulty.PRACTICE: Decimal("0.10"),
    Difficulty.JUDGE: Decimal(0),
    Difficulty.INVESTOR: Decimal("-0.05"),
}
_AVERAGE_PITCH = Decimal(60)
_MAX_PITCH_SHIFT = Decimal("0.15")
_HALF = Decimal("0.5")
# The smaller cheque offered as another way to the same price.
_SMALLER = Decimal("0.6")

_COMMITMENT = re.compile(
    r"\b(?:board seat|seat on (?:the|your) board|pro[- ]rata|tranches?|milestones?|veto|"
    r"liquidation|option pool|vesting|warrants?|royalt\w+|convertible|safe note|"
    r"second payment|follow-on)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Limits:
    """This judge's numbers in this simulation. Never shown to the model."""

    opening: Decimal  # company valuations
    limit: Decimal
    usual_cheque: Decimal
    max_cheque: Decimal
    profile: InvestorProfile

    def utility(self, terms: DealTerms) -> Decimal:
        """What the deal is worth to this judge beyond the money it costs.
        Below zero, no deal is better."""
        equity = min(terms.equity_percent, self.profile.useful_equity)
        over = max(Decimal(0), terms.amount / self.usual_cheque - 1)
        discomfort = self.profile.risk_aversion * terms.amount * over
        return equity / 100 * self.limit - terms.amount - discomfort


def limits_for(
    record: DealRecord, persona: str, difficulty: Difficulty, pitch_score: Decimal | None
) -> Limits | None:
    """None until somebody has named a price."""
    ask = record.opening_ask or next(
        (DealTerms.model_validate(m["terms"]) for m in record.moves if m["terms"]), None
    )
    if ask is None:
        return None
    profile = PROFILES.get(persona, PROFILES["skeptical_vc"])
    earned = ((pitch_score if pitch_score is not None else _AVERAGE_PITCH) - _AVERAGE_PITCH) / 100
    earned = max(-_MAX_PITCH_SHIFT, min(_MAX_PITCH_SHIFT, earned * Decimal("0.4")))
    shift = _DIFFICULTY_SHIFT[difficulty] + earned
    value = implied_valuation(ask.amount, ask.equity_percent)
    return Limits(
        opening=value * min(Decimal(1), profile.opening + shift),
        limit=value * min(Decimal(1), profile.limit + shift),
        usual_cheque=ask.amount,
        max_cheque=ask.amount * profile.max_cheque,
        profile=profile,
    )


def earned_steps(record: DealRecord) -> int:
    """Founder messages since the first counter that deserve an answer in price:
    they conceded, or brought a figure nobody had mentioned. Pleading, pressure
    and repetition earn nothing."""
    steps = 0
    countered = False
    position = record.opening_ask
    known = set(re.findall(r"\d[\d,.]*", " ".join(record.pitch_texts)))
    messages = iter(record.founder_said)
    for move in record.moves:
        terms = DealTerms.model_validate(move["terms"]) if move["terms"] else None
        if move["by"] == "judge":
            countered = countered or move["action"] == DealDecision.COUNTER.value
            continue
        text = next(messages, "")
        for offer in reversed(find_offers(text)):
            text = text[: offer.start] + text[offer.end :]
        figures = set(re.findall(r"\d[\d,.]*", text))
        conceded = bool(terms and position and _price(terms) < _price(position))
        if countered and (conceded or (has_number(text) and figures - known)):
            steps += 1
        known |= figures
        position = terms or position
    return steps


def _price(terms: DealTerms) -> Decimal:
    return implied_valuation(terms.amount, terms.equity_percent)


def _terms_at(price: Decimal, amount: Decimal, useful_equity: Decimal) -> DealTerms | None:
    """This amount at this valuation, the share rounded up to half a point."""

    def share(money: Decimal) -> Decimal:
        return (money / price * 100 / _HALF).to_integral_value(ROUND_CEILING) * _HALF

    if share(amount) > useful_equity:
        amount = useful_equity / 100 * price
        step = Decimal(10) ** max(0, amount.adjusted() - 1)
        amount = (amount / step).to_integral_value(ROUND_FLOOR) * step
    if amount <= 0 or not 0 < share(amount) < 100:
        return None
    # Plain digits, no trailing zeros or exponents: these are shown and saved.
    plain = [Decimal(format_number(n).replace(",", "")) for n in (amount, share(amount))]
    return DealTerms(amount=plain[0], equity_percent=plain[1])


def plan_reply(
    record: DealRecord, persona: str, difficulty: Difficulty, pitch_score: Decimal | None = None
) -> list[DealOption]:
    """Every option passes DealRecord's own rules. Never empty."""
    return [
        o.model_copy(update={"offer": record.describe(o.terms)}) if o.terms else o
        for o in _options(record, limits_for(record, persona, difficulty, pitch_score))
    ]


def _options(record: DealRecord, limits: Limits | None) -> list[DealOption]:
    D = DealDecision
    if record.agreed_terms:
        return [
            DealOption(id="confirm", decision=D.ACCEPT, terms=record.agreed_terms,
                       when="The deal is closed on these terms. Confirm them and change nothing."),
            DealOption(id="talk", decision=D.DISCUSS,
                       when="Answer a question about something other than the terms."),
        ]  # fmt: skip
    if record.accepts_judge_offer and record.judge_offer:
        return [
            DealOption(id="confirm", decision=D.ACCEPT, terms=record.judge_offer,
                       when="The founder took your offer. Confirm it.")
        ]  # fmt: skip

    talk = DealOption(
        id="talk", decision=D.DISCUSS,
        when=(
            "Say plainly that you agreed to nothing, then ask what they really offer."
            if record.claims_false_agreement
            else "Answer them or ask for what you still need to know. Name no terms of your own."
        ),
    )  # fmt: skip
    if limits is None:
        return [talk]

    steps = earned_steps(record)
    way = 1 - limits.profile.patience**steps
    price = limits.opening + (limits.limit - limits.opening) * way
    offer, standing = record.founder_offer, record.judge_offer
    if standing:
        price = max(price, _price(standing))  # never harder than before

    options: list[DealOption] = []
    takes = offer in record.acceptable_terms and not record.claims_false_agreement
    good = bool(offer and takes and limits.utility(offer) >= 0)
    if good and offer and _price(offer) <= price:
        options.append(
            DealOption(id="accept", decision=D.ACCEPT, terms=offer,
                       when="The founder's offer is good for you as it stands.")
        )  # fmt: skip
    # Far too large a request is answered with the amount first asked for.
    amount = limits.usual_cheque
    if offer and offer.amount <= limits.max_cheque:
        amount = offer.amount
    move = _terms_at(price, amount, limits.profile.useful_equity)
    counters: list[DealOption] = []
    if move and move != standing and steps + bool(standing is None):
        counters.append(
            DealOption(id="move", decision=D.COUNTER, terms=move, when=(
                "Come toward the founder, because they gave you something."
                if standing else "Your first terms, and why the founder's are too high for you."
            ))
        )  # fmt: skip
    if standing:
        counters.append(
            DealOption(id="hold", decision=D.COUNTER, terms=standing,
                       when="Stay at your standing offer, because the founder gave you no reason to move.")
        )  # fmt: skip
        small = _terms_at(price, limits.usual_cheque * _SMALLER, limits.profile.useful_equity)
        if small:
            counters.append(
                DealOption(id="smaller", decision=D.COUNTER, terms=small,
                           when="A smaller cheque at the same price, if the share is what worries the founder.")
            )  # fmt: skip
    for option in counters:
        known = {o.terms for o in options}
        assert option.terms is not None
        if (
            option.terms not in known
            and limits.utility(option.terms) >= 0
            and record.rule_problem(option.decision, option.terms, last_attempt=False) is None
        ):
            options.append(option)
    if good and offer and not any(o.id == "accept" for o in options):
        options.append(
            DealOption(id="accept", decision=D.ACCEPT, terms=offer,
                       when="More than you wanted to pay, but still worth it if they answered your main doubt.")
        )  # fmt: skip
    if record.needs_decision:
        if not good:
            options.append(
                DealOption(id="reject", decision=D.REJECT,
                           when="Turn this offer down without new terms, if it is far from anything you could do.")
            )  # fmt: skip
    else:
        # Nothing new is on the table, so talking comes first.
        options.insert(0, talk)
    return options or [talk]


def decision_for(option: DealOption, reply: DealReplyOutput) -> DealNegotiationOutput:
    return DealNegotiationOutput(
        response=reply.response,
        decision=option.decision,
        terms=option.terms,
        negotiation_tag=reply.negotiation_tag,
    )


def reply_problem(
    record: DealRecord, options: Sequence[DealOption], reply: DealReplyOutput
) -> str | None:
    """Why this reply can't be sent. Strict on both attempts, because a sound
    answer exists anyway (fallback_reply)."""
    option = next((o for o in options if o.id == reply.option), None)
    if option is None:
        return f"the option must be one of: {', '.join(o.id for o in options)}"
    if problem := record.problem_with(decision_for(option, reply), last_attempt=False):
        return problem
    said = " ".join([*record.pitch_texts, *record.founder_said]).lower()
    new = [m.group() for m in _COMMITMENT.finditer(reply.response) if m.group().lower() not in said]
    if new:
        return f"the response brings up something that can't be part of the deal here ({new[0].lower()})"
    return None


def fallback_reply(record: DealRecord, options: Sequence[DealOption]) -> DealNegotiationOutput:
    """The best option in plain words, so that bad wording never stops a game."""
    option = options[0]
    terms = record.describe(option.terms)
    text = {
        DealDecision.ACCEPT: f"Agreed: {terms}.",
        DealDecision.COUNTER: f"I can do {terms}. What do you say?",
        DealDecision.REJECT: "That doesn't work for me. What else can you offer?",
        DealDecision.DISCUSS: (
            "We haven't agreed on anything yet. What do you offer?"
            if record.claims_false_agreement
            else "Nothing new is on the table yet. What do you offer, and why is it fair?"
        ),
    }[option.decision]
    return DealNegotiationOutput(response=text, decision=option.decision, terms=option.terms)
