"""ScoringService integration tests against real PostgreSQL.

Uses FakeModelClient (via a real AIOrchestrator/ModelRouter) — no test here
calls Modal, vLLM, or the internet. Each test cleans up the
SimulationSession row it creates (cascades to any Scorecards).
"""

from decimal import Decimal

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.model_router import ModelRouter
from app.ai.orchestrator import AIOrchestrator
from app.ai.providers import FakeModelClient
from app.ai.schemas import DealScoringRequest, PitchScoringRequest
from app.database.postgres import async_session_maker
from app.models import (
    Difficulty,
    JudgePersona,
    Pitch,
    ScorecardType,
    SimulationSession,
    User,
)
from app.models.enums import DealStatus
from app.repositories import SimulationSessionRepository
from app.scoring import (
    DealScorecardRequiredError,
    DuplicateScorecardError,
    PitchScorecardRequiredError,
    ScoringService,
)

PITCH_SCORING_JSON = (
    '{"dimensions": {'
    '"clarity": {"score": 70, "reason": "Clear.", "evidence": []},'
    '"problem_understanding": {"score": 65, "reason": "Named a user.", "evidence": []},'
    '"market_awareness": {"score": 55, "reason": "Some competitors.", "evidence": []},'
    '"differentiation": {"score": 60, "reason": "Some moat.", "evidence": []},'
    '"business_model": {"score": 50, "reason": "Vague pricing.", "evidence": []},'
    '"objection_handling": {"score": 45, "reason": "Deflected once.", "evidence": []}'
    '}, "strengths": ["Clear demo"], "weaknesses": ["No pricing"], "feedback": "Solid start."}'
)

DEAL_SCORING_JSON = (
    '{"dimensions": {'
    '"anchoring": {"score": 70, "reason": "Anchored.", "evidence": []},'
    '"evidence": {"score": 60, "reason": "Cited traction.", "evidence": []},'
    '"concession_control": {"score": 55, "reason": "Some giveaways.", "evidence": []},'
    '"alternatives": {"score": 40, "reason": "No BATNA.", "evidence": []},'
    '"value_articulation": {"score": 65, "reason": "Explained ROI.", "evidence": []},'
    '"closing": {"score": 50, "reason": "No next step.", "evidence": []}'
    '}, "strengths": [], "weaknesses": [], "feedback": null}'
)


def _orchestrator_with_fake(response_content: str) -> AIOrchestrator:
    router = ModelRouter(default_alias="fake")
    router.register("fake", FakeModelClient(response_content=response_content))
    return AIOrchestrator(router)


def _pitch_scoring_request(pitch: Pitch) -> PitchScoringRequest:
    return PitchScoringRequest(
        judge_config_version="technical_judge-v1",
        difficulty=Difficulty.INVESTOR,
        pitch_snapshot={
            "startup_name": pitch.startup_name,
            "problem": pitch.problem,
            "target_users": pitch.target_users,
            "solution": pitch.solution,
            "why_ai": pitch.why_ai,
            "traction": pitch.traction,
            "competitors": pitch.competitors,
            "ask": pitch.ask,
        },
        current_phase="PITCH_SCORING",
        battle_round=3,
    )


def _deal_scoring_request(pitch: Pitch) -> DealScoringRequest:
    return DealScoringRequest(
        judge_config_version="technical_judge-v1",
        difficulty=Difficulty.INVESTOR,
        pitch_snapshot={
            "startup_name": pitch.startup_name,
            "problem": pitch.problem,
            "target_users": pitch.target_users,
            "solution": pitch.solution,
            "why_ai": pitch.why_ai,
            "traction": pitch.traction,
            "competitors": pitch.competitors,
            "ask": pitch.ask,
        },
        current_phase="DEAL_SCORING",
        deal_round=1,
        original_ask="10% equity for $100k",
    )


@pytest.fixture
async def simulation_session(user: User, pitch: Pitch, judge_persona: JudgePersona) -> SimulationSession:
    async with async_session_maker() as session:
        sessions = SimulationSessionRepository(session)
        row = await sessions.create(
            user_id=user.id,
            pitch_id=pitch.id,
            judge_persona_id=judge_persona.id,
            pitch_snapshot={"startup_name": pitch.startup_name},
            judge_config_version=f"{judge_persona.persona_type}-v1",
            difficulty=Difficulty.INVESTOR,
        )
        await session.commit()
        await session.refresh(row)
        yield row
        await session.execute(delete(SimulationSession).where(SimulationSession.id == row.id))
        await session.commit()


def _build_service(session: AsyncSession, orchestrator: AIOrchestrator) -> ScoringService:
    return ScoringService(session, orchestrator)


# ---------------------------------------------------------------------------
# PITCH persistence
# ---------------------------------------------------------------------------


