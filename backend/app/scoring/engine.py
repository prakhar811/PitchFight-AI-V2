"""ScoringEngine — deterministic numeric scoring (Phase 14).

The LLM (AIOrchestrator.generate_pitch_scoring / generate_deal_scoring)
evaluates each rubric dimension and supplies a score/reason/evidence per
dimension. This module never calls a model and never reads the database —
it takes that already-validated, structured evaluation and computes the
final numeric totals in plain Python. There is nothing to "trust" or
"ignore" from a model-supplied total: app/ai/schemas.py's PitchScoringOutput
/ DealScoringOutput don't even define such a field.

Rubric dimensions and weights below are taken directly from the existing
V1 config/behavior, not invented:
- Pitch weights: legacy/config/pitch_rubric.json (points out of 100).
- Deal dimensions: legacy/core/deal_scoring_engine.py's DEAL_DIMS, which
  V1 always combined with a plain (i.e. equal-weighted) average.
- Final 60/40 pitch/deal split: legacy/core/deal_scoring_engine.py's
  build_combined_scorecard.
- Label bands: legacy/core/json_utils.py::_score_label (pitch, 5-tier) and
  legacy/core/deal_scoring_engine.py::_deal_score_label (deal/final, 4-tier).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.ai.schemas import DealScoringOutput, DimensionEvaluation, PitchScoringOutput

# ---------------------------------------------------------------------------
# Rubric versions — frozen with each Scorecard row for reproducibility.
# Bump these if a dimension set or weighting ever changes.
# ---------------------------------------------------------------------------

PITCH_RUBRIC_VERSION = "pitch_rubric-v1"
DEAL_RUBRIC_VERSION = "deal_rubric-v1"
# Same dimensions and weights, but each score is a level from observable checks.
PITCH_CHECKLIST_VERSION = "pitch_rubric-v3"
DEAL_CHECKLIST_VERSION = "deal_rubric-v3"
FINAL_RUBRIC_VERSION = "final_rubric-v1"

# ---------------------------------------------------------------------------
# Pitch dimensions — legacy/config/pitch_rubric.json, unchanged.
# ---------------------------------------------------------------------------

PITCH_DIMENSION_WEIGHTS: dict[str, Decimal] = {
    "clarity": Decimal(15),
    "problem_understanding": Decimal(20),
    "market_awareness": Decimal(15),
    "differentiation": Decimal(20),
    "business_model": Decimal(15),
    "objection_handling": Decimal(15),
}

# ---------------------------------------------------------------------------
# Deal dimensions — legacy/core/deal_scoring_engine.py's DEAL_DIMS. V1 never
# assigned explicit weights here; it took a plain average of all 6, which
# the weighted-average formula below reproduces exactly when every weight
# is equal.
# ---------------------------------------------------------------------------

DEAL_DIMENSION_WEIGHTS: dict[str, Decimal] = {
    "anchoring": Decimal(1),
    "evidence": Decimal(1),
    "concession_control": Decimal(1),
    "alternatives": Decimal(1),
    "value_articulation": Decimal(1),
    "closing": Decimal(1),
}

# ---------------------------------------------------------------------------
# Final weighting — locked V1/V2 value (60% pitch / 40% deal).
# ---------------------------------------------------------------------------

FINAL_PITCH_WEIGHT = Decimal("0.60")
FINAL_DEAL_WEIGHT = Decimal("0.40")

FINAL_BASIS_PITCH_ONLY = "PITCH_ONLY"
FINAL_BASIS_PITCH_AND_DEAL = "PITCH_AND_DEAL"

_TWO_PLACES = Decimal("0.01")


class ScoringError(Exception):
    """Base for all Phase 14 deterministic-scoring domain errors."""


class ScoringValidationError(ScoringError):
    """The AI's structured dimension evaluation doesn't match the rubric
    it was scored against."""


class InvalidRubricError(ScoringError):
    """The rubric's own weights are unusable: none, or not all above zero."""


