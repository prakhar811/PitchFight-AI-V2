"""Pitch API routes: create, list, read, update — all ownership-scoped.

A pitch belongs to exactly one user. Every lookup goes through
`get_by_id_for_user` (never bare `get_by_id`) so one user can never read or
mutate another user's pitch; a missing-or-not-yours pitch returns 404 either
way, consistent with the simulation API's ownership design (see
docs/architecture/PHASE_16_RELIABILITY.md).
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.openapi import NOT_FOUND, UNAUTHORIZED, Offset
from app.database.postgres import get_db
from app.models import User
from app.repositories.pitch_repository import PitchRepository
from app.schemas.pitch import PitchCreate, PitchRead, PitchUpdate

router = APIRouter(responses=UNAUTHORIZED)


@router.post("", response_model=PitchRead, status_code=status.HTTP_201_CREATED)
async def create_pitch(
    payload: PitchCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PitchRead:
    pitch = await PitchRepository(session).create(user_id=current_user.id, **payload.model_dump())
    await session.commit()
    return PitchRead.model_validate(pitch)


@router.get("", response_model=list[PitchRead])
async def list_pitches(
    limit: int = Query(default=20, ge=1, le=100),
    offset: Offset = 0,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[PitchRead]:
    """Your pitches, newest first."""
    pitches = await PitchRepository(session).list_by_user(
        current_user.id, limit=limit, offset=offset
    )
    return [PitchRead.model_validate(pitch) for pitch in pitches]


@router.get("/{pitch_id}", response_model=PitchRead, responses=NOT_FOUND)
async def get_pitch(
    pitch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PitchRead:
    pitch = await PitchRepository(session).get_by_id_for_user(pitch_id, current_user.id)
    if pitch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch not found")
    return PitchRead.model_validate(pitch)


@router.patch("/{pitch_id}", response_model=PitchRead, responses=NOT_FOUND)
async def update_pitch(
    pitch_id: uuid.UUID,
    payload: PitchUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PitchRead:
    """Changes the fields sent. Simulations already started keep the old text."""
    repository = PitchRepository(session)
    pitch = await repository.get_by_id_for_user(pitch_id, current_user.id)
    if pitch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch not found")

    updates = payload.model_dump(exclude_unset=True)
    pitch = await repository.update(pitch, **updates)
    await session.commit()
    await session.refresh(pitch)
    return PitchRead.model_validate(pitch)