async def test_score_pitch_creates_one_scorecard(simulation_session: SimulationSession, pitch: Pitch) -> None:
    orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        scorecard = await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))

    assert scorecard.scorecard_type == ScorecardType.PITCH
    assert scorecard.simulation_session_id == simulation_session.id
    # weights clarity15 pu20 ma15 diff20 bm15 oh15 (sum 100); scores 70/65/55/60/50/45
    # (70*15 + 65*20 + 55*15 + 60*20 + 50*15 + 45*15) / 100 = 5800/100 = 58.00
    assert scorecard.overall_score == Decimal("58.00")
    assert scorecard.rubric_version == "pitch_rubric-v1"
    assert scorecard.dimensions["clarity"]["score"] == 70


async def test_duplicate_pitch_scorecard_rejected(simulation_session: SimulationSession, pitch: Pitch) -> None:
    orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))

    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        with pytest.raises(DuplicateScorecardError):
            await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))


# ---------------------------------------------------------------------------
# DEAL persistence
# ---------------------------------------------------------------------------


async def test_score_deal_creates_one_scorecard(simulation_session: SimulationSession, pitch: Pitch) -> None:
    orchestrator = _orchestrator_with_fake(DEAL_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        scorecard = await service.score_deal(simulation_session.id, _deal_scoring_request(pitch))

    assert scorecard.scorecard_type == ScorecardType.DEAL
    assert scorecard.overall_score == Decimal("56.67")
    assert scorecard.rubric_version == "deal_rubric-v1"


async def test_duplicate_deal_scorecard_rejected(simulation_session: SimulationSession, pitch: Pitch) -> None:
    orchestrator = _orchestrator_with_fake(DEAL_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        await service.score_deal(simulation_session.id, _deal_scoring_request(pitch))

    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        with pytest.raises(DuplicateScorecardError):
            await service.score_deal(simulation_session.id, _deal_scoring_request(pitch))


# ---------------------------------------------------------------------------
# FINAL persistence
# ---------------------------------------------------------------------------


async def test_finalize_without_pitch_scorecard_raises(simulation_session: SimulationSession) -> None:
    orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        with pytest.raises(PitchScorecardRequiredError):
            await service.finalize_score(simulation_session.id, deal_status=DealStatus.NOT_AVAILABLE)


async def test_finalize_pitch_only_when_deal_not_completed(
    simulation_session: SimulationSession, pitch: Pitch
) -> None:
    orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))

    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        final = await service.finalize_score(simulation_session.id, deal_status=DealStatus.SKIPPED)

    assert final.scorecard_type == ScorecardType.FINAL
    assert final.basis == "PITCH_ONLY"
    assert final.overall_score == Decimal("58.00")


async def test_finalize_requires_deal_scorecard_when_deal_completed(
    simulation_session: SimulationSession, pitch: Pitch
) -> None:
    orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))

    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        with pytest.raises(DealScorecardRequiredError):
            await service.finalize_score(simulation_session.id, deal_status=DealStatus.COMPLETED)


async def test_finalize_pitch_and_deal_applies_60_40(
    simulation_session: SimulationSession, pitch: Pitch
) -> None:
    pitch_orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    deal_orchestrator = _orchestrator_with_fake(DEAL_SCORING_JSON)

    async with async_session_maker() as session:
        service = _build_service(session, pitch_orchestrator)
        await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))

    async with async_session_maker() as session:
        service = _build_service(session, deal_orchestrator)
        await service.score_deal(simulation_session.id, _deal_scoring_request(pitch))

    async with async_session_maker() as session:
        service = _build_service(session, pitch_orchestrator)
        final = await service.finalize_score(simulation_session.id, deal_status=DealStatus.COMPLETED)

    # pitch=58.00, deal=56.67 -> 0.6*58.00 + 0.4*56.67 = 34.80 + 22.668 = 57.468 -> 57.47
    assert final.basis == "PITCH_AND_DEAL"
    assert final.overall_score == Decimal("57.47")
    assert final.dimensions["pitch"]["weight"] == 60.0
    assert final.dimensions["deal"]["weight"] == 40.0


async def test_duplicate_final_scorecard_rejected(simulation_session: SimulationSession, pitch: Pitch) -> None:
    orchestrator = _orchestrator_with_fake(PITCH_SCORING_JSON)
    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        await service.score_pitch(simulation_session.id, _pitch_scoring_request(pitch))
        await service.finalize_score(simulation_session.id, deal_status=DealStatus.NOT_AVAILABLE)

    async with async_session_maker() as session:
        service = _build_service(session, orchestrator)
        with pytest.raises(DuplicateScorecardError):
            await service.finalize_score(simulation_session.id, deal_status=DealStatus.NOT_AVAILABLE)
