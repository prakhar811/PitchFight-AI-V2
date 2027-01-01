"""The evaluation's own arithmetic, and that its saved answers can be reused."""

import json

import pytest

from app.models.enums import Difficulty
from scripts import evaluate_orchestrator, evaluate_scoring
from scripts.evaluate_scoring import (
    CASES,
    DEALS,
    _run,
    _Saved,
    describe_run,
    measure,
    read_rows,
)


def _deal_row(case: str, score: float) -> dict:
    return {
        "kind": "deal", "case": case, "result": "ok", "attempts": 1, "score": score,
        "dimensions": {"anchoring": {"score": score}}, "coaching": {},
        "quotes_given": 1, "quotes_real": 1,
    }  # fmt: skip


def test_ordering_compares_every_better_case_with_every_worse_one() -> None:
    rows = [
        _deal_row("negotiated well, agreed", 70),
        _deal_row("negotiated well, rejected", 40),
        _deal_row("one number, small step, agreed", 50),
        _deal_row("gave in at once, agreed", 20),
        _deal_row("gave in at once, agreed", 30),
    ]
    deal = measure(rows)["deal"]
    assert deal["ordering"]["right_pairs"] == "4/5"
    assert deal["ordering"]["wrong_pairs"] == [
        "negotiated well, rejected (40.0) <= one number, small step, agreed (50.0)"
    ]
    assert deal["ordering"]["lowest_strong_minus_highest_weak"] == 15
    assert deal["largest_spread_of_one_case"] == 10


def test_equal_scores_are_not_separated() -> None:
    rows = [_deal_row("negotiated well, agreed", 23.33), _deal_row("gave in at once, agreed", 23.33)]
    assert measure(rows)["deal"]["ordering"]["right_pairs"] == "0/1"


def test_cases_cover_every_level_and_include_held_out_ones() -> None:
    assert {case.level for case in DEALS.values()} == {"strong", "middle", "weak"}
    assert sum(case.held_out for case in DEALS.values()) == 3
    assert len(CASES) == 43


async def test_every_case_runs_and_its_answer_can_be_replayed() -> None:
    from app.ai.providers import FakeModelClient

    for kind, name in dict.fromkeys(CASES):
        row = await _run(FakeModelClient(), kind, name)
        assert row["result"] == "ok", row
        again = await _run(_Saved(row), kind, name)
        assert again["raw"] == row["raw"]
        assert again.get("score") == row.get("score")


@pytest.mark.parametrize("wrap", [False, True])
def test_old_and_new_result_files_are_read(tmp_path, wrap) -> None:
    rows = [{"kind": "deal"}]
    file = tmp_path / "run.json"
    file.write_text(json.dumps({"rows": rows} if wrap else rows), encoding="utf-8")
    assert read_rows(file) == rows


def test_a_run_names_its_model_and_prompts_but_no_credentials() -> None:
    run = describe_run("some-model", "nvidia")
    assert run["model"] == "some-model"
    assert set(run["system_prompt_sha256"]) == {"PITCH_SCORING", "DEAL_SCORING", "DEAL_NEGOTIATION"}
    assert not any("key" in name.lower() or "url" in name.lower() for name in run)


def test_topic_check_agrees_with_reading_the_live_questions() -> None:
    """Both were asked in the Phase 13 check, with the right tag."""
    on_topic = evaluate_orchestrator._on_topic
    assert not on_topic("Moat", "How many of those 9,000 have trucks small enough to use your sensors?")
    assert not on_topic("Why Now", "Why does AI do better than just checking door-open alerts?")
    assert on_topic("Moat", "What stops Samsara from copying this in a quarter?")
    assert on_topic("Why Now", "What changed recently that makes this possible?")


def test_evaluations_use_invented_pitches_at_a_fixed_difficulty() -> None:
    assert evaluate_scoring._shared({}, "DEAL")["difficulty"] is Difficulty.JUDGE
