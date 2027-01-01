"""Everything said in one simulation, as numbered sentences with their source.

    P2.1  second pitch field, first sentence
    A3.2  the founder's third answer or message, second sentence
    J3    the judge's third question or reply

The scorer points at these numbers instead of copying text, so a quote is real
by construction and leads back to the saved event. What code can establish about
a sentence is its `status`. STATED is the normal case for a figure: the founder
said it in the simulation, and nobody verified it in the real world.
"""

import enum
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from app.ai.prompt_builder import (
    MAX_SCORING_CHARS,
    MAX_SCORING_EVENTS,
    MAX_TEXT_CHARS,
    PITCH_SNAPSHOT_LABELS,
)
from app.ai.schemas import BaseGenerationRequest
from app.scoring.numbers import (
    PERCENT,
    CheckStatus,
    check_numbers,
    find_equity_percents,
    find_money,
    find_offers,
    format_number,
)

# Among the checks the deal record decides, but no check itself: after the
# judge's counter, the founder only said the same terms again.
ONLY_REPEATED = "only_repeated"


class ClaimStatus(str, enum.Enum):
    SUPPORTED = "SUPPORTED"  # a calculation that is right
    CONTRADICTED = "CONTRADICTED"  # a calculation that is wrong
    AMBIGUOUS = "AMBIGUOUS"  # can't be checked, or given twice with different values
    UNSUPPORTED = "UNSUPPORTED"  # a boast, or words that avoid the question
    STATED = "STATED"  # a figure, given once


@dataclass
class Statement:
    id: str
    text: str
    who: str  # founder or judge
    live: bool  # said in the conversation, not written in the pitch form
    where: str  # pitch field, or the round
    round: int | None = None
    event_id: str | None = None
    status: ClaimStatus | None = None
    note: str = ""  # written here, from parsed numbers and ids only

    def source(self) -> dict[str, Any]:
        """Where it was said, for the saved scorecard. The text is in `evidence`."""
        found = {"where": self.where, "event_id": self.event_id, "status": self.status}
        return {k: getattr(v, "value", v) for k, v in found.items() if v is not None}


# "Rs. 500" is no end of a sentence.
_SENTENCE_END = re.compile(r"(?<=[.!?;])(?<!\b[Rr]s\.)\s+|\n+")
_WORDS_FOR_NUMBERS = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|hundreds?|"
    r"thousands?|half|a third|two thirds|a quarter|doubl(?:e[sd]?|ing)|tripl(?:e[sd]?|ing)|twice)\b",
    re.IGNORECASE,
)
_BOAST = re.compile(
    r"\b(?:the (?:most|best|leading|only)|best|huge|massive|enormous|revolutionary|amazing|"
    r"incredible|everyone|everybody|anyone|nobody (?:else )?can|no compet\w+|impossible to copy|"
    r"guaranteed?|really love|much better|very passionate|billions?|worth millions|"
    r"millions,? probably|lots of|passion\w*|our (?:\w+ )?vision|(?:come|grow) naturally|"
    r"(?:sell|spread)s? (?:itself|by (?:itself|themselves))|makes? everything|everything better|"
    r"(?:business|life|work|everything) is (?:hard|difficult|broken|complicated)(?=\W*$))\b",
    re.IGNORECASE,
)
# Filler and refusals. Honest or not, they answer nothing.
_EVADES = re.compile(
    r"^\W*(?:pass|no comment|not sure|no idea|next question)\W*$|"
    r"\b(?:(?:good|great|wonderful|excellent|interesting|fair) question|"
    r"(?:i|we) (?:don't|do not) (?:know|have (?:that|this|the|an?) (?:number|figure|data|answer))|"
    r"(?:(?:i|we)'d|(?:i|we) would) rather not|(?:can't|cannot|won't) (?:say|share|tell)|"
    r"(?:deal with|figure out|look at|worry about|think about|decide) (?:\w+ ){0,3}later|"
    r"when the time (?:is right|comes)|think about (?:\w+ )?deeply|get back to you)\b",
    re.IGNORECASE,
)
# Terms from somebody else are a fact about the market, not the founder's offer.
_THEIR_OFFER = re.compile(
    r"\b(?:offered (?:us|me)|(?:another|other|an?|competing) offer (?:from|at|of)|offers? from)\b",
    re.IGNORECASE,
)
# What a customer pays, not what something costs the founder.
_PRICE = re.compile(
    r"\b(?:pay(?:s|ing)?|paid|charg\w+|pric\w+|subscri\w+|fees?)\b|\bat [$€£₹]\s?[\d,.]+ (?:a|an|per|each)\b",
    re.IGNORECASE,
)
_OWN_COST = re.compile(r"\b(?:we|i)(?:'ve| have)? (?:pay|paid|spen[dt])\b|\bcosts? us\b", re.IGNORECASE)
_DEMAND = re.compile(
    r"\b(?:sign\w*[ -]?ups?|signed up|users?|customers?|clients?|subscribers?|pay(?:s|ing)?|trials?|"
    r"pilots?|waitlist\w*|downloads?|orders?|sold)\b",
    re.IGNORECASE,
)
# Terms with a share in them are the offer itself, no gain.
_JUDGE_GAINS = re.compile(
    r"\byou(?:'d| would|'ll| will) (?:own|get|gain|earn|receive|hold)\b", re.IGNORECASE
)
# A wish, a condition or a plan is no fact about today.
_NOT_YET = re.compile(r"\b(?:if|unless|until|will|would|could|by|next|target|goal|plan)\b", re.IGNORECASE)
_COUNT = r"(?P<n>\d+(?:,\d+)*)\s+(?:[a-z-]+\s+){0,2}?"
# Figures that can have only one value at a time. Any other repeated figure may
# simply describe something else.
_SINGLE_VALUED = {
    "paying customers": re.compile(
        rf"{_COUNT}(?:pay\b|paying\b|paid (?:users|customers|subscribers)\b)", re.IGNORECASE
    ),
    "monthly revenue": re.compile(
        r"(?:(?P<m1>[$€£₹]\s?[\d,.]+\s?[kKmM]?)\s*(?:in\s+)?(?:mrr\b|(?:in\s+)?monthly (?:recurring )?revenue)"
        r"|(?:mrr|monthly (?:recurring )?revenue)\s*(?:is|of|:)?\s*(?P<m2>[$€£₹]\s?[\d,.]+\s?[kKmM]?))",
        re.IGNORECASE,
    ),
    "retention": re.compile(
        rf"(?:(?P<p1>{PERCENT})\s*(?:retention|came back|retained)|"
        rf"retention\s*(?:is|of|at|:)?\s*(?:at\s+)?(?P<p2>{PERCENT}))",
        re.IGNORECASE,
    ),
}
# The figure is from another time or about a part of the group.
_OTHER_TIME = re.compile(
    r"\b(?:last|ago|was|were|by|will|would|could|next|target|goal|from|since|used to|grew|grow|"
    r"expect|plan|if|when|who|week \w+|day \w+)\b",
    re.IGNORECASE,
)