class MissingDimensionError(ScoringValidationError):
    """One or more rubric-required dimensions are absent from the AI output."""


class UnexpectedDimensionError(ScoringValidationError):
    """The AI output includes dimension keys outside the rubric."""


@dataclass(frozen=True)
class PitchScoreResult:
    overall_score: Decimal
    overall_label: str
    dimensions: dict[str, dict]
    strengths: list[str]
    weaknesses: list[str]
    feedback: str | None
    rubric_version: str = PITCH_RUBRIC_VERSION


@dataclass(frozen=True)
class DealScoreResult:
    overall_score: Decimal
    overall_label: str
    dimensions: dict[str, dict]
    strengths: list[str]
    weaknesses: list[str]
    feedback: str | None
    rubric_version: str = DEAL_RUBRIC_VERSION


@dataclass(frozen=True)
class FinalScoreResult:
    overall_score: Decimal
    overall_label: str
    basis: str
    dimensions: dict[str, dict]
    rubric_version: str = FINAL_RUBRIC_VERSION


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _round2(value: Decimal) -> Decimal:
    """Round to 2 decimal places — matches Scorecard.overall_score's
    Numeric(5, 2) column. Applied only at the final step so intermediate
    weighted-sum math stays exact."""
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _validate_dimension_set(
    dimensions: Mapping[str, DimensionEvaluation], required: Mapping[str, Decimal]
) -> None:
    given = set(dimensions)
    expected = set(required)
    missing = expected - given
    if missing:
        raise MissingDimensionError(f"Missing required dimensions: {sorted(missing)}")
    extra = given - expected
    if extra:
        # Not named: the names are the model's, and this can reach an API client.
        raise UnexpectedDimensionError(f"{len(extra)} dimensions are not in the rubric")


def _weighted_total(
    dimensions: Mapping[str, DimensionEvaluation], weights: Mapping[str, Decimal]
) -> Decimal:
    """Weighted average: Sum(score * weight) / Sum(weight). Every dimension
    score is already 0-100 (DimensionEvaluation enforces this), so the
    result always lands in 0-100 regardless of how the weights are scaled
    — this is what lets pitch's point-weights (summing to 100) and deal's
    equal weights (summing to 6) share one formula."""
    if not weights or not all(w.is_finite() and w > 0 for w in weights.values()):
        raise InvalidRubricError("Every rubric weight must be a number above zero")
    total_weight = sum(weights.values())
    weighted_sum = sum(
        (Decimal(str(dimensions[key].score)) * weight for key, weight in weights.items()),
        Decimal(0),
    )
    return _round2(weighted_sum / total_weight)


def _label_five_tier(score: Decimal) -> str:
    """Pitch dimension/overall labels — preserves V1's exact 5-tier bands
    (legacy/core/json_utils.py::_score_label)."""
    if score <= 30:
        return "Not addressed"
    if score <= 50:
        return "Developing"
    if score <= 70:
        return "Solid"
    if score <= 85:
        return "Strong"
    return "Excellent"


def _label_four_tier(score: Decimal) -> str:
    """Deal/Final labels — preserves V1's exact 4-tier bands
    (legacy/core/deal_scoring_engine.py::_deal_score_label and
    build_combined_scorecard's combined_label)."""
    if score >= 80:
        return "Strong"
    if score >= 60:
        return "Solid"
    if score >= 40:
        return "Developing"
    return "Weak"


def _dimensions_to_jsonb(
    dimensions: Mapping[str, DimensionEvaluation], weights: Mapping[str, Decimal]
) -> dict[str, dict]:
    """Scorecard.dimensions JSONB shape: {"key": {"score","weight","reason","evidence"}}
    — matches app/schemas/common.py::CriterionResult exactly. Weight is
    cast to float (JSONB/json.dumps can't serialize Decimal)."""
    return {
        key: {
            "score": dimensions[key].score,
            "weight": float(weight),
            "reason": dimensions[key].reason,
            "evidence": list(dimensions[key].evidence),
        }
        | dimensions[key].model_dump(include={"level", "refs", "missing"})
        for key, weight in weights.items()  # rubric order, whatever the model's was
    }


