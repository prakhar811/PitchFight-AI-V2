"""Judge persona catalog route — read-only.

Personas are seeded catalog data (see app/database/seed_judge_personas.py);
there is no create/update/delete surface here, only what the frontend needs
to render judge selection.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.postgres import get_db
from app.models import JudgePersona
from app.schemas.judge_persona import JudgePersonaRead

router = APIRouter()


@router.get("", response_model=list[JudgePersonaRead])
async def list_judge_personas(session: AsyncSession = Depends(get_db)) -> list[JudgePersonaRead]:
    result = await session.execute(
        select(JudgePersona).where(JudgePersona.active.is_(True)).order_by(JudgePersona.created_at)
    )
    return [JudgePersonaRead.model_validate(persona) for persona in result.scalars().all()]