# "Could you do 8%?" names terms, "37% came back" states a fact.
_NAMED_SHARE = re.compile(
    rf"\b(?:do|go (?:to|for)|meet (?:you )?at|take|make it|okay,?|accept|need|want|agreed (?:to|on))"
    rf"\s+{PERCENT}",
    re.IGNORECASE,
)


def has_number(text: str, offered: Iterable[Decimal] = ()) -> bool:
    """A figure other than the terms of an offer. `offered` are shares already
    named in this negotiation."""
    if _THEIR_OFFER.search(text) and re.search(r"\d", text):
        return True
    for offer in reversed(find_offers(text)):
        text = text[: offer.start] + text[offer.end :]
    text = _NAMED_SHARE.sub("", text)
    for share in offered:
        text = re.sub(rf"(?<![\d.]){re.escape(format_number(share))}\s?(?:%|percent\b)", "", text)
    return bool(re.search(r"\d", text) or _WORDS_FOR_NUMBERS.search(text))


def has_money(text: str) -> bool:
    return bool(find_money(text) or re.search(r"\d\s?(?:dollars|euros|rupees|pounds)\b", text, re.I))


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_END.split(text) if re.search(r"\w", part)]


@dataclass
class EvidenceLedger:
    statements: dict[str, Statement] = field(default_factory=dict)
    left_out: int = 0
    startup: str = ""  # context only: a name shows nothing, so it can't be cited

    def founder(self) -> Iterable[Statement]:
        return (s for s in self.statements.values() if s.who == "founder")

    def offered_shares(self) -> set[Decimal]:
        return {o.equity_percent for s in self.statements.values() for o in find_offers(s.text)}

    def stated_facts(self) -> list[str]:
        """Messages with a figure that is neither terms nor a plan. Code can see
        these, so no scorecard may say that the founder gave none."""
        offered = self.offered_shares()
        return [
            s.id
            for s in self.founder()
            if s.live
            and s.status in (ClaimStatus.STATED, ClaimStatus.SUPPORTED)
            and not _NOT_YET.search(s.text)
            and has_number(s.text, offered)
        ]

    def stated_prices(self) -> list[str]:
        return [
            s.id
            for s in self.founder()
            if has_money(s.text)
            and _PRICE.search(s.text)
            and not _OWN_COST.search(s.text)
            and not find_offers(s.text)
        ]

    def stated_demand(self) -> list[str]:
        """The Traction field, if it counts customers. Shown as "a number for the
        market or its demand", which the model overlooked for a weak founder."""
        return [
            s.id
            for s in self.founder()
            if not s.live
            and s.where == "Traction"
            and s.status is ClaimStatus.STATED
            and _DEMAND.search(s.text)
        ]

    def judge_gains(self) -> list[str]:
        return [
            s.id
            for s in self.founder()
            if s.live and _JUDGE_GAINS.search(s.text) and not find_equity_percents(s.text)
        ]

    def wrong_sums(self) -> list[str]:
        return [
            f"“{s.text}” {s.note}"
            for s in self.founder()
            if s.status is ClaimStatus.CONTRADICTED
        ]

    def question_rounds(self) -> set[int | None]:
        return {s.round for s in self.statements.values() if s.who == "judge"}

    def render(self) -> str:
        """Untrusted: one line per sentence, and only real ids start a line."""
        lines = [f"Pitch form of {self.startup}:" if self.startup else "Pitch form:"]
        talk = ["Conversation:"]
        for s in self.statements.values():
            (talk if s.live or s.who == "judge" else lines).append(f"{s.id} ({s.where}) {s.text}")
        if self.left_out:
            talk.insert(1, f"({self.left_out} earlier messages left out)")
        return "\n".join(lines + talk)

    def render_notes(self) -> list[str]:
        """Holds no founder text, so the prompt can present it as correct."""
        return [
            f"{s.id}: {s.status.value}. {s.note}"
            for s in self.statements.values()
            if s.status and s.note
        ]

    def claims(self) -> list[dict[str, str]]:
        """Every founder sentence code could say something about."""
        return [
            {"ref": s.id, "status": s.status.value, "text": s.text, "note": s.note}
            for s in self.founder()
            if s.status
        ]


