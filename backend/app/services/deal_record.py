"""The deal as it really stands, rebuilt from the saved conversation.

    saved deal events -> build_deal_record() -> DealRecord
        render()        what the model is told
        problem_with()  why a model decision can't be accepted
        facts()         what the deal scorer is told happened, worked out in code
        cues()          founder sentences the scorer must not overlook
        score_problems() where a scorecard contradicts those facts

Nothing here is stored or taken from the model on trust. The founder's offers
are parsed from their messages. The judge's come from decisions that already
passed problem_with(). So a claim such as "you already accepted" changes
nothing.

Parsing is deliberately narrow: an amount with an equity share, or one of them
when the other is already on the table. Anything else stays conversation.
"""

import enum
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.ai.schemas import (
    DealDecision,
    DealNegotiationOutput,
    DealTerms,
    DimensionEvaluation,
)
from app.repositories.conversation_repository import ConversationEvent
from app.scoring.ledger import ONLY_REPEATED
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
    r"\bi(?:'ll| will| have to|'ll have to)\s+pass\b|\bnot (?:accepting|committing)\b|"
    r"\bnot (?:yet )?(?:ready|prepared|willing|able|going) to (?:accept|agree|commit|invest|close|sign)\b|"
    r"\bbefore i (?:can |could |would )?(?:accept|agree|commit|invest)\b"
)
_JUDGE_OFFERS = _re(
    r"\b(?:i(?:'d| would|'ll| will| can| could)\s+(?:\w+\s+){0,2}?"
    r"(?:do|offer|go|propose|counter|need|want|take|put|invest)|my (?:counter\w*|offer) is)\b|"
    r"\bcounter-?\s?offer\s*:"
)
_JUDGE_POSITION = _re(r"\bmy\s+(?:\w+\s+)?(?:position|offer)\s+(?:still\s+)?(?:stands|remains|is)\b")

