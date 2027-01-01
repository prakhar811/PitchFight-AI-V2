"""Turns cited sentences into levels and points (GROUNDED_AI).

    ChecklistOutput (which sentences show which check)
        v   a citation counts only if the sentence exists, is the founder's, and
        v   contains what the check needs; the application decides the rest
    checks met, 0 to 4 per dimension = the level
        v   LEVEL_POINTS: the middle of the band the rubric always used
    GradedDimension -> ScoringEngine (same weights as before)

The model never gives a number, so the same evidence always gives the same
points. What can still differ between two runs is which checks it finds.
"""

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from app.ai.checklists import CHECKLISTS, Check
from app.ai.schemas import ChecklistOutput, GradedDimension, PromptTask
from app.scoring.eligibility import FACTS
from app.scoring.evidence import unsupported_in
from app.scoring.ledger import (
    ONLY_REPEATED,
    ClaimStatus,
    EvidenceLedger,
    Statement,
    has_money,
    has_number,
    split_sentences,
)
from app.scoring.numbers import find_offers

# The middle of each band: pitch 0-30, 31-50, 51-70, 71-85, 86-100 and deal 0-19,
# 20-39, 40-59, 60-79, 80-100 (app/scoring/engine.py's labels).
LEVEL_POINTS: dict[PromptTask, tuple[int, ...]] = {
    PromptTask.PITCH_CHECKLIST: (15, 40, 60, 78, 93),
    PromptTask.DEAL_CHECKLIST: (10, 30, 50, 70, 90),
}
NEARLY_ALL = Decimal("0.8")
MAX_QUOTES = 4

# The application states what the founder did and didn't do. The model advises.
# A sentence of its own about what happened was the source of nearly all false
# statements in the Phase 16.2 scorecards, so those sentences are dropped.
_SAYS_WHAT_HAPPENED = re.compile(
    r"^\W*(?:no|none|not|every|each|all)\b|"
    r"\b(?:the founder(?:'s)?|founders?|never|was|were|went|received|countered|clearly|states|"
    r"is (?:backed|specific|concise|concrete)|unanswered|did|didn't|had|has been|have been|failed|"
    r"said|stated|gave|showed|shown|mentioned|answered|(?<!when )(?<!if )asked|claimed|cited|"
    r"offered|proposed|refused|explained|provided|lacks?|lacking|missing|"
    r"no (?:price|pricing|number|evidence|proof|reason|alternative|clear|specific|concrete|answer)|"
    r"(?:your|this|the) (?:answers?|pitch|numbers?|claims?|figures?|arithmetic|offer|terms) (?:is|are))\b",
    re.IGNORECASE,
)
_COMPARES = re.compile(
    r"\b(?:than|unlike|others?|instead|only|first|can't|cannot|don't|doesn't|nobody|no one|while|"
    r"whereas|without|compared|versus|vs)\b",
    re.IGNORECASE,
)
_JUDGE_GETS = re.compile(
    r"\byou(?:'d| would| will|'ll| can)? (?:get|own|gain|have|earn|receive|hold|make)\b|"
    r"\byour (?:share|stake|return|money|investment)\b|\bfor both\b",
    re.IGNORECASE,
)
MAX_QUOTE_CHARS = 140
WRONG_SUM = "holds a wrong calculation"
TOO_GENERAL = "says nothing specific"


@dataclass
class Graded:
    dimensions: dict[str, GradedDimension]
    met: set[str]  # "dimension.check"
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    # Checks that were cited, but only with sentences that don't count.
    lost: list[str] = field(default_factory=list)
    # Those whose every citation is no founder sentence at all: a mistake, not an
    # opinion about what a sentence shows.
    impossible: list[str] = field(default_factory=list)
    dropped_texts: int = 0
    feedback: str | None = None
    answered: int = 0  # questions with a direct answer
    questions: int = 0
    live_facts: tuple[str, ...] = ()  # see app/scoring/eligibility.py


def _refusal(
    check: Check, s: Statement | None, offered: set[Decimal], trades: Collection[str]
) -> str | None:
    """Why a citation doesn't count, or None if it does."""
    if s is None or s.who != "founder":
        return "no founder sentence"
    # A wrong sum proves nothing, but it can still name a price or answer a question.
    if check.number and s.status is ClaimStatus.CONTRADICTED:
        return WRONG_SUM
    if check.concrete and s.status is ClaimStatus.UNSUPPORTED:
        return TOO_GENERAL
    words = s.text.replace("’", "'")
    if (
        (check.said_live and not s.live)
        or (check.not_from and s.where == check.not_from)
        or (check.number and not has_number(s.text, offered))
        or (check.money and not has_money(s.text))
        or (check.compares and not s.live and not _COMPARES.search(words))
        or (check.their_gain and s.id in trades and not _JUDGE_GETS.search(words))
    ):
        return "another topic"
    return None


