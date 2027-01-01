"""Saved scorecards across all simulations — read-only.

Scorecards are created by the simulation actions and never change, so nothing
here calls the model or calculates a score. One simulation's scorecards are at
GET /simulations/{id}/scorecards.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.api.openapi import NOT_FOUND, UNAUTHORIZED, Offset
from app.models import ScorecardType, User
from app.repositories.score_repository import ScoreRepository
from app.schemas.scorecard import ScorecardPage, ScorecardRead, ScorecardSummary

router = APIRouter(responses=UNAUTHORIZED)


@router.get("", response_model=ScorecardPage)
async def list_scores(
    scorecard_type: ScorecardType | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: Offset = 0,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ScorecardPage:
    """Your scorecards, newest first."""
    rows = await ScoreRepository(session).list_by_user(
        current_user.id, scorecard_type=scorecard_type, limit=limit, offset=offset
    )
    items = [
        ScorecardSummary(
            id=card.id,
            simulation_id=simulation.id,
            scorecard_type=card.scorecard_type,
            overall_score=card.overall_score,
            overall_label=card.overall_label,
            basis=card.basis,
            startup_name=simulation.pitch_snapshot.get("startup_name"),
            persona_type=simulation.judge_config_version.rpartition("-v")[0],
            difficulty=simulation.difficulty,
            created_at=card.created_at,
        )
        for card, simulation in rows
    ]
    return ScorecardPage(items=items, limit=limit, offset=offset)


@router.get("/{scorecard_id}", response_model=ScorecardRead, responses=NOT_FOUND)
async def get_score(
    scorecard_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ScorecardRead:
    """One scorecard with its dimensions, evidence and feedback."""
    card = await ScoreRepository(session).get_by_id_for_user(scorecard_id, current_user.id)
    if card is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scorecard not found")
    return ScorecardRead.model_validate(card)
