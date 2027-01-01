"""Scorecard response schema."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import Difficulty, ScorecardType
from app.schemas.common import CriterionResult


class ScorecardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    simulation_session_id: uuid.UUID
    scorecard_type: ScorecardType
    overall_score: Decimal
    overall_label: str | None
    rubric_version: str
    basis: str | None
    dimensions: dict[str, CriterionResult]
    strengths: list[Any]
    weaknesses: list[Any]
    feedback: str | None
    coaching: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class ScorecardSummary(BaseModel):
    """One saved scorecard in a list. GET /scores/{id} has the rest."""

    id: uuid.UUID
    simulation_id: uuid.UUID
    scorecard_type: ScorecardType
    overall_score: Decimal
    overall_label: str | None
    basis: str | None
    startup_name: str | None
    persona_type: str
    difficulty: Difficulty
    created_at: datetime


class ScorecardPage(BaseModel):
    items: list[ScorecardSummary]
    limit: int
    offset: int
