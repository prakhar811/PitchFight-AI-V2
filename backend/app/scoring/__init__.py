"""Deterministic scoring domain (Phase 14).

AIOrchestrator evaluates rubric dimensions; ScoringEngine computes numeric
totals in Python (never trusting a model-supplied total); ScoringService
persists official Scorecards via the existing ScoreRepository. See
app/scoring/engine.py and app/scoring/service.py module docstrings for the
full flow.
"""

from app.scoring.engine import (
    DEAL_DIMENSION_WEIGHTS,
    DEAL_RUBRIC_VERSION,
    FINAL_BASIS_PITCH_AND_DEAL,
    FINAL_BASIS_PITCH_ONLY,
    FINAL_DEAL_WEIGHT,
    FINAL_PITCH_WEIGHT,
    FINAL_RUBRIC_VERSION,
    PITCH_DIMENSION_WEIGHTS,
    PITCH_RUBRIC_VERSION,
    DealScoreResult,
    FinalScoreResult,
    InvalidRubricError,
    MissingDimensionError,
    PitchScoreResult,
    ScoringEngine,
    ScoringError,
    ScoringValidationError,
    UnexpectedDimensionError,
)
from app.scoring.service import (
    DealScorecardRequiredError,
    DuplicateScorecardError,
    PitchScorecardRequiredError,
    ScorecardPersistenceError,
    ScoringService,
)

__all__ = [
    "DEAL_DIMENSION_WEIGHTS",
    "DEAL_RUBRIC_VERSION",
    "FINAL_BASIS_PITCH_AND_DEAL",
    "FINAL_BASIS_PITCH_ONLY",
    "FINAL_DEAL_WEIGHT",
    "FINAL_PITCH_WEIGHT",
    "FINAL_RUBRIC_VERSION",
    "PITCH_DIMENSION_WEIGHTS",
    "PITCH_RUBRIC_VERSION",
    "DealScoreResult",
    "DealScorecardRequiredError",
    "DuplicateScorecardError",
    "FinalScoreResult",
    "InvalidRubricError",
    "MissingDimensionError",
    "PitchScoreResult",
    "PitchScorecardRequiredError",
    "ScorecardPersistenceError",
    "ScoringEngine",
    "ScoringError",
    "ScoringService",
    "ScoringValidationError",
    "UnexpectedDimensionError",
]