def build_ledger(request: BaseGenerationRequest) -> EvidenceLedger:
    ledger = EvidenceLedger()

    def add(prefix: str, text: str, **about: Any) -> None:
        sentences = split_sentences(text)
        for number, sentence in enumerate(sentences, 1):
            id_ = f"{prefix}.{number}"
            ledger.statements[id_] = Statement(id=id_, text=" ".join(sentence.split()), **about)

    for index, (name, label) in enumerate(PITCH_SNAPSHOT_LABELS, 1):
        value = request.pitch_snapshot.get(name)
        if value and name == "startup_name":
            ledger.startup = " ".join(str(value)[:MAX_TEXT_CHARS].split())
        elif value:
            add(f"P{index}", str(value)[:MAX_TEXT_CHARS], who="founder", live=False, where=label)

    events = request.recent_events[-MAX_SCORING_EVENTS:]
    ledger.left_out = len(request.recent_events) - len(events)
    limit = min(MAX_TEXT_CHARS, MAX_SCORING_CHARS // max(1, len(events)))
    answers = questions = 0
    for event in events:
        text = (event.content or "")[:limit]
        about: dict[str, Any] = {"round": event.round, "event_id": event.event_id}
        if event.role in ("user", "founder"):
            answers += 1
            where = f"founder, round {event.round}"
            add(f"A{answers}", text, who="founder", live=True, where=where, **about)
        elif text.strip():
            questions += 1
            id_ = f"J{questions}"
            where = f"judge, round {event.round}"
            ledger.statements[id_] = Statement(
                id=id_, text=" ".join(text.split()), who="judge", live=True, where=where, **about
            )
    _set_statuses(ledger)
    return ledger


def _set_statuses(ledger: EvidenceLedger) -> None:
    for s in ledger.founder():
        checks = check_numbers([s.text])
        found = {c.status for c in checks}
        if CheckStatus.WRONG in found:
            s.status = ClaimStatus.CONTRADICTED
            s.note = " ".join(c.explanation for c in checks if c.status is CheckStatus.WRONG)
        elif CheckStatus.UNCLEAR in found:
            s.status = ClaimStatus.AMBIGUOUS
            s.note = next(c.explanation for c in checks if c.status is CheckStatus.UNCLEAR)
        elif checks:
            s.status, s.note = ClaimStatus.SUPPORTED, "The calculation is right."
        elif _EVADES.search(s.text.replace("’", "'")):
            s.status = ClaimStatus.UNSUPPORTED
        elif has_number(s.text) or has_money(s.text):
            s.status = ClaimStatus.STATED
        elif _BOAST.search(s.text):
            s.status = ClaimStatus.UNSUPPORTED
    for name, pattern in _SINGLE_VALUED.items():
        _find_changes(ledger, name, pattern)


def _find_changes(ledger: EvidenceLedger, name: str, pattern: re.Pattern[str]) -> None:
    """The same figure with another value. It may be a correction, so it is
    pointed out and never counted against the founder here."""
    seen: list[tuple[Statement, Decimal]] = []
    for s in ledger.founder():
        match = pattern.search(s.text)
        if match is None or _OTHER_TIME.search(s.text):
            continue
        text = next(filter(None, match.groupdict().values()))
        value = (find_money(text) or [Decimal(re.sub(r"[^\d.]", "", text).rstrip(".") or 0)])[0]
        for earlier, other in seen:
            if other != value and s.status is not ClaimStatus.CONTRADICTED:
                s.status = ClaimStatus.AMBIGUOUS
                s.note = (
                    f"{name} is given as {format_number(value)} here "
                    f"and as {format_number(other)} in {earlier.id}."
                )
        seen.append((s, value))
