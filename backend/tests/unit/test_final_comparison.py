"""The final comparison (Phase 16.3) without a model: cases, sheets, request limit."""

import csv
import json

from scripts import evaluate_scoring as runs
from scripts import heldout_cases as earlier
from scripts import heldout_cases_163 as final
from scripts import review_sheet


def test_cases_are_new_and_balanced() -> None:
    for group in ("PITCHES", "DEALS", "DECISIONS"):
        assert not getattr(final, group).keys() & getattr(earlier, group).keys()
        assert not getattr(final, group).keys() & getattr(runs, group).keys()
    for cases in (final.PITCHES, final.DEALS):
        assert sorted(c.level for c in cases.values()) == ["middle"] * 3 + ["strong"] * 3 + ["weak"] * 3
    said = {a for c in earlier.PITCHES.values() for a in c.answers}
    assert not said & {a for c in final.PITCHES.values() for a in c.answers}


def test_plan_needs_132_requests() -> None:
    assert sum(map(len, runs.FINAL_ROUNDS)) * 2 == 132


def test_sheet_for_the_reviewer_gives_nothing_away(tmp_path) -> None:
    review_sheet.write(tmp_path)
    text = (tmp_path / "conversations.md").read_text(encoding="utf-8")
    assert not any(name in text for name in [*final.PITCHES, *final.DEALS] if ":" in name or "," in name)
    assert "weak" not in text and "strong" not in text
    with (tmp_path / "answers.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows and all(row["answer"] == "" and row["case"].startswith("Case ") for row in rows)
    assert not any("weak" in row["question"] for row in rows if row["question_id"] != "level")
    labels = review_sheet.read_answers(tmp_path / "author-labels.csv")
    assert len(labels) == len(rows)
    assert labels == {(case, id_): answer for case, id_, _, answer in review_sheet.questions()}


def test_agreement_counts_differences(tmp_path, capsys) -> None:
    review_sheet.write(tmp_path)
    sheet = tmp_path / "author-labels.csv"
    case = review_sheet.case_numbers()["pitch/uniforms"]
    lines = [
        line.replace(",strong", ",weak") if line.startswith(f"{case},level") else line
        for line in sheet.read_text(encoding="utf-8-sig").splitlines()
    ]
    sheet.write_text("\n".join(lines), encoding="utf-8-sig")
    result = tmp_path / "run.json"
    row = {"kind": "pitch", "case": "uniforms", "score": 80, "eligible": False, "met": []}
    result.write_text(json.dumps({"rows": [row]}), encoding="utf-8")
    review_sheet.compare(sheet, [result])
    out = capsys.readouterr().out
    assert "level: 17/18 (94%)" in out and "pitch/uniforms, level: reviewer weak, other strong" in out
    assert "negotiate: 0/1" in out


async def test_both_sides_take_turns_and_share_one_limit(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(runs, "FINAL_ROUNDS", [[("pitch", "uniforms")], [("pitch", "uniforms")]])
    monkeypatch.setattr(runs.settings, "GROUNDED_AI", False)
    out = tmp_path / "x.json"
    monkeypatch.setattr("sys.argv", ["x", "--compare", "--max-requests", "3", "--output", str(out)])
    assert await runs.main() == 1  # the fourth request was not sent
    old, grounded = (json.loads((tmp_path / f"x-{n}.json").read_text("utf-8")) for n in ("old", "grounded"))
    assert [r["id"] for r in old["rows"]] == ["pitch/uniforms#1", "pitch/uniforms#2"]
    assert [r["result"] for r in old["rows"]] == ["ok", "no response"]
    assert [r["result"] for r in grounded["rows"]] == ["ok", "ok"]
    assert (old["run"]["grounded"], grounded["run"]["grounded"]) == (False, True)
    assert old["run"]["requests_sent"] + grounded["run"]["requests_sent"] == 3
    assert old["run"]["code_sha256"] == grounded["run"]["code_sha256"] == runs.code_hash()
