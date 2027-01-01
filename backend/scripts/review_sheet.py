"""Lets a person label the final cases without seeing the author's labels. Free.

    python -m scripts.review_sheet write ../inference/review/phase-16-3
    python -m scripts.review_sheet compare ../inference/review/phase-16-3/my-answers.csv
    python -m scripts.review_sheet compare my-answers.csv ../inference/results/final-grounded.json

`write` makes three files: conversations.md to read, answers.csv to fill in, and
author-labels.csv, which the reviewer opens only after finishing. `compare`
reports how often the reviewer agrees with the author, and with a live run.
"""

import csv
import hashlib
import json
import sys
from collections.abc import Iterator
from pathlib import Path

from app.ai.checklists import DEAL_CHECKS, PITCH_CHECKS
from scripts import heldout_cases_163 as final

LEVELS = {"strong": "strong", "middle": "average", "weak": "weak"}
COLUMNS = ["case", "question_id", "question", "answer"]
ASKS = {
    f"{dimension}.{check.key}": check.asks or check.label
    for checklist in (PITCH_CHECKS, DEAL_CHECKS)
    for dimension, checks in checklist.items()
    for check in checks
}
ASKS |= {
    "objection_handling.half": "answers at least half of the judge's questions directly",
    "objection_handling.nearly_all": "answers at least 80% of the judge's questions directly",
    "anchoring.kept": "names terms of their own again after the judge's first counter-offer",
    "concession_control.not_at_once": "negotiates instead of giving in, pleading or changing the subject",
    "concession_control.protected": "gets a better result than the judge's first counter-offer, or holds "
    "their position for a reason",
    "evidence.several": "uses more than one fact besides the terms themselves",
}


def questions() -> Iterator[tuple[str, str, str, str]]:
    """Case, question id, question, and the author's answer."""
    for kind, cases in (("pitch", final.PITCHES), ("deal", final.DEALS)):
        for name, case in cases.items():  # type: ignore[attr-defined]
            title = f"{kind}/{name}"
            skill = "pitch and answer" if kind == "pitch" else "negotiate"
            yield title, "level", f"How well did the founder {skill}? strong, average or weak", LEVELS[case.level]
            if kind == "pitch":
                verdict = "yes" if case.negotiate else "no"
                yield title, "negotiate", "Did they give the judge enough to start a negotiation? yes or no", verdict
            for check in sorted(case.shown + case.absent):
                answer = "yes" if check in case.shown else "no"
                yield title, check, f"The founder {ASKS[check].split('. ')[0]}. yes or no", answer


def conversations() -> str:
    lines = [
        "# Conversations to label",
        "",
        "Invented startups. Read a conversation, then fill in the `answer` column of `answers.csv`. Judge "
        "only what the founder wrote. Nobody checked the figures, so a specific number counts. Please "
        "leave `author-labels.csv` closed until you are done.",
    ]
    in_order = [(title.partition("/")[::2], number) for title, number in case_numbers().items()]
    for (kind, name), number in in_order:
        if kind != "pitch":
            continue
        case = final.PITCHES[name]
        lines += ["", f"## {number}: pitch", ""]
        lines += [f"- **{key.replace('_', ' ')}:** {value}" for key, value in case.pitch.items()]
        for question, answer in zip(case.questions, case.answers, strict=True):
            lines += ["", f"**Judge:** {question}", "", f"**Founder:** {answer}"]
    for (kind, name), number in in_order:
        if kind != "deal":
            continue
        deal = final.DEALS[name]
        lines += ["", f"## {number}: negotiation", ""]
        lines += [f"{deal.pitch['startup_name']}: {deal.pitch['solution']} Asks for {deal.pitch['ask']}."]
        for who, text, *_ in deal.turns:
            lines += ["", f"**{who.capitalize()}:** {text}"]
    return "\n".join(lines) + "\n"


def case_numbers() -> dict[str, str]:
    """Names such as "linen, all slogans" would give the answer away, and so
    would the order of the file. The shuffle is the same every time."""
    names = [
        name
        for kind, cases in (("pitch", final.PITCHES), ("deal", final.DEALS))
        for name in sorted(
            (f"{kind}/{case}" for case in cases),
            key=lambda name: hashlib.sha256(name.encode()).hexdigest(),
        )
    ]
    return {name: f"Case {number:02}" for number, name in enumerate(names, 1)}


def write(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "conversations.md").write_text(conversations(), encoding="utf-8")
    numbers = case_numbers()
    for file, filled in (("answers.csv", False), ("author-labels.csv", True)):
        # utf-8-sig, or Excel garbles the currency signs.
        with (folder / file).open("w", encoding="utf-8-sig", newline="") as out:
            sheet = csv.writer(out)
            sheet.writerow(COLUMNS)
            for case, id_, question, answer in sorted(questions(), key=lambda q: numbers[q[0]]):
                sheet.writerow([numbers[case], id_, question, answer if filled else ""])
    print(f"{sum(1 for _ in questions())} questions about {len(numbers)} cases")


def read_answers(path: Path) -> dict[tuple[str, str], str]:
    names = {number: case for case, number in case_numbers().items()}
    with path.open(encoding="utf-8-sig", newline="") as file:
        return {
            (names[row["case"]], row["question_id"]): row["answer"].strip().lower()
            for row in csv.DictReader(file)
            if row["answer"].strip()
        }


def _agreement(title: str, pairs: list[tuple[str, str, str, str]]) -> None:
    """Pairs of: case, question, the reviewer's answer, the other answer."""
    print(title)
    for kind in ("level", "negotiate", "checks"):
        mine = [p for p in pairs if (p[1] if p[1] in ("level", "negotiate") else "checks") == kind]
        if mine:
            same = sum(p[2] == p[3] for p in mine)
            print(f"  {kind}: {same}/{len(mine)} ({same / len(mine):.0%})")
    for case, question, reviewer, other in sorted({p for p in pairs if p[2] != p[3]}):
        print(f"    {case}, {question}: reviewer {reviewer}, other {other}")


def compare(answers: Path, results: list[Path]) -> None:
    theirs = read_answers(answers)
    _agreement(
        "Reviewer and author",
        [(c, q, theirs[c, q], answer) for c, q, _, answer in questions() if (c, q) in theirs],
    )
    for path in results:
        pairs = []
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            case = f"{row['kind']}/{row['case']}"
            for (name, question), answer in theirs.items():
                if name != case or "score" not in row:
                    continue
                if question == "negotiate" and "eligible" in row:
                    pairs.append((case, question, answer, "yes" if row["eligible"] else "no"))
                elif "." in question and "met" in row:
                    pairs.append((case, question, answer, "yes" if question in row["met"] else "no"))
        _agreement(f"Reviewer and {path.stem}", pairs)


if __name__ == "__main__":
    command, target, *rest = sys.argv[1:] or ["", ""]
    if command == "write":
        write(Path(target))
    elif command == "compare":
        compare(Path(target), [Path(name) for name in rest])
    else:
        raise SystemExit(__doc__)