def _decide(met: dict[str, list[str]], ledger: EvidenceLedger) -> dict[str, bool]:
    """The checks that follow from the other answers and from the calculations."""
    decided = {}
    if "objection_handling.direct" in met:
        answered = {ledger.statements[ref].round for ref in met["objection_handling.direct"]}
        asked = ledger.question_rounds()
        share = Decimal(len(answered & asked)) / len(asked) if asked else Decimal(0)
        decided["objection_handling.half"] = share >= Decimal("0.5")
        decided["objection_handling.nearly_all"] = share >= NEARLY_ALL
    if "business_model.price" in met:
        # The investment asked for is no business figure.
        figures = [s for s in ledger.founder() if has_money(s.text) and not find_offers(s.text)]
        wrong = any(s.status is ClaimStatus.CONTRADICTED for s in ledger.founder())
        decided["business_model.adds_up"] = bool(figures) and not wrong
    if "evidence.fact" in met:
        decided["evidence.several"] = len(met["evidence.fact"]) > 1
    return decided


def _settle_position(settled: dict[str, bool], cited: Mapping[str, list[str]]) -> None:
    """Three checks of a negotiation follow from the offers, unless the founder
    only repeated the terms or named none. Then a reason or a fact makes the
    difference between holding a position and being stubborn or pleading."""
    reasoned = bool(cited.get("concession_control.reasoned") or cited.get("anchoring.reason"))
    if settled.pop(ONLY_REPEATED, False) and not (reasoned or cited.get("evidence.fact")):
        settled["concession_control.protected"] = settled["closing.offer"] = False
    if "anchoring.reason" in cited:
        settled.setdefault("concession_control.not_at_once", reasoned)


def _add_what_code_can_see(cited: dict[str, list[str]], ledger: EvidenceLedger) -> None:
    """Evidence the model overlooked must never be reported as not found."""
    seen = {
        "evidence.fact": ledger.stated_facts,
        "business_model.price": ledger.stated_prices,
        "market_awareness.size": ledger.stated_demand,
        "value_articulation.both_sides": ledger.judge_gains,
    }
    for name, find in seen.items():
        if name in cited:
            cited[name] = list(dict.fromkeys([*cited[name], *find()]))
    if "objection_handling.backed" in cited:
        answered = {ledger.statements[r].round for r in cited["objection_handling.direct"]}
        facts = [r for r in ledger.stated_facts() if ledger.statements[r].round in answered]
        backed = cited["objection_handling.backed"]
        cited["objection_handling.backed"] = list(dict.fromkeys([*backed, *facts]))


def grade(
    task: PromptTask,
    output: ChecklistOutput,
    ledger: EvidenceLedger,
    shown: list[str],
    decided: Mapping[str, bool] | None = None,
) -> Graded:
    """`decided` holds what the deal record settles. It overrides the model."""
    checklist = CHECKLISTS[task]
    cited: dict[str, list[str]] = {}
    lost: dict[str, tuple[str, str]] = {}  # check: why, and the sentence
    impossible = []
    offered = ledger.offered_shares()
    sentences = {s.id for s in ledger.founder()}
    trades: list[str] = []
    for dimension, checks in checklist.items():
        for check in checks:
            name = f"{dimension}.{check.key}"
            if check.decided:
                continue
            refs = list(dict.fromkeys(output.dimensions[dimension].checks.get(check.key, [])))
            if check.key == "trade":
                trades = refs
            why = {r: _refusal(check, ledger.statements.get(r), offered, trades) for r in refs}
            cited[name] = [r for r in refs if why[r] is None]
            if refs and not cited[name]:
                first = next((r for r in refs if why[r] in (WRONG_SUM, TOO_GENERAL)), refs[0])
                lost[name] = (str(why[first]), first)
                if not sentences.intersection(refs):
                    impossible.append(name)
    _add_what_code_can_see(cited, ledger)
    settled = _decide(cited, ledger) | dict(decided or {})
    _settle_position(settled, cited)
    met = {name for name, refs in cited.items() if refs and settled.get(name, True)}
    met |= {name for name, yes in settled.items() if yes and name not in cited}

    dimensions = {}
    for dimension, checks in checklist.items():
        good = [c for c in checks if f"{dimension}.{c.key}" in met]
        missing = [c.label for c in checks if c not in good]
        refs = list(dict.fromkeys(r for c in good for r in cited.get(f"{dimension}.{c.key}", [])))
        dimensions[dimension] = GradedDimension(
            score=LEVEL_POINTS[task][len(good)],
            reason=_reason(dimension, checks, met, lost, ledger),
            evidence=[ledger.statements[r].text for r in refs[:MAX_QUOTES]],
            level=len(good),
            refs={c.key: cited.get(f"{dimension}.{c.key}", []) for c in good},
            missing=missing,
        )
    graded = Graded(dimensions, met, lost=list(lost), impossible=impossible)
    _write_texts(graded, checklist, output, cited, ledger, shown)
    asked = ledger.question_rounds()
    direct = {ledger.statements[r].round for r in cited.get("objection_handling.direct", [])}
    graded.answered, graded.questions = len(direct & asked), len(asked)
    graded.live_facts = tuple(
        name for name in FACTS if any(ledger.statements[r].live for r in cited.get(name, []))
    )
    return graded


