"""Pure unit tests for SimulationWorkflowService's internal logic: answer
quality classification and attack-tag/battle-progression decisions. No
database, no model client, no FastAPI."""

import json
from pathlib import Path

import pytest

import app
from app.services.simulation_workflow_service import (
    ATTACK_TAGS_BY_PERSONA,
    MAX_ATTEMPTS_PER_ATTACK_TAG,
    _count_asked_tag,
    _decide_next_battle_action,
    _persona_type_from_judge_config_version,
    _pick_next_attack_tag,
    _question_answered_by,
    classify_answer_quality,
)

# ---------------------------------------------------------------------------
# classify_answer_quality
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("answer", ["", "ok", "sure", "idk", "no", "yes fine"])
def test_short_or_filler_answers_are_non_answer(answer: str) -> None:
    assert classify_answer_quality(answer) == "non_answer"


def test_answer_with_percentage_is_strong() -> None:
    assert classify_answer_quality("We grew 40% month over month with real users.") == "strong"


def test_answer_with_dollar_amount_is_strong() -> None:
    assert classify_answer_quality("We charge $10 per month per customer.") == "strong"


def test_answer_with_validation_keyword_is_strong() -> None:
    assert classify_answer_quality("We interviewed 20 students before building this.") == "strong"


def test_short_answer_without_signals_is_weak() -> None:
    assert classify_answer_quality("It is a good product for everyone.") == "weak"


def test_longer_answer_without_signals_is_partial() -> None:
    assert classify_answer_quality(
        "We built this because people kept asking for a better way to plan their week."
    ) == "partial"


# ---------------------------------------------------------------------------
# _persona_type_from_judge_config_version
# ---------------------------------------------------------------------------


def test_persona_type_parsed_from_judge_config_version() -> None:
    assert _persona_type_from_judge_config_version("skeptical_vc-v1") == "skeptical_vc"
    assert _persona_type_from_judge_config_version("technical_judge-v1") == "technical_judge"


# ---------------------------------------------------------------------------
# _pick_next_attack_tag
# ---------------------------------------------------------------------------


def test_pick_next_attack_tag_prefers_untried_tag() -> None:
    tag = _pick_next_attack_tag("skeptical_vc", {}, [])
    assert tag == "Market Size"


def test_pick_next_attack_tag_skips_attempted_tags() -> None:
    tag = _pick_next_attack_tag("skeptical_vc", {"Market Size": 1}, [])
    assert tag == "Moat"


def test_pick_next_attack_tag_avoids_completed_tags_when_all_attempted() -> None:
    all_tags = ["Market Size", "Moat", "Retention", "Revenue Logic", "First 100 Users", "Why Now",
                "Competition", "Defensibility"]
    attempts = {tag: 1 for tag in all_tags}
    completed = all_tags[:-1]  # everything except "Defensibility"
    tag = _pick_next_attack_tag("skeptical_vc", attempts, completed)
    assert tag == "Defensibility"


def test_pick_next_attack_tag_unknown_persona_uses_default_pool() -> None:
    tag = _pick_next_attack_tag("some_unknown_persona", {}, [])
    assert tag == "General Pressure"


# ---------------------------------------------------------------------------
# _decide_next_battle_action
# ---------------------------------------------------------------------------


def test_strong_answer_advances_to_a_new_tag() -> None:
    action, next_tag, attempts, completed = _decide_next_battle_action(
        "skeptical_vc", "Market Size", {"Market Size": 1}, [], "strong"
    )
    assert action == "advance"
    assert next_tag == "Moat"
    assert "Market Size" in completed
    assert attempts["Moat"] == 1


def test_weak_answer_follows_up_on_same_tag_below_attempt_limit() -> None:
    action, next_tag, attempts, completed = _decide_next_battle_action(
        "skeptical_vc", "Market Size", {"Market Size": 1}, [], "weak"
    )
    assert action == "follow_up"
    assert next_tag == "Market Size"
    assert attempts["Market Size"] == 2
    assert completed == []


def test_weak_answer_advances_once_attempt_limit_reached() -> None:
    attempts_in = {"Market Size": MAX_ATTEMPTS_PER_ATTACK_TAG}
    action, next_tag, _attempts, completed = _decide_next_battle_action(
        "skeptical_vc", "Market Size", attempts_in, [], "weak"
    )
    assert action == "advance"
    assert next_tag == "Moat"
    assert "Market Size" in completed


def test_non_answer_follows_up_same_as_weak() -> None:
    action, next_tag, _, _ = _decide_next_battle_action(
        "skeptical_vc", "Market Size", {"Market Size": 1}, [], "non_answer"
    )
    assert action == "follow_up"
    assert next_tag == "Market Size"


def test_decide_next_battle_action_does_not_mutate_input_dicts() -> None:
    attempts_in = {"Market Size": 1}
    completed_in: list[str] = []
    _decide_next_battle_action("skeptical_vc", "Market Size", attempts_in, completed_in, "strong")
    assert attempts_in == {"Market Size": 1}
    assert completed_in == []


@pytest.mark.parametrize(
    ("planned", "asked", "expected"),
    [
        ("Moat", "Moat", {"Market Size": 1, "Moat": 1}),
        ("Moat", "Market Size", {"Market Size": 2}),  # back to an old topic
        ("Moat", "Retention", {"Market Size": 1, "Retention": 1}),  # ahead to a new one
        ("Market Size", "Moat", {"Moat": 2}),
    ],
)
def test_the_attempt_goes_to_the_tag_actually_asked(planned, asked, expected) -> None:
    attempts = {"Market Size": 1, "Moat": 1}
    assert _count_asked_tag(attempts, planned, asked) == expected
    assert attempts == {"Market Size": 1, "Moat": 1}


# ---------------------------------------------------------------------------
# What the workflow hands to the AI layer
# ---------------------------------------------------------------------------


def test_attack_tags_match_the_canonical_vocabulary() -> None:
    resource = Path(app.__file__).parent / "resources" / "attack_tags.json"
    canonical = json.loads(resource.read_text(encoding="utf-8"))
    for persona, tags in ATTACK_TAGS_BY_PERSONA.items():
        assert list(tags) == canonical[persona]


def test_retried_answer_is_matched_to_its_question() -> None:
    events = [
        {"event_type": "judge_question", "content": "Q1"},
        {"event_type": "founder_answer", "content": "A1"},
        {"event_type": "judge_followup", "content": "Q2"},
        {"event_type": "founder_answer", "content": "A2"},
    ]
    assert _question_answered_by("A1", events) == "Q1"
    assert _question_answered_by(" A2 ", events) == "Q2"
    assert _question_answered_by("never said", events) is None
    assert _question_answered_by("A1", events[1:]) is None  # question out of range
