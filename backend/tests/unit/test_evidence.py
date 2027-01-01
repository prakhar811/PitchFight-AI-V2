"""Evidence must be the founder's own words, from this simulation."""

import pytest

from app.ai.schemas import DimensionEvaluation, PitchScoringRequest, RecentEvent
from app.models.enums import Difficulty
from app.scoring.evidence import (
    dimensions_without_evidence,
    evidence_sources,
    founder_texts,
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