def _quote(text: str) -> str:
    if len(text) > MAX_QUOTE_CHARS:
        text = text[:MAX_QUOTE_CHARS].rsplit(" ", 1)[0] + " ..."
    return f"“{text}”"


def _reason(
    dimension: str,
    checks: tuple[Check, ...],
    met: set[str],
    lost: Mapping[str, tuple[str, str]],
    ledger: EvidenceLedger,
) -> str:
    """Only what the application knows. "Not found" and not "missing": a checker
    can overlook something, and the founder can't argue with it."""
    shown, absent, refused = [], [], []
    for check in checks:
        name = f"{dimension}.{check.key}"
        why, ref = lost.get(name, ("", ""))
        if name in met:
            shown.append(check.label)
        elif why in (WRONG_SUM, TOO_GENERAL):
            refused.append(f"{check.label}, because {_quote(ledger.statements[ref].text)} {why}")
        else:
            absent.append(check.label)
    parts = [("Shown", ", "), ("Not found", ", "), ("Not counted", "; ")]
    return " ".join(
        f"{title}: {separator.join(labels)}."
        for (title, separator), labels in zip(parts, (shown, absent, refused))
        if labels
    )


def _advice(text: str, shown: list[str]) -> str:
    """The sentences of the model that only advise."""
    return " ".join(
        sentence
        for sentence in split_sentences(text)
        if not _SAYS_WHAT_HAPPENED.search(sentence.replace("’", "'"))
        and not unsupported_in([sentence], shown)
    )


def _write_texts(
    graded: Graded,
    checklist: Mapping[str, tuple[Check, ...]],
    output: ChecklistOutput,
    cited: Mapping[str, list[str]],
    ledger: EvidenceLedger,
    shown: list[str],
) -> None:
    """Strengths, weaknesses and feedback: the fact from here, then the model's
    comment on why it matters or what to do."""
    labels = {f"{d}.{c.key}": c.label for d, checks in checklist.items() for c in checks}

    def add(about: str, comment: str) -> None:
        good = about in graded.met
        fact = f"{'Shown' if good else 'Not found'}: {labels[about]}."
        if good:
            # Each in its own quote marks: they may be from different answers.
            fact = " ".join([fact, *(_quote(ledger.statements[r].text) for r in cited.get(about, [])[:2])])
        (graded.strengths if good else graded.weaknesses).append(f"{fact} {comment}".strip())

    used: set[str] = set()
    for points, wanted in ((output.strengths, True), (output.weaknesses, False)):
        for point in points:
            # A strength has to be about something shown, a weakness about
            # something that wasn't.
            fits = point.about in labels and (point.about in graded.met) is wanted
            comment = _advice(point.text, shown) if fits else ""
            graded.dropped_texts += not comment
            if fits and point.about not in used:
                used.add(point.about)
                add(point.about, comment)
    for texts, good in ((graded.strengths, True), (graded.weaknesses, False)):
        first = next((name for name in labels if (name in graded.met) is good), None)
        if not texts and first:
            add(first, "")
    graded.feedback = _advice(output.feedback or "", shown)
    if not graded.feedback:
        open_check = next((label for name, label in labels.items() if name not in graded.met), None)
        graded.feedback = f"Next time, add this: {open_check}." if open_check else None
    graded.weaknesses += [f"Correct this calculation: {wrong}" for wrong in ledger.wrong_sums()]
