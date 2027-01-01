"""JudgePersonaRepository — minimal read access to the judge catalog.

Judge personas are seeded catalog data (see
app/database/seed_judge_personas.py) — no create/update/delete surface
here, only what simulation start needs to validate a judge selection.
"""

import uuid

from sqlalchemy import select

from app.models import JudgePersona
from app.repositories.base import BaseRepository


class JudgePersonaRepository(BaseRepository):
    async def get_by_id(self, judge_persona_id: uuid.UUID) -> JudgePersona | None:
        return await self.session.get(JudgePersona, judge_persona_id)

    async def get_active_by_id(self, judge_persona_id: uuid.UUID) -> JudgePersona | None:
        persona = await self.get_by_id(judge_persona_id)
        if persona is None or not persona.active:
            return None
        return persona

    async def list_active(self) -> list[JudgePersona]:
        result = await self.session.execute(
            select(JudgePersona)
            .where(JudgePersona.active.is_(True))
            .order_by(JudgePersona.created_at, JudgePersona.persona_type)
        )
        return list(result.scalars().all())

    async def get_by_persona_type(self, persona_type: str) -> JudgePersona | None:
        result = await self.session.execute(
            select(JudgePersona).where(JudgePersona.persona_type == persona_type)
        )
        return result.scalar_one_or_none()

    async def get_active_by_persona_type(self, persona_type: str) -> JudgePersona | None:
        persona = await self.get_by_persona_type(persona_type)
        if persona is None or not persona.active:
            return None
        return persona