# ---------------------------------------------------------------------------
# ScoringEngine
# ---------------------------------------------------------------------------


class ScoringEngine:
    """Pure deterministic math. No model calls, no database access — takes
    already-validated structured AI output in, returns a numeric result."""

    @staticmethod
    def score_pitch(output: PitchScoringOutput) -> PitchScoreResult:
        _validate_dimension_set(output.dimensions, PITCH_DIMENSION_WEIGHTS)
        total = _weighted_total(output.dimensions, PITCH_DIMENSION_WEIGHTS)
        return PitchScoreResult(
            overall_score=total,
            overall_label=_label_five_tier(total),
            dimensions=_dimensions_to_jsonb(output.dimensions, PITCH_DIMENSION_WEIGHTS),
            strengths=list(output.strengths),
            weaknesses=list(output.weaknesses),
            feedback=output.feedback,
        )

    @staticmethod
    def score_deal(output: DealScoringOutput) -> DealScoreResult:
        _validate_dimension_set(output.dimensions, DEAL_DIMENSION_WEIGHTS)
        total = _weighted_total(output.dimensions, DEAL_DIMENSION_WEIGHTS)
        return DealScoreResult(
            overall_score=total,
            overall_label=_label_four_tier(total),
            dimensions=_dimensions_to_jsonb(output.dimensions, DEAL_DIMENSION_WEIGHTS),
            strengths=list(output.strengths),
            weaknesses=list(output.weaknesses),
            feedback=output.feedback,
        )

    @staticmethod
    def score_final_pitch_only(pitch_overall_score: Decimal) -> FinalScoreResult:
        """Deal phase was skipped/unavailable/not completed: FINAL is the
        PITCH score, unchanged (already 0-100, so no normalization step
        is needed before this identity mapping)."""
        total = _round2(Decimal(pitch_overall_score))
        return FinalScoreResult(
            overall_score=total,
            overall_label=_label_four_tier(total),
            basis=FINAL_BASIS_PITCH_ONLY,
            dimensions={
                "pitch": {
                    "score": float(total),
                    "weight": 100.0,
                    "reason": "FINAL is based on PITCH only — the deal phase was skipped or unavailable.",
                    "evidence": [],
                }
            },
        )

    @staticmethod
    def score_final_pitch_and_deal(
        pitch_overall_score: Decimal, deal_overall_score: Decimal
    ) -> FinalScoreResult:
        """Deal phase was completed: FINAL = 0.60 * pitch + 0.40 * deal.

        Both inputs are already deterministic weighted averages on a 0-100
        scale (see score_pitch/score_deal), so no further normalization is
        required before applying the 60/40 split — if either rubric's raw
        scale ever changes, normalize to 0-100 here before combining.
        """
        pitch_score = Decimal(pitch_overall_score)
        deal_score = Decimal(deal_overall_score)
        total = _round2(pitch_score * FINAL_PITCH_WEIGHT + deal_score * FINAL_DEAL_WEIGHT)
        return FinalScoreResult(
            overall_score=total,
            overall_label=_label_four_tier(total),
            basis=FINAL_BASIS_PITCH_AND_DEAL,
            dimensions={
                "pitch": {
                    "score": float(pitch_score),
                    "weight": float(FINAL_PITCH_WEIGHT * 100),
                    "reason": "60% weight — locked V1/V2 pitch+deal composition.",
                    "evidence": [],
                },
                "deal": {
                    "score": float(deal_score),
                    "weight": float(FINAL_DEAL_WEIGHT * 100),
                    "reason": "40% weight — locked V1/V2 pitch+deal composition.",
                    "evidence": [],
                },
            },
        )
