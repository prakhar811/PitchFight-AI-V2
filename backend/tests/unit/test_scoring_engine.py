"""ScoringEngine tests: pure deterministic math. No model calls, no
database — every case constructs a PitchScoringOutput/DealScoringOutput by
hand and asserts on ScoringEngine's numeric result."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.ai.schemas import DealScoringOutput, PitchScoringOutput
from app.scoring.engine import (
    DEAL_DIMENSION_WEIGHTS,
    DEAL_RUBRIC_VERSION,
    FINAL_BASIS_PITCH_AND_DEAL,
    FINAL_BASIS_PITCH_ONLY,
    FINAL_DEAL_WEIGHT,
    FINAL_PITCH_WEIGHT,
    PITCH_DIMENSION_WEIGHTS,
    PITCH_RUBRIC_VERSION,
    InvalidRubricError,
    MissingDimensionError,
    ScoringEngine,
    UnexpectedDimensionError,
)

PITCH_DIMENSIONS_ALL_60 = {
    "clarity": {"score": 60, "reason": "ok", "evidence": []},
    "problem_understanding": {"score": 60, "reason": "ok", "evidence": []},
    "market_awareness": {"score": 60, "reason": "ok", "evidence": []},
    "differentiation": {"score": 60, "reason": "ok", "evidence": []},
    "business_model": {"score": 60, "reason": "ok", "evidence": []},
    "objection_handling": {"score": 60, "reason": "ok", "evidence": []},
}

DEAL_DIMENSIONS_ALL_60 = {
    "anchoring": {"score": 60, "reason": "ok", "evidence": []},
    "evidence": {"score": 60, "reason": "ok", "evidence": []},
    "concession_control": {"score": 60, "reason": "ok", "evidence": []},
    "alternatives": {"score": 60, "reason": "ok", "evidence": []},
    "value_articulation": {"score": 60, "reason": "ok", "evidence": []},
    "closing": {"score": 60, "reason": "ok", "evidence": []},
}


def _pitch_output(dimensions: dict, **overrides) -> PitchScoringOutput:
    return PitchScoringOutput(dimensions=dimensions, **overrides)


def _deal_output(dimensions: dict, **overrides) -> DealScoringOutput:
    return DealScoringOutput(dimensions=dimensions, **overrides)


# ---------------------------------------------------------------------------
# PITCH
# ---------------------------------------------------------------------------


def test_pitch_uniform_scores_produce_that_same_overall_score() -> None:
    # Weighted average of six 60s (any weights) is still exactly 60 —
    # this exercises the weighting math without it being a no-op check.
    output = _pitch_output(PITCH_DIMENSIONS_ALL_60)
    result = ScoringEngine.score_pitch(output)
    assert result.overall_score == Decimal("60.00")
    assert result.overall_label == "Solid"
    assert result.rubric_version == PITCH_RUBRIC_VERSION


def test_pitch_weighted_total_matches_hand_computed_value() -> None:
    dims = dict(PITCH_DIMENSIONS_ALL_60)
    dims["problem_understanding"] = {"score": 100, "reason": "great", "evidence": ["50 users"]}
    dims["differentiation"] = {"score": 0, "reason": "none", "evidence": []}
    output = _pitch_output(dims)
    result = ScoringEngine.score_pitch(output)

    # weights: clarity15 pu20 ma15 diff20 bm15 oh15 = 100
    # score*weight: 60*15 + 100*20 + 60*15 + 0*20 + 60*15 + 60*15 = 900+2000+900+0+900+900=5600
    # total/100 = 56.00
    assert result.overall_score == Decimal("56.00")
    assert result.overall_label == "Solid"
    assert result.dimensions["problem_understanding"]["weight"] == 20.0
    assert result.dimensions["problem_understanding"]["evidence"] == ["50 users"]


def test_pitch_llm_total_field_is_ignored_if_present() -> None:
    # PitchScoringOutput has no "total"/"overall" field at all — an extra
    # key from the model is dropped by Pydantic's default extra="ignore".
    output = PitchScoringOutput.model_validate(
        {"dimensions": PITCH_DIMENSIONS_ALL_60, "total": 999, "overall": 999}
    )
    result = ScoringEngine.score_pitch(output)
    assert result.overall_score == Decimal("60.00")


def test_pitch_missing_dimension_rejected() -> None:
    dims = dict(PITCH_DIMENSIONS_ALL_60)
    del dims["objection_handling"]
    output = _pitch_output(dims)
    with pytest.raises(MissingDimensionError):
        ScoringEngine.score_pitch(output)


def test_pitch_unexpected_dimension_rejected() -> None:
    dims = dict(PITCH_DIMENSIONS_ALL_60)
    dims["extra_made_up_dimension"] = {"score": 50, "reason": "?", "evidence": []}
    output = _pitch_output(dims)
    with pytest.raises(UnexpectedDimensionError):
        ScoringEngine.score_pitch(output)


def test_pitch_out_of_range_score_rejected_at_schema_level() -> None:
    dims = dict(PITCH_DIMENSIONS_ALL_60)
    dims["clarity"] = {"score": 150, "reason": "too high", "evidence": []}
    with pytest.raises(ValidationError):
        _pitch_output(dims)


@pytest.mark.parametrize(
    ("score", "label"),
    [(0, "Not addressed"), (30, "Not addressed"), (31, "Developing"), (50, "Developing"),
     (51, "Solid"), (70, "Solid"), (71, "Strong"), (85, "Strong"), (86, "Excellent"), (100, "Excellent")],
)
def test_pitch_label_bands_match_v1_exactly(score: int, label: str) -> None:
    dims = {k: {"score": score, "reason": "x", "evidence": []} for k in PITCH_DIMENSIONS_ALL_60}
    result = ScoringEngine.score_pitch(_pitch_output(dims))
    assert result.overall_label == label


# ---------------------------------------------------------------------------
# DEAL
# ---------------------------------------------------------------------------


def test_deal_uniform_scores_produce_that_same_overall_score() -> None:
    output = _deal_output(DEAL_DIMENSIONS_ALL_60)
    result = ScoringEngine.score_deal(output)
    assert result.overall_score == Decimal("60.00")
    assert result.overall_label == "Solid"
    assert result.rubric_version == DEAL_RUBRIC_VERSION


def test_deal_weighted_total_is_plain_average_matching_v1() -> None:
    dims = dict(DEAL_DIMENSIONS_ALL_60)
    dims["anchoring"] = {"score": 90, "reason": "strong anchor", "evidence": []}
    dims["closing"] = {"score": 30, "reason": "no close", "evidence": []}
    result = ScoringEngine.score_deal(_deal_output(dims))
    # (90+60+60+60+60+30)/6 = 360/6 = 60
    assert result.overall_score == Decimal("60.00")
    assert result.dimensions["anchoring"]["weight"] == 1.0


def test_deal_missing_dimension_rejected() -> None:
    dims = dict(DEAL_DIMENSIONS_ALL_60)
    del dims["closing"]
    with pytest.raises(MissingDimensionError):
        ScoringEngine.score_deal(_deal_output(dims))


def test_deal_unexpected_dimension_rejected() -> None:
    dims = dict(DEAL_DIMENSIONS_ALL_60)
    dims["extra"] = {"score": 50, "reason": "?", "evidence": []}
    with pytest.raises(UnexpectedDimensionError):
        ScoringEngine.score_deal(_deal_output(dims))


def test_deal_llm_total_field_is_ignored_if_present() -> None:
    output = DealScoringOutput.model_validate(
        {"dimensions": DEAL_DIMENSIONS_ALL_60, "overall": 1, "total": 1}
    )
    result = ScoringEngine.score_deal(output)
    assert result.overall_score == Decimal("60.00")


# ---------------------------------------------------------------------------
# FINAL
# ---------------------------------------------------------------------------


def test_final_pitch_only_equals_pitch_score() -> None:
    result = ScoringEngine.score_final_pitch_only(Decimal("72.50"))
    assert result.overall_score == Decimal("72.50")
    assert result.basis == FINAL_BASIS_PITCH_ONLY
    assert result.overall_label == "Solid"
    assert result.dimensions["pitch"]["weight"] == 100.0


def test_final_pitch_and_deal_applies_60_40_split() -> None:
    result = ScoringEngine.score_final_pitch_and_deal(Decimal("80.00"), Decimal("50.00"))
    # 0.6*80 + 0.4*50 = 48 + 20 = 68.00
    assert result.overall_score == Decimal("68.00")
    assert result.basis == FINAL_BASIS_PITCH_AND_DEAL
    assert result.overall_label == "Solid"
    assert result.dimensions["pitch"]["weight"] == 60.0
    assert result.dimensions["deal"]["weight"] == 40.0


def test_final_rounding_is_half_up_to_two_decimal_places() -> None:
    # 0.6*70.005 + 0.4*70.005 = 70.005 -> rounds to 70.01 (half-up), not
    # banker's-rounding's 70.00.
    result = ScoringEngine.score_final_pitch_and_deal(Decimal("70.005"), Decimal("70.005"))
    assert result.overall_score == Decimal("70.01")


@pytest.mark.parametrize(("score", "label"), [(0, "Weak"), (39, "Weak"), (40, "Developing"), (59, "Developing"), (60, "Solid"), (79, "Solid"), (80, "Strong"), (100, "Strong")])
def test_final_label_bands_match_v1_deal_bands(score: int, label: str) -> None:
    result = ScoringEngine.score_final_pitch_only(Decimal(score))
    assert result.overall_label == label


# ---------------------------------------------------------------------------
# Determinism, precision and bad input
# ---------------------------------------------------------------------------

_MIXED = {
    name: {"score": score, "reason": "r", "evidence": []}
    for name, score in zip(PITCH_DIMENSIONS_ALL_60, (70.5, 33.3, 0, 100, 41.25, 66.67), strict=True)
}


def test_pitch_weights_total_100_and_final_split_totals_1() -> None:
    assert sum(PITCH_DIMENSION_WEIGHTS.values()) == 100
    assert len(set(DEAL_DIMENSION_WEIGHTS.values())) == 1
    assert FINAL_PITCH_WEIGHT + FINAL_DEAL_WEIGHT == 1


def test_decimal_scores_are_exact() -> None:
    # (70.5*15 + 33.3*20 + 0*15 + 100*20 + 41.25*15 + 66.67*15) / 100 = 53.423
    assert ScoringEngine.score_pitch(_pitch_output(_MIXED)).overall_score == Decimal("53.42")


def test_order_and_repetition_do_not_change_the_result() -> None:
    first = ScoringEngine.score_pitch(_pitch_output(_MIXED))
    reordered = dict(reversed(_MIXED.items()))
    for _ in range(50):
        again = ScoringEngine.score_pitch(_pitch_output(reordered))
        assert again == first
        assert list(again.dimensions) == list(PITCH_DIMENSION_WEIGHTS)


@pytest.mark.parametrize("score", [0, 100])
def test_extreme_scores_stay_in_range(score) -> None:
    dims = {k: {"score": score, "reason": "r"} for k in PITCH_DIMENSIONS_ALL_60}
    assert ScoringEngine.score_pitch(_pitch_output(dims)).overall_score == score


def test_strong_average_and_weak_are_ordered() -> None:
    def total(score):
        return ScoringEngine.score_deal(
            _deal_output({k: {"score": score, "reason": "r"} for k in DEAL_DIMENSIONS_ALL_60})
        ).overall_score

    assert total(85) > total(55) > total(20)


@pytest.mark.parametrize(
    "bad", [float("nan"), float("inf"), -0.01, 100.01, True, "70", None, [70]]
)
def test_invalid_scores_are_rejected(bad) -> None:
    with pytest.raises(ValidationError):
        _pitch_output(PITCH_DIMENSIONS_ALL_60 | {"clarity": {"score": bad, "reason": "r"}})


@pytest.mark.parametrize("reason", ["", "   ", None])
def test_a_reason_is_required(reason) -> None:
    with pytest.raises(ValidationError):
        _pitch_output(PITCH_DIMENSIONS_ALL_60 | {"clarity": {"score": 50, "reason": reason}})


def test_pitch_and_deal_rubrics_are_not_interchangeable() -> None:
    with pytest.raises(MissingDimensionError):
        ScoringEngine.score_deal(_deal_output(PITCH_DIMENSIONS_ALL_60))
    with pytest.raises(MissingDimensionError):
        ScoringEngine.score_pitch(_pitch_output(DEAL_DIMENSIONS_ALL_60))


@pytest.mark.parametrize("weight", ["0", "-1", "NaN", "Infinity"])
def test_unusable_weights_are_rejected(weight, monkeypatch) -> None:
    monkeypatch.setitem(PITCH_DIMENSION_WEIGHTS, "clarity", Decimal(weight))
    with pytest.raises(InvalidRubricError):
        ScoringEngine.score_pitch(_pitch_output(PITCH_DIMENSIONS_ALL_60))
