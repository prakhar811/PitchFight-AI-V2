"""Compares rules for who may negotiate after the pitch. Free: sends nothing.

    python -m scripts.compare_deal_eligibility
    python -m scripts.compare_deal_eligibility ../inference/results/scoring-c-heldout.json

Without a file: 15 invented founders. Whether each should get in, and which
sentence shows which check, was decided by hand by the author, so this tests the
rules and not a model. With files: the answers saved there, graded by today's
code. Neither is independent evidence.
"""

import asyncio
import sys
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from app.ai.checklists import PITCH_CHECKS
from app.ai.schemas import (
    ChecklistOutput,
    PitchScoringOutput,
    PitchScoringRequest,
    PromptTask,
    RecentEvent,
)
from app.core.config import settings
from app.models.enums import Difficulty
from app.scoring.checklist import grade
from app.scoring.eligibility import deal_eligibility
from app.scoring.engine import ScoringEngine
from app.scoring.evidence import shown_texts
from app.scoring.ledger import build_ledger
from scripts import evaluate_scoring as runs

FULL_FORM = {
    "startup_name": "BinWise",
    "problem": "Cafes throw away food because nobody tracks what spoils.",
    "target_users": "Owners of independent cafes",
    "solution": "A scale under the bin records what is thrown away and suggests smaller orders.",
    "why_ai": "Other tools can't recognise mixed leftovers.",
    "traction": "14 cafes in a pilot",
    "competitors": "Paper waste logs",
    "ask": "$80k for 7%",
}
THIN_FORM = {
    "startup_name": "BinWise",
    "problem": "Cafes throw away food because nobody tracks what spoils.",
    "target_users": "Owners of independent cafes",
    "solution": "A scale under the bin records what is thrown away and suggests smaller orders.",
    "ask": "$80k for 7%",
}
QUESTIONS = (
    "How much food do cafes really waste?",
    "Who pays, and how much?",
    "Why not just use a paper log?",
    "How do you reach cafes?",
    "What happens when the scale is wrong?",
    "What stops a till maker from copying this?",
)
FORM = {
    "clarity.what": ["P4.1"], "clarity.who": ["P3.1"], "clarity.how": ["P4.1"],
    "problem_understanding.problem": ["P2.1"],
}  # fmt: skip
FULL = FORM | {"market_awareness.rival": ["P7.1"], "differentiation.difference": ["P5.1"]}

# Good sentences per question, and the checks they show. {n} is the question.
NUMBERS = (
    ("We weighed the bins of 14 cafes. They throw away 9% of what they buy.",
     ("problem_understanding.proof", "problem_understanding.effect", "problem_understanding.depth",
      "objection_handling.backed")),
    ("The cafe pays $45 a month.", ("business_model.payer", "business_model.price",
                                    "objection_handling.backed")),
    ("Staff fill in a paper log for 4 days and then stop. Our scale needs no staff time.",
     ("market_awareness.rival", "market_awareness.rival_detail", "differentiation.benefit",
      "differentiation.proof", "objection_handling.backed")),
    ("Two coffee roasters introduce us to the 300 cafes they deliver to.",
     ("market_awareness.segment", "market_awareness.size", "objection_handling.backed")),
    ("It asks the barista to confirm, which happens 1 time in 20.", ("objection_handling.backed",)),
    ("They would need 60,000 labelled photos of leftovers, which took us a year.",
     ("differentiation.lasting", "objection_handling.backed")),
)  # fmt: skip
PLAIN = (
    ("Owners told us they guess their orders and throw away milk and pastry every evening.",
     ("problem_understanding.effect", "problem_understanding.depth")),
    ("The owner would pay monthly, because the owner also pays for the wasted food.",
     ("business_model.payer",)),
    ("A paper log needs somebody to write, and nobody does during the rush.",
     ("market_awareness.rival", "market_awareness.rival_detail", "differentiation.benefit")),
    ("We start with the cafes our roaster delivers to.", ("market_awareness.segment",)),
    ("The barista sees the guess and can correct it.", ()),
    ("A till only sees what is sold, not what is thrown away.", ("differentiation.lasting",)),
)  # fmt: skip
EMPTY = "That is a great question, and our vision is to transform how cafes work."
REFUSED = "I don't know that."


@dataclass(frozen=True)
class Founder:
    level: str
    should_negotiate: bool
    form: dict[str, str]
    # One letter per question: N a fact, P plain, E empty words, X a refusal,
    # M empty words that the model wrongly cites as a direct answer.
    answers: str


FOUNDERS = {
    "good form, empty words": Founder("weak", False, FULL_FORM, "EEEEEE"),
    "good form, refuses everything": Founder("weak", False, FULL_FORM, "XXXXXX"),
    "good form, one plain answer": Founder("weak", False, FULL_FORM, "XXPXXX"),
    "good form, only names a price": Founder("weak", False, FULL_FORM, "ENEXXX"),
    "good form, empty words, model fooled once": Founder("weak", False, FULL_FORM, "EEMEEE"),
    "good form, empty words, model fooled twice": Founder("weak", False, FULL_FORM, "EMEEME"),
    "thin form, empty words": Founder("weak", False, THIN_FORM, "EEEEEE"),
    "half plain answers, no numbers": Founder("average", True, FULL_FORM, "PPPXEX"),
    "two facts, rest avoided": Founder("average", True, FULL_FORM, "NNXXEX"),
    "one fact, one plain answer": Founder("average", True, FULL_FORM, "PNXEXX"),
    "thin form, half plain answers": Founder("average", True, THIN_FORM, "PPPXEX"),
    "thin form, two facts, two plain": Founder("average", True, THIN_FORM, "NNPPXX"),
    "facts throughout": Founder("strong", True, FULL_FORM, "NNNNNN"),
    "thin form, facts throughout": Founder("strong", True, THIN_FORM, "NNNNNN"),
    "no numbers yet, plain throughout": Founder("strong", True, FULL_FORM, "PPPPPP"),
}


