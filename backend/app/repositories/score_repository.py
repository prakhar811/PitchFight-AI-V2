"""Scorecard repository — database access only.

Official scorecards are immutable once created: no update method is
provided on purpose. The DB's unique(simulation_session_id, scorecard_type)
constraint is the source of truth for "one scorecard per type per session";
this repository does not catch or hide IntegrityError from a duplicate.
"""

import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.models import Scorecard, ScorecardType, SimulationSession
from app.repositories.base import DEFAULT_LIMIT, BaseRepository, clamp_limit


class ScoreRepository(BaseRepository):
    async def create(
        self,
        *,
        simulation_session_id: uuid.UUID,
        scorecard_type: ScorecardType,
        overall_score: Decimal | str,
        rubric_version: str,
        dimensions: dict[str, Any],
        overall_label: str | None = None,
        basis: str | None = None,
        strengths: list[Any] | None = None,
        weaknesses: list[Any] | None = None,
        feedback: str | None = None,
        coaching: dict[str, Any] | None = None,
    ) -> Scorecard:
        """Store an already-calculated scorecard. No score aggregation happens here."""
        scorecard = Scorecard(
            simulation_session_id=simulation_session_id,
            scorecard_type=scorecard_type,
            overall_score=overall_score,
            rubric_version=rubric_version,
            dimensions=dimensions,
            overall_label=overall_label,
            basis=basis,
            feedback=feedback,
        )
        # Omit these entirely when not given, so the model's own JSONB
        # defaults ([] / {}) apply at flush instead of overwriting with None.
        if strengths is not None:
            scorecard.strengths = strengths
        if weaknesses is not None:
            scorecard.weaknesses = weaknesses
        if coaching is not None:
            scorecard.coaching = coaching

        self.session.add(scorecard)
        await self.session.flush()
        return scorecard

    async def get_by_id(self, scorecard_id: uuid.UUID) -> Scorecard | None:
        return await self.session.get(Scorecard, scorecard_id)

    async def get_by_id_for_user(
        self, scorecard_id: uuid.UUID, user_id: uuid.UUID
    ) -> Scorecard | None:
        result = await self.session.execute(
            select(Scorecard)
            .join(SimulationSession, Scorecard.simulation_session_id == SimulationSession.id)
            .where(Scorecard.id == scorecard_id, SimulationSession.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def list_by_user(
        self,
        user_id: uuid.UUID,
        *,
        scorecard_type: ScorecardType | None = None,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[tuple[Scorecard, SimulationSession]]:
        """Newest first, each with its simulation."""
        query = (
            select(Scorecard, SimulationSession)
            .join(SimulationSession, Scorecard.simulation_session_id == SimulationSession.id)
            .where(SimulationSession.user_id == user_id)
            .order_by(Scorecard.created_at.desc(), Scorecard.id)
            .limit(clamp_limit(limit))
            .offset(offset)
        )
        if scorecard_type is not None:
            query = query.where(Scorecard.scorecard_type == scorecard_type)
        return [(card, simulation) for card, simulation in (await self.session.execute(query)).all()]

    async def final_scores(self, session_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
        """Simulation ID to final score, for those that have one."""
        result = await self.session.execute(
            select(Scorecard.simulation_session_id, Scorecard.overall_score).where(
                Scorecard.simulation_session_id.in_(list(session_ids)),
                Scorecard.scorecard_type == ScorecardType.FINAL,
            )
        )
        return {simulation_id: score for simulation_id, score in result.all()}

    async def get_by_session_and_type(
        self, simulation_session_id: uuid.UUID, scorecard_type: ScorecardType
    ) -> Scorecard | None:
        result = await self.session.execute(
            select(Scorecard).where(
                Scorecard.simulation_session_id == simulation_session_id,
                Scorecard.scorecard_type == scorecard_type,
            )
        )
        return result.scalar_one_or_none()

    async def list_by_session(self, simulation_session_id: uuid.UUID) -> list[Scorecard]:
        result = await self.session.execute(
            select(Scorecard).where(Scorecard.simulation_session_id == simulation_session_id)
        )
        return list(result.scalars().all())

    async def get_final_for_session(self, simulation_session_id: uuid.UUID) -> Scorecard | None:
        return await self.get_by_session_and_type(simulation_session_id, ScorecardType.FINAL)
