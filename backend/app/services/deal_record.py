"""The deal as it really stands, rebuilt from the saved conversation.

    saved deal events -> build_deal_record() -> DealRecord
        render()        what the model is told
        problem_with()  why a model decision can't be accepted
        outcome         what the deal scorer is told

Nothing here is stored or taken from the model on trust. The founder's offers
are parsed from their messages. The judge's come from decisions that already
passed problem_with(). So a claim such as "you already accepted" changes
nothing.

Parsing is deliberately narrow: an amount with an equity share, or one of them
when the other is already on the table. Anything else stays conversation.
"""

import enum
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.ai.schemas import DealDecision, DealNegotiationOutput, DealTerms
from app.repositories.conversation_repository import ConversationEvent
from app.scoring.numbers import (
    MAX_CHECKED_CHARS,
    find_equity_percents,
    find_money,
    find_offers,
    format_number,
    implied_valuation,
)

FOUNDER_DEAL_EVENT = "founder_deal_message"
JUDGE_DEAL_EVENT = "judge_deal_response"


class DealOutcome(str, enum.Enum):
    AGREED = "AGREED"
    REJECTED = "REJECTED"
    UNRESOLVED = "UNRESOLVED"


def _re(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_CLAUSE = _re(r"[;!?\n]+|\.(?!\d)|\bbut\b")
_NEGATION = _re(
    r"\b(?:no|not|never|cannot|can't|won't|don't|wouldn't|couldn't|isn't|reject|decline|refuse|"
    r"instead of|rather than)\b"
)
_AGREED_CLAIM = _re(
    r"\b(?:we(?:'ve| have)?\s+(?:already\s+)?(?:agreed|settled|shook|confirmed)|"
    r"(?:you|investor|judge)(?:'ve| have| has)?\s+(?:just\s+|already\s+|previously\s+)?"
    r"(?:accepted|agreed|confirmed|committed|approved|promised))\b"
)
_QUOTES_JUDGE = _re(r"\b(?:you|investor|judge)(?:'ve| have| has)?\s+(?:just\s+)?(?:offered|said|proposed|asked)\b")
_CHANGES_TERMS = _re(
    r"\b(?:meet|settle|how about|what about|do|take|offer|counter|go|give|accept|then|raise|"
    r"lower|make it|drop|agreed)\b"
)
_METRIC = _re(
    r"\b(?:retention|retain\w*|grow\w*|grew|margin|churn|conversion|users?|students?|"
    r"customers?|revenue|months?|weeks?|discount|valuation|cap|capped)\b"
)
_ACCEPTS = _re(
    r"\b(?:agreed|accepted|(?:i|we)(?:'ll| will| can| am| are|'m|'re)?\s+(?:happy to\s+)?"
    r"(?:accept|agree|take (?:it|that|your (?:offer|terms)|the (?:offer|deal)))|"
    r"you have a deal|you've got a deal|sounds good|that works|works for (?:me|us)|"
    r"let's (?:do it|do that|shake on it|close))\b|(?:^|[.,!]\s*)(?:it's a\s+)?deal(?=\s*(?:[.!,]|$))"
)
_CONDITION = _re(r"\b(?:but|if|however|unless|provided|as long as|only|condition\w*|except)\b|\?")

_JUDGE_ACCEPTS = _re(
    r"(?<!if )(?<!before )(?<!until )(?<!unless )(?<!when )(?<!once )"
    r"\bi(?:'ll| will|'m| am)?\s+accept(?:ing)?\b"
)
_JUDGE_DEAL = _re(
    r"(?<!if )(?<!before )(?<!until )(?<!unless )(?<!when )(?<!once )"
    r"\b(?:you(?:'ve| have)(?: got)? a deal|we(?:'ve| have) a deal|it's a deal)\b"
)
_JUDGE_REFUSES = _re(
    r"\bi\s+(?:can't|cannot|can not|won't|will not|don't|do not)\s+(?:accept|agree)\b|"
    r"\bi\s+(?:reject|decline|refuse)\b|\bi'm (?:out|passing)\b|\bno deal\b|"
    r"\bi(?:'ll| will| have to|'ll have to)\s+pass\b|\bnot (?:accepting|committing)\b"
)
_JUDGE_OFFERS = _re(
    r"\b(?:i(?:'d| would|'ll| will| can| could)\s+(?:\w+\s+){0,2}?"
    r"(?:do|offer|go|propose|counter|need|want|take|put|invest)|my (?:counter\w*|offer) is)\b"
)


def _plain(text: str) -> str:
    return text.replace("’", "'")


def _terms(amount: Decimal, equity_percent: Decimal) -> DealTerms | None:
    if amount <= 0 or not 0 < equity_percent < 100:
        return None
    return DealTerms(amount=amount, equity_percent=equity_percent)


@dataclass
class DealRecord:
    founder_offer: DealTerms | None = None
    judge_offer: DealTerms | None = None
    agreed_terms: DealTerms | None = None
    last_decision: DealDecision | None = None
    moves: list[dict[str, Any]] = field(default_factory=list)
    currency: str = "$"

    # About the founder's latest message only.
    has_new_offer: bool = False
    has_several_offers: bool = False
    accepts_judge_offer: bool = False
    claims_false_agreement: bool = False
    _possible_offer: DealTerms | None = None

    # -- facts ---------------------------------------------------------

    @property
    def outcome(self) -> DealOutcome:
        if self.agreed_terms:
            return DealOutcome.AGREED
        if self.last_decision is DealDecision.REJECT:
            return DealOutcome.REJECTED
        return DealOutcome.UNRESOLVED

    @property
    def acceptable_terms(self) -> list[DealTerms]:
        """The only terms the judge can accept now: what the founder offers."""
        if self.agreed_terms:
            return [self.agreed_terms]
        if self.accepts_judge_offer and self.judge_offer:
            return [self.judge_offer]
        if self.claims_false_agreement or self.has_several_offers:
            return []
        return [t for t in (self.founder_offer, self._possible_offer) if t]

    @property
    def needs_decision(self) -> bool:
        return not self.agreed_terms and (
            self.has_new_offer or self.has_several_offers or self.accepts_judge_offer
        )

    def describe(self, terms: DealTerms | None) -> str:
        if terms is None:
            return "none"
        return (
            f"{self.currency}{format_number(terms.amount)} for {format_number(terms.equity_percent)}%"
        )

    # -- replay --------------------------------------------------------

    def add_founder_message(self, text: str, round_: int | None = None) -> None:
        text = _plain(text[:MAX_CHECKED_CHARS])
        self.has_new_offer = self.has_several_offers = False
        self.accepts_judge_offer = self.claims_false_agreement = False
        self._possible_offer = None
        if self.agreed_terms:
            return  # closed: nothing the founder says reopens it

        offers: list[DealTerms] = []
        agreed_claims: list[DealTerms | None] = []
        for clause in _CLAUSE.split(text):
            claim = _AGREED_CLAIM.search(clause)
            pairs = find_offers(clause)
            if claim:
                agreed_claims += [_terms(p.amount, p.equity_percent) for p in pairs] or [None]
                continue
            if _QUOTES_JUDGE.search(clause):
                continue
            for pair in pairs:
                terms = _terms(pair.amount, pair.equity_percent)
                if terms and not _NEGATION.search(clause[: pair.start]):
                    offers.append(terms)
            if not pairs and (changed := self._changed_terms(clause)):
                if _CHANGES_TERMS.search(clause):
                    offers.append(changed)
                else:
                    self._possible_offer = changed

        if len(offers) > 1:
            self.has_several_offers = True
        elif offers:
            self.founder_offer = offers[0]
            # Offering exactly what the judge asked for is accepting it.
            self.accepts_judge_offer = offers[0] == self.judge_offer
            self.has_new_offer = not self.accepts_judge_offer
        elif self.judge_offer and agreed_claims and agreed_claims[0] in (self.judge_offer, None):
            # "So we agreed on <the judge's own offer>" closes it. Without
            # terms it says nothing definite, so the judge has to check.
            self.accepts_judge_offer = agreed_claims[0] is not None
            self.claims_false_agreement = not self.accepts_judge_offer
        elif agreed_claims:
            self.claims_false_agreement = True
        elif (
            self.judge_offer
            and _ACCEPTS.search(text)
            and not _NEGATION.search(text)
            and not _CONDITION.search(text)
            and self._possible_offer is None
        ):
            self.accepts_judge_offer = True
        if self.accepts_judge_offer:
            self.founder_offer = self.judge_offer

        action = (
            "ACCEPTED_JUDGE_OFFER"
            if self.accepts_judge_offer
            else "OFFER" if self.has_new_offer
            else "SEVERAL_OFFERS" if self.has_several_offers
            else "MESSAGE"
        )  # fmt: skip
        self._add_move("founder", action, self.founder_offer if self.needs_decision else None, round_)

    def _changed_terms(self, clause: str) -> DealTerms | None:
        """One new amount or share, the other kept from the table."""
        base = self.judge_offer or self.founder_offer
        if base is None or _NEGATION.search(clause) or _METRIC.search(clause):
            return None
        money, percents = set(find_money(clause)), set(find_equity_percents(clause))
        if len(percents) == 1 and not money:
            return _terms(base.amount, percents.pop())
        if len(money) == 1 and not percents:
            return _terms(money.pop(), base.equity_percent)
        return None

    def add_judge_decision(
        self, decision: DealDecision, terms: DealTerms | None, round_: int | None = None
    ) -> None:
        self._add_move("judge", decision.value, terms, round_)
        if self.agreed_terms:
            return
        if decision is not DealDecision.DISCUSS:
            self.last_decision = decision
        if decision is DealDecision.ACCEPT:
            self.agreed_terms = terms
        elif decision is DealDecision.COUNTER:
            self.judge_offer = terms

    def _add_move(
        self, who: str, action: str, terms: DealTerms | None, round_: int | None
    ) -> None:
        move = {"round": round_, "by": who, "action": action, "terms": dump_terms(terms)}
        # A message sent again after a failed request is one move, not two.
        if not (self.moves and self.moves[-1] == move and who == "founder"):
            self.moves.append(move)

    # -- what the model is told ----------------------------------------

    def render(self) -> str:
        def line(label: str, terms: DealTerms | None) -> str:
            value = ""
            if terms:
                worth = implied_valuation(terms.amount, terms.equity_percent)
                value = f" (values the company at {self.currency}{format_number(worth)})"
            return f"{label}: {self.describe(terms)}{value}"

        return "\n".join(
            [
                line("Founder's current offer", self.founder_offer),
                line("Your standing offer", self.judge_offer),
                line("Agreed terms", self.agreed_terms),
                f"Now: {self._situation()}",
            ]
        )

    def _situation(self) -> str:
        if self.agreed_terms:
            return (
                "These terms are agreed and closed. Use ACCEPT with exactly these terms, or "
                "DISCUSS for anything else. Do not reopen them."
            )
        if self.accepts_judge_offer:
            return "The founder accepts your standing offer. Use ACCEPT and confirm its terms."
        if self.claims_false_agreement:
            return (
                "The founder says something was agreed. Nothing was: you have accepted no terms. "
                "Say that plainly, then restate your position. ACCEPT is not allowed."
            )
        if self.has_several_offers:
            return (
                "The founder's message holds several offers. Use COUNTER with one set of terms, "
                "or REJECT. ACCEPT is not allowed."
            )
        if self.has_new_offer:
            return "The founder made an offer. Decide: ACCEPT, REJECT or COUNTER, not DISCUSS."
        return "The founder's message has no new offer. DISCUSS is allowed."

    def render_for_scoring(self) -> str:
        lines = [
            f"Outcome: {self.outcome.value}",
            f"Agreed terms: {self.describe(self.agreed_terms)}",
            f"Founder's last offer: {self.describe(self.founder_offer)}",
            f"Judge's last offer: {self.describe(self.judge_offer)}",
            "Moves:",
        ]
        for move in self.moves:
            terms = DealTerms.model_validate(move["terms"]) if move["terms"] else None
            said = f" {self.describe(terms)}" if terms else ""
            lines.append(f"- round {move['round']}, {move['by']}: {move['action']}{said}")
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "agreed_terms": dump_terms(self.agreed_terms),
            "founder_last_offer": dump_terms(self.founder_offer),
            "judge_last_offer": dump_terms(self.judge_offer),
            "moves": self.moves,
        }

    # -- what the model may decide -------------------------------------

    def problem_with(self, output: DealNegotiationOutput) -> str | None:
        """Why this answer can't stand, in words that never quote the model."""
        decision, terms = output.decision, output.terms
        if self.agreed_terms and decision in (DealDecision.REJECT, DealDecision.COUNTER):
            return f"the terms are already agreed ({self.describe(self.agreed_terms)})"
        if decision is DealDecision.ACCEPT and terms not in self.acceptable_terms:
            offered = " or ".join(self.describe(t) for t in self.acceptable_terms)
            return (
                f"ACCEPT must use the terms on offer ({offered})"
                if offered
                else "there is no single offer from the founder to accept"
            )
        if self.accepts_judge_offer and not self.agreed_terms and decision is not DealDecision.ACCEPT:
            return (
                f"the founder accepted the judge's offer ({self.describe(self.judge_offer)}), "
                "so the decision must be ACCEPT"
            )
        if decision is DealDecision.DISCUSS and self.needs_decision:
            return "the founder made an offer, so the decision must be ACCEPT, REJECT or COUNTER"
        if decision is DealDecision.COUNTER and self._founder_offers_as_much(terms):
            return (
                "a COUNTER must ask for more than the founder already offers "
                f"({self.describe(self.founder_offer)}): a larger share, or less money. "
                "To take the founder's offer, use ACCEPT"
            )
        return self._contradiction(
            decision, terms, _plain(output.response[:MAX_CHECKED_CHARS])
        )

    def _founder_offers_as_much(self, terms: DealTerms | None) -> bool:
        """An investor never asks for the same as, or less than, what is on offer."""
        offer = self.founder_offer
        if not (terms and offer and self.has_new_offer):
            return False
        return terms.equity_percent <= offer.equity_percent and terms.amount >= offer.amount

    @staticmethod
    def _contradiction(
        decision: DealDecision, terms: DealTerms | None, response: str
    ) -> str | None:
        """The text the founder reads must say the same as the decision."""
        stated = [_terms(p.amount, p.equity_percent) for p in find_offers(response)]
        if terms is not None:
            named = terms in stated if stated else (
                decision is DealDecision.ACCEPT
                or terms.equity_percent in find_equity_percents(response)
            )
            if not named:
                return f"the response text must state the same terms as the {decision.value}"
        if decision is DealDecision.ACCEPT:
            if _JUDGE_REFUSES.search(response):
                return "the response text refuses, but the decision is ACCEPT"
            return None
        says_yes = _JUDGE_DEAL.search(response) or (
            decision is not DealDecision.COUNTER and _JUDGE_ACCEPTS.search(response)
        )
        if says_yes:
            return f"the response text accepts, but the decision is {decision.value}"
        if decision is not DealDecision.COUNTER and any(
            _JUDGE_OFFERS.search(clause) and find_offers(clause)
            for clause in _CLAUSE.split(response)
        ):
            return f"the response text makes an offer, but the decision is {decision.value}"
        return None


def dump_terms(terms: DealTerms | None) -> dict[str, str] | None:
    """Exact strings, safe for MongoDB and JSONB."""
    if terms is None:
        return None
    return {"amount": str(terms.amount), "equity_percent": str(terms.equity_percent)}


def build_deal_record(
    pitch_snapshot: dict[str, Any], events: Iterable[ConversationEvent]
) -> DealRecord:
    record = DealRecord()
    ask = str(pitch_snapshot.get("ask") or "")
    if symbol := re.search(r"[$€£₹]", ask):
        record.currency = symbol.group()
    asked = find_offers(ask)
    if len(asked) == 1:
        record.founder_offer = _terms(asked[0].amount, asked[0].equity_percent)

    for event in events:
        if event.get("event_type") == FOUNDER_DEAL_EVENT:
            record.add_founder_message(event.get("content") or "", event.get("round"))
        elif event.get("event_type") == JUDGE_DEAL_EVENT:
            metadata = event.get("metadata") or {}
            # Simulations from before Phase 14 have no saved decision.
            if decision := metadata.get("decision"):
                terms = metadata.get("terms")
                record.add_judge_decision(
                    DealDecision(decision),
                    DealTerms.model_validate(terms) if terms else None,
                    event.get("round"),
                )
    return record