@dataclass(frozen=True)
class Seen:
    """What a rule may look at."""

    score: Decimal
    answered: int
    questions: int
    facts: tuple[str, ...]
    shown: int  # checks met by a sentence from the conversation

    @property
    def share(self) -> float:
        return self.answered / self.questions if self.questions else 0.0


RULES: dict[str, Callable[[Seen], bool]] = {
    "score 40 (today)": lambda s: s.score >= 40,
    "score 50": lambda s: s.score >= 50,
    "score 60": lambda s: s.score >= 60,
    "score 40, a third answered": lambda s: s.score >= 40 and s.share >= 1 / 3,
    "score 40, half answered": lambda s: s.score >= 40 and s.share >= 1 / 2,
    "score 40, one fact said": lambda s: s.score >= 40 and bool(s.facts),
    "score 40, two facts said": lambda s: s.score >= 40 and len(s.facts) >= 2,
    "answers and facts, no score": lambda s: deal_eligibility(
        Decimal(100), s.answered, s.questions, s.facts
    ).eligible,
    "chosen: score 40, and answers or facts": lambda s: deal_eligibility(
        s.score, s.answered, s.questions, s.facts
    ).eligible,
}


def _play(founder: Founder) -> Seen:
    events, cites = [], {k: list(v) for k, v in (FULL if founder.form is FULL_FORM else FORM).items()}
    for n, (question, kind) in enumerate(zip(QUESTIONS, founder.answers, strict=True), 1):
        text, checks = {"N": NUMBERS[n - 1], "P": PLAIN[n - 1]}.get(
            kind, (REFUSED if kind == "X" else "We care a great deal about this." if kind == "M" else EMPTY, ())
        )
        events += [
            RecentEvent(role="assistant", event_type="judge_question", content=question, round=n),
            RecentEvent(role="user", event_type="founder_answer", content=text, round=n),
        ]
        sentences = [f"A{n}.{i + 1}" for i in range(text.count(". ") + 1)]
        for check in checks:
            cites.setdefault(check, []).extend(sentences)
        if kind in "NPM":
            cites.setdefault("objection_handling.direct", []).append(f"A{n}.1")
        if kind in "NP":
            cites.setdefault("clarity.plain", []).append(f"A{n}.1")
    request = PitchScoringRequest(
        judge_config_version="skeptical_vc-v1", difficulty=Difficulty.JUDGE,
        pitch_snapshot=founder.form, current_phase="PITCH_BATTLE", recent_events=events,
    )  # fmt: skip
    output = ChecklistOutput.model_validate(
        {"dimensions": {
            name: {"checks": {c.key: cites.get(f"{name}.{c.key}", []) for c in checks if not c.decided}}
            for name, checks in PITCH_CHECKS.items()
        }}
    )  # fmt: skip
    graded = grade(PromptTask.PITCH_CHECKLIST, output, build_ledger(request), shown_texts(request))
    score = ScoringEngine.score_pitch(PitchScoringOutput(dimensions=dict(graded.dimensions))).overall_score
    shown = sum(
        any(r.startswith("A") for r in refs) for d in graded.dimensions.values() for refs in d.refs.values()
    )
    return Seen(score, graded.answered, graded.questions, graded.live_facts, shown)


def _report(seen: list[tuple[str, str, bool | None, Seen]]) -> None:
    for name, level, wanted, s in seen:
        letters = "".join("y" if rule(s) else "-" for rule in RULES.values())
        mark = {True: "in", False: "out", None: "?"}[wanted]
        print(
            f"{level:8}{mark:4}{letters}  {s.score:>6}  {s.answered}/{s.questions} answered, "
            f"{len(s.facts)} facts, {s.shown} checks live  {name}"
        )
    print()
    for index, (name, rule) in enumerate(RULES.items(), 1):
        counts = [
            f"{level} {sum(rule(s) for _, n, _, s in seen if n == level)}"
            f"/{sum(n == level for _, n, _, _ in seen)}"
            for level in ("weak", "average", "strong")
        ]
        print(f"{index}. {name:42} let in: {', '.join(counts)}")


async def _saved(path: Path) -> list[tuple[str, str, bool | None, Seen]]:
    levels = {"claims without proof": "weak", "incomplete answers": "weak", "weak": "weak",
              "average": "average", "wrong arithmetic": "average", "strong": "strong"}  # fmt: skip
    found = []
    for row in runs.read_rows(path):
        if row["kind"] != "pitch" or not row["raw"]:
            continue
        again = await runs._run(runs._Saved(row), "pitch", row["case"])
        level = str(again.get("level") or levels[row["case"]]).replace("middle", "average")
        decided = again["coaching"]["deal_eligibility"]
        shown = sum(
            any(r.startswith("A") for r in refs)
            for d in again["dimensions"].values() for refs in d["refs"].values()
        )  # fmt: skip
        found.append((row["case"], level, level != "weak", Seen(
            Decimal(str(again["score"])), decided["answered"], decided["questions"],
            tuple(decided["facts"]), shown,
        )))  # fmt: skip
    return found


async def main() -> None:
    settings.GROUNDED_AI = True
    files = [Path(name) for name in sys.argv[1:]]
    if files:
        _report([line for path in files for line in await _saved(path)])
    else:
        _report([(name, f.level, f.should_negotiate, _play(f)) for name, f in FOUNDERS.items()])


if __name__ == "__main__":
    asyncio.run(main())