# Founder sentences worth a second look by the scorer. A keyword proves nothing
# by itself, so these never change a score; see cues() and score_problems().
_SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")
_ASKS_IN_RETURN = _re(
    r"\b(?:if|as long as|provided|on condition|in return|subject to|milestones?|board|"
    r"tranches?|pro[- ]rata|vesting)\b"
)
_ALTERNATIVE = _re(
    r"\b(?:another|other|competing|second)\s+(?:\w+\s+){0,2}?"
    r"(?:offers?|investors?|term sheets?|bids?|funds?)\b|"
    r"\b(?:an|one|two|three|\d+)\s+(?:\w+\s+)?(?:offers?|term sheets?)\s+(?:from|at|of)\b|"
    r"\b(?:we can|we could|we'll|i'll|i can)\s+(?:bootstrap|walk away|wait|raise elsewhere)\b"
)
_NEXT_STEP = _re(
    r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\btomorrow\b|\bnext week\b|"
    r"\b(?:we|i|you)(?:'ll| will| can| could)?\s+(?:\w+\s+)?(?:sign|send|schedule)\b|"
    r"\blet's (?:sign|schedule)\b"
)
_SAYS_NO_NEXT_STEP = _re(
    r"\b(?:no|not|never|without|stopp?ed short|failed)\b[^.]{0,60}\b"
    r"(?:timeline|next steps?|dates?|deadline|follow-up)\b"
)
_SAYS_NO_TRADE = _re(
    r"\b(?:no|without|never)\b[^.]{0,30}\b(?:trades?|trading|conditions?|in return|"
    r"counter-concessions?|ask(?:ing|ed)?)\b"
)
CUE_LABELS = {
    "conditions": "may ask for something in return",
    "alternatives": "may show another option",
    "next_steps": "may propose a next step",
}
MAX_CUES = 3
MAX_CUE_CHARS = 240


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
    opening_ask: DealTerms | None = None
    founder_said: list[str] = field(default_factory=list)
    pitch_texts: list[str] = field(default_factory=list)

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
        if not self.founder_said or self.founder_said[-1] != text or self._judge_spoke_last:
            self.founder_said.append(text)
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

    @property
    def _judge_spoke_last(self) -> bool:
        return bool(self.moves) and self.moves[-1]["by"] == "judge"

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

    def render(self, *, situation: bool = True) -> str:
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
                *([f"Now: {self._situation()}"] if situation else []),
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
        if facts := self.facts():
            lines += ["What that means:", *(f"- {fact}" for fact in facts)]
        return "\n".join(lines)

    # -- negotiation facts ---------------------------------------------

    def facts(self) -> list[str]:
        """What happened, worked out from the offers. No opinions, and no
        founder text, because the prompt presents the record as trusted."""
        facts = []
        position, judge_position = self.opening_ask, None
        for move in self.moves:
            if not move["terms"]:
                continue
            terms = DealTerms.model_validate(move["terms"])
            where = f"Round {move['round']}"
            if move["action"] == "ACCEPTED_JUDGE_OFFER":
                facts.append(f"{where}: the founder accepted the judge's offer of {self.describe(terms)}.")
            elif move["by"] == "founder":
                if position is None:
                    facts.append(f"{where}: the founder opened with {self.describe(terms)}.")
                else:
                    facts.append(f"{where}: the founder {self._movement(position, terms)}.")
            elif move["action"] == DealDecision.COUNTER.value:
                if judge_position is None:
                    facts.append(f"{where}: the judge's first counter was {self.describe(terms)}.")
                else:
                    facts.append(f"{where}: the judge {self._movement(judge_position, terms)}.")
                judge_position = terms
            if move["by"] == "founder":
                position = terms
        if self.accepted_first_counter:
            facts.append(
                "The founder accepted the judge's first counter in the next message, "
                "without asking for anything."
            )
        if self.agreed_terms and self.opening_ask:
            facts.append(
                f"From the opening ask to the agreed terms, the founder "
                f"{self._movement(self.opening_ask, self.agreed_terms)}."
            )
        if self.agreed_terms and judge_position and judge_position != self.agreed_terms:
            facts.append(
                f"Compared with the judge's last counter, the agreed terms mean the judge "
                f"{self._movement(judge_position, self.agreed_terms)}."
            )
        return facts

    def _movement(self, old: DealTerms, new: DealTerms) -> str:
        """Exact differences, because models got both size and direction wrong."""
        if old == new:
            return f"held at {self.describe(new)}"
        points = new.equity_percent - old.equity_percent
        money = new.amount - old.amount
        changes = []
        if points:
            changes.append(
                f"equity {'up' if points > 0 else 'down'} "
                f"{format_number(abs(points))} percentage points"
            )
        if money:
            changes.append(
                f"amount {'up' if money > 0 else 'down'} {self.currency}{format_number(abs(money))}"
            )
        else:
            changes.append("same amount")
        return f"moved from {self.describe(old)} to {self.describe(new)} ({', '.join(changes)})"

    @property
    def accepted_first_counter(self) -> bool:
        """Took the judge's first counter at once and asked for nothing."""
        decided = [m for m in self.moves if m["by"] == "judge" and m["action"] != "DISCUSS"]
        if not decided or decided[0]["action"] != DealDecision.COUNTER.value:
            return False
        after = self.moves[self.moves.index(decided[0]) + 1 :]
        if not after or after[0]["action"] != "ACCEPTED_JUDGE_OFFER":
            return False
        said = self.founder_said[sum(m["by"] == "founder" for m in self.moves[: self.moves.index(after[0])])]
        return not _CONDITION.search(_plain(said)) and not _ASKS_IN_RETURN.search(_plain(said))

    def cues(self) -> dict[str, list[str]]:
        """Founder sentences the scorer should read, found by keyword."""
        found: dict[str, list[str]] = {key: [] for key in CUE_LABELS}
        for message in self.founder_said:
            for sentence in _SENTENCE.split(message[:MAX_CHECKED_CHARS]):
                sentence = sentence.strip()
                text = _plain(sentence)
                if _ASKS_IN_RETURN.search(text) and (
                    find_offers(text) or find_equity_percents(text) or find_money(text)
                ):
                    found["conditions"].append(sentence)
                for key, pattern in (("alternatives", _ALTERNATIVE), ("next_steps", _NEXT_STEP)):
                    match = pattern.search(text)
                    if match and not _NEGATION.search(text[: match.start()]):
                        found[key].append(sentence)
        return {key: [s[:MAX_CUE_CHARS] for s in texts[:MAX_CUES]] for key, texts in found.items() if texts}

    def describe_cues(self) -> dict[str, str]:
        """For the prompt's untrusted section: these are the founder's words."""
        return {
            f"founder sentences that {CUE_LABELS[key]}": " / ".join(f'"{s}"' for s in texts)
            for key, texts in self.cues().items()
        }

    def score_problems(self, dimensions: Mapping[str, DimensionEvaluation]) -> list[str]:
        """Where a scorecard contradicts the record. Asks for a second look and
        never changes a score: what the founder's words are worth stays the
        model's judgment."""
        problems = []

        def read(name: str) -> tuple[float, str]:
            return (dimensions[name].score, dimensions[name].reason) if name in dimensions else (50, "")

        cues = self.cues()
        control, control_reason = read("concession_control")
        closing, closing_reason = read("closing")
        if self.accepted_first_counter and control >= 40:
            problems.append(
                "concession_control is 40 or more, but the founder accepted the first counter "
                "without asking for anything"
            )
        if "conditions" in cues and (control < 20 or _SAYS_NO_TRADE.search(control_reason)):
            problems.append("concession_control overlooks a condition the founder attached")
        if "alternatives" in cues and read("alternatives")[0] < 20:
            problems.append("alternatives is scored as if the founder named no other option")
        if "next_steps" in cues and (closing < 20 or _SAYS_NO_NEXT_STEP.search(closing_reason)):
            problems.append("closing overlooks a next step the founder proposed")
        return problems

    def decided_checks(self) -> dict[str, bool]:
        """The checklist items (app/ai/checklists.py) that follow from the offers."""

        def made(who: str, *actions: str) -> list[int]:
            return [i for i, m in enumerate(self.moves) if m["by"] == who and m["action"] in actions]

        offers = made("founder", "OFFER", "SEVERAL_OFFERS")
        counters = made("judge", DealDecision.COUNTER.value)
        accepted = bool(made("founder", "ACCEPTED_JUDGE_OFFER")) and not self.accepted_first_counter
        gave_in = self.accepted_first_counter
        # The founder's own terms after the judge's first counter, if there was one.
        kept = bool([i for i in offers if i > counters[0]] if counters else offers)
        protected = kept
        if self.agreed_terms and counters:
            first = DealTerms.model_validate(self.moves[counters[0]]["terms"])
            protected = self._better_for_founder(self.agreed_terms, first)
        decided = {
            "anchoring.terms": bool(offers),
            "anchoring.kept": kept,
            "concession_control.protected": protected and not gave_in,
            "closing.offer": kept or accepted,
        }
        if gave_in:
            decided["concession_control.trade"] = False
            decided["concession_control.not_at_once"] = False
        elif kept:
            decided["concession_control.not_at_once"] = True
        # Otherwise only a reason can show it: pleading is no negotiating. The
        # checklist knows whether there was one.
        if counters and kept and not self.agreed_terms and not accepted:
            before = [i for i in offers if i < counters[0]]
            position = self.moves[before[-1]]["terms"] if before else dump_terms(self.opening_ask)
            decided[ONLY_REPEATED] = all(
                self.moves[i]["terms"] == position for i in offers if i > counters[0]
            )
        return decided

    @staticmethod
    def _better_for_founder(new: DealTerms, old: DealTerms) -> bool:
        return implied_valuation(new.amount, new.equity_percent) > implied_valuation(
            old.amount, old.equity_percent
        )

    def missed_cues(self, met: Collection[str]) -> list[str]:
        """Like score_problems(), for a checklist: a keyword found something and
        the model cited nothing. Asks for a second look."""
        checks = {
            "conditions": "concession_control.trade",
            "alternatives": "alternatives.option",
            "next_steps": "closing.next_step",
        }
        return [
            f"{checks[cue]} is empty, but TASK CONTEXT lists founder sentences that {CUE_LABELS[cue]}"
            for cue in self.cues()
            if checks[cue] not in met and not (cue == "conditions" and self.accepted_first_counter)
        ]

    def as_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome.value,
            "agreed_terms": dump_terms(self.agreed_terms),
            "founder_last_offer": dump_terms(self.founder_offer),
            "judge_last_offer": dump_terms(self.judge_offer),
            "moves": self.moves,
            "facts": self.facts(),
        }

    # -- what the model may decide -------------------------------------

    def problem_with(self, output: DealNegotiationOutput, *, last_attempt: bool = True) -> str | None:
        """Why this answer can't stand, in words that never quote the model."""
        decision, terms = output.decision, output.terms
        if problem := self.rule_problem(decision, terms, last_attempt=last_attempt):
            return problem
        response = _plain(output.response[:MAX_CHECKED_CHARS])
        return self._contradiction(decision, terms, response) or self._unknown_terms(
            decision, response, last_attempt
        )

    def rule_problem(
        self, decision: DealDecision, terms: DealTerms | None, *, last_attempt: bool = True
    ) -> str | None:
        """Why this decision can't stand, whatever the text says.

        Hardening its own standing offer is a fault, not an impossible deal, so
        that only costs the model its first attempt."""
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
            accept = "" if self.claims_false_agreement else ". To take the founder's offer, use ACCEPT"
            return (
                "a COUNTER must ask for more than the founder already offers "
                f"({self.describe(self.founder_offer)}): a larger share, or less money{accept}"
            )
        standing = self.judge_offer
        if (
            not last_attempt
            and decision is DealDecision.COUNTER
            and terms
            and standing
            and terms.equity_percent >= standing.equity_percent
            and terms.amount <= standing.amount
            and terms != standing
        ):
            return (
                "the judge can't ask for more than its own standing offer "
                f"({self.describe(standing)})"
            )
        return None

    def _founder_offers_as_much(self, terms: DealTerms | None) -> bool:
        """An investor never asks for the same as, or less than, what is on offer.
        An offer stays on the table while the founder only argues for it."""
        offer = self.founder_offer
        if not (terms and offer) or self.has_several_offers:
            return False
        return terms.equity_percent <= offer.equity_percent and terms.amount >= offer.amount

    def _unknown_terms(
        self, decision: DealDecision, response: str, last_attempt: bool
    ) -> str | None:
        """Without a COUNTER, the text can't put terms on the table, because the
        application would not know them. Naming unknown ones may also be an
        example, so that alone only costs the model its first attempt."""
        if decision not in (DealDecision.REJECT, DealDecision.DISCUSS):
            return None
        for clause in _CLAUSE.split(response):
            stated = [_terms(p.amount, p.equity_percent) for p in find_offers(clause)]
            if stated and _JUDGE_POSITION.search(clause) and self.judge_offer not in stated:
                return (
                    "the response text states an offer as the judge's own, but the judge's "
                    f"standing offer is: {self.describe(self.judge_offer)}"
                )
        if last_attempt:
            return None
        known = {(t.amount, t.equity_percent) for t in (self.opening_ask, self.judge_offer) if t}
        known |= {
            (Decimal(m["terms"]["amount"]), Decimal(m["terms"]["equity_percent"]))
            for m in self.moves
            if m["terms"]
        }
        for said in self.founder_said:
            known |= {(p.amount, p.equity_percent) for p in find_offers(said[:MAX_CHECKED_CHARS])}
        if any((p.amount, p.equity_percent) not in known for p in find_offers(response)):
            return f"the response text names terms nobody offered, but the decision is {decision.value}"
        return None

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
    record = DealRecord(pitch_texts=[str(v) for v in pitch_snapshot.values() if v])
    ask = str(pitch_snapshot.get("ask") or "")
    if symbol := re.search(r"[$€£₹]", ask):
        record.currency = symbol.group()
    asked = find_offers(ask)
    if len(asked) == 1:
        record.founder_offer = _terms(asked[0].amount, asked[0].equity_percent)
        record.opening_ask = record.founder_offer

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
