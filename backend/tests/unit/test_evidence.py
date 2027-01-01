"""Evidence must be the founder's own words, from this simulation."""

import pytest

from app.ai.schemas import (
    DimensionEvaluation,
    PitchScoringOutput,
    PitchScoringRequest,
    RecentEvent,
)
from app.models.enums import Difficulty
from app.scoring.evidence import (
    dimensions_without_evidence,
    evidence_sources,
    founder_texts,
    shown_texts,
    unsupported_claims,
    verified_quotes,
)

SOURCES = [
    "112 of 300, so 37%. We don't track churn yet.",
    "Competitors: Notion, Google Calendar",
]


@pytest.mark.parametrize(
    ("evidence", "kept"),
    [
        ("112 of 300, so 37%", "112 of 300, so 37%"),
        ("We don’t track CHURN", "We don’t track CHURN"),
        ('"112 of 300, so 37%" retention in week four', "112 of 300, so 37%"),
        ("Competitors: Notion, Google Calendar", "Competitors: Notion, Google Calendar"),
        ("112 of 300 ... track churn yet", "112 of 300 ... track churn yet"),
        ('We don\'t track churn yet."]},', "We don't track churn yet."),  # seen live
        ("112 of 300, so 73%", None),  # changed number
        ("12 of 300", None),  # part of another number
        ("we track churn", None),  # changed meaning
        ("churn", None),  # one word proves nothing
        ("No quoted differentiator from the founder.", None),
        ("", None),
    ],
)
def test_only_real_quotes_are_kept(evidence, kept) -> None:
    assert verified_quotes([evidence], SOURCES) == ([kept] if kept else [])


def _request(**overrides) -> PitchScoringRequest:
    return PitchScoringRequest(
        judge_config_version="skeptical_vc-v1",
        difficulty=Difficulty.JUDGE,
        pitch_snapshot={"traction": "300 signups", "competitors": "Notion"},
        current_phase="PITCH_BATTLE",
        recent_events=[
            RecentEvent(role="assistant", content="You have 9 million users?"),
            RecentEvent(role="user", content="We have 500 paying users."),
        ],
        **overrides,
    )


def test_sources_are_the_pitch_and_the_founder_never_the_judge() -> None:
    assert founder_texts(_request()) == ["300 signups", "Notion", "We have 500 paying users."]
    sources = evidence_sources(_request())
    assert verified_quotes(["500 paying users", "Traction: 300 signups"], sources)
    assert not verified_quotes(["9 million users"], sources)


def test_a_quote_from_another_simulation_is_dropped() -> None:
    assert not verified_quotes(["our margin is 73%"], evidence_sources(_request()))


def test_only_good_scores_need_evidence() -> None:
    def dimension(score, evidence):
        return DimensionEvaluation(score=score, reason="r", evidence=evidence)

    assert dimensions_without_evidence(
        {"a": dimension(50, []), "b": dimension(51, []), "c": dimension(90, ["500 users"])}
    ) == ["b"]


def _claims(reason: str, **overrides) -> list[str]:
    output = PitchScoringOutput(dimensions={"clarity": DimensionEvaluation(score=40, reason=reason)})
    return unsupported_claims(output, shown_texts(_request(**overrides)))


@pytest.mark.parametrize(
    ("reason", "found"),
    [
        ("The founder cites 500 paying users and 300 signups.", []),
        ("The judge's 9 million was never answered.", []),
        ("They gave 2 of 3 facts.", []),  # a count
        ('The founder said "500 paying users".', []),
        ('They "have the 500 paying users" already.', []),  # bent to fit the sentence
        ("Only 120 of them pay.", ["120"]),
        ("Retention of 37% is unexplained.", ["37"]),
        ('The founder claims "everyone is a customer".', ['"everyone is a customer"']),
        ("No support, so the score is 35 out of 100.", []),
    ],
)
def test_numbers_and_quotes_in_a_reason_must_come_from_the_material(reason, found) -> None:
    assert _claims(reason) == found


def test_checked_results_and_other_spellings_are_not_new_numbers() -> None:
    assert _claims("It is $960, not $9,600.", number_checks=["48 x $20 is 960, not 9,600."]) == []
    assert _claims("They ask for $25,000.", number_checks=["$25k"]) == []
