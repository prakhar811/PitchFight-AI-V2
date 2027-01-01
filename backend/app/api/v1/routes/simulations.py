"""Simulation API routes.

Thin orchestration only: routes parse/validate the request, call
SimulationService (reads) or SimulationWorkflowService (state-changing
actions), and shape the result into a response schema. No scoring math, no
phase-transition rules, and no AI-task selection live here — see
app/services/simulation_workflow_service.py and app/scoring/ for that.

Every route requires an authenticated user (get_current_user) and resolves
ownership through the existing service/repository layer, which never
distinguishes "not yours" from "doesn't exist" (see app/api/errors.py) —
both surface as 404.
"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_db,
    get_simulation_service,
    get_simulation_workflow_service,
)
from app.api.errors import DOMAIN_ERRORS, http_exception_for
from app.models import ScorecardType, User
from app.repositories.score_repository import ScoreRepository
from app.repositories.session_repository import SimulationSessionRepository
from app.schemas.scorecard import ScorecardRead
from app.schemas.simulation import (
    AnswerActionRequest,
    AnswerActionResponse,
    CompleteActionResponse,
    ConversationEventRead,
    ConversationReplayResponse,
    DealActionRequest,
    DealActionResponse,
    DealResponseRead,
    JudgeQuestionRead,
    RetryActionRequest,
    RetryActionResponse,
    RetryFeedbackRead,
    ScorecardListResponse,
    SimulationHistoryItem,
    SimulationHistoryResponse,
    SimulationStateRead,
    StartSimulationRequest,
    StartSimulationResponse,
)
from app.services.simulation_service import SimulationService
from app.services.simulation_workflow_service import SimulationWorkflowService

router = APIRouter()


async def _state_response(
    simulations: SimulationService, simulation_id: uuid.UUID, user_id: uuid.UUID
) -> SimulationStateRead:
    session_row = await simulations.get_simulation(simulation_id, user_id)
    live_state = await simulations.get_live_state(simulation_id, user_id)
    return SimulationStateRead.from_session_and_state(session_row, live_state)


@router.post("", response_model=StartSimulationResponse, status_code=status.HTTP_201_CREATED)
async def start_simulation(
    payload: StartSimulationRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> StartSimulationResponse:
    try:
        result = await workflow.start_simulation(
            user_id=current_user.id,
            pitch_id=payload.pitch_id,
            persona_type=payload.persona_type,
            difficulty=payload.difficulty,
        )
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    state = await _state_response(simulations, result.session.id, current_user.id)
    return StartSimulationResponse(
        simulation=state, judge_question=JudgeQuestionRead.model_validate(result.judge_question)
    )


@router.get("", response_model=SimulationHistoryResponse)
async def list_simulations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SimulationHistoryResponse:
    """History index — Postgres SimulationSession rows only, never a Mongo
    scan (Mongo holds per-simulation conversation detail, not the list)."""
    sessions = SimulationSessionRepository(session)
    scores = ScoreRepository(session)

    rows = await sessions.list_by_user(current_user.id, limit=limit, offset=offset)
    items = []
    for row in rows:
        final = await scores.get_by_session_and_type(row.id, ScorecardType.FINAL)
        items.append(
            SimulationHistoryItem(
                id=row.id,
                pitch_id=row.pitch_id,
                startup_name=row.pitch_snapshot.get("startup_name"),
                persona_type=row.judge_config_version.rpartition("-v")[0],
                difficulty=row.difficulty,
                status=row.status,
                current_phase=row.current_phase,
                final_score=final.overall_score if final else None,
                started_at=row.started_at,
                completed_at=row.completed_at,
            )
        )
    return SimulationHistoryResponse(items=items, limit=limit, offset=offset)


@router.get("/{simulation_id}", response_model=SimulationStateRead)
async def get_simulation(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
) -> SimulationStateRead:
    try:
        return await _state_response(simulations, simulation_id, current_user.id)
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None


@router.get("/{simulation_id}/conversation", response_model=ConversationReplayResponse)
async def get_conversation(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
) -> ConversationReplayResponse:
    try:
        await simulations.get_simulation(simulation_id, current_user.id)  # ownership check
        document = await simulations.conversations.get_by_simulation_id(simulation_id)
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    events = document["events"] if document else []
    return ConversationReplayResponse(
        simulation_id=simulation_id,
        events=[ConversationEventRead.model_validate(event) for event in events],
    )


@router.post("/{simulation_id}/answer", response_model=AnswerActionResponse)
async def submit_answer(
    simulation_id: uuid.UUID,
    payload: AnswerActionRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> AnswerActionResponse:
    try:
        result = await workflow.submit_answer(
            simulation_id, current_user.id, answer=payload.answer, input_mode=payload.input_mode
        )
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    state = await _state_response(simulations, simulation_id, current_user.id)
    return AnswerActionResponse(
        simulation=state,
        judge_question=(
            JudgeQuestionRead.model_validate(result.judge_question) if result.judge_question else None
        ),
        pitch_scorecard=(
            ScorecardRead.model_validate(result.pitch_scorecard) if result.pitch_scorecard else None
        ),
    )


@router.post("/{simulation_id}/retry", response_model=RetryActionResponse)
async def submit_retry(
    simulation_id: uuid.UUID,
    payload: RetryActionRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> RetryActionResponse:
    try:
        result = await workflow.submit_retry(
            simulation_id,
            current_user.id,
            original_answer=payload.original_answer,
            retry_answer=payload.retry_answer,
        )
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    state = await _state_response(simulations, simulation_id, current_user.id)
    return RetryActionResponse(simulation=state, feedback=RetryFeedbackRead.model_validate(result.feedback))


@router.post("/{simulation_id}/deal", response_model=DealActionResponse)
async def submit_deal(
    simulation_id: uuid.UUID,
    payload: DealActionRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> DealActionResponse:
    try:
        result = await workflow.submit_deal_action(
            simulation_id, current_user.id, founder_message=payload.message, finalize=payload.finalize
        )
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    state = await _state_response(simulations, simulation_id, current_user.id)
    return DealActionResponse(
        simulation=state,
        judge_response=(
            DealResponseRead.model_validate(result.judge_response) if result.judge_response else None
        ),
        deal_scorecard=ScorecardRead.model_validate(result.deal_scorecard) if result.deal_scorecard else None,
        final_scorecard=(
            ScorecardRead.model_validate(result.final_scorecard) if result.final_scorecard else None
        ),
    )


@router.post("/{simulation_id}/complete", response_model=CompleteActionResponse)
async def complete_simulation(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> CompleteActionResponse:
    try:
        result = await workflow.complete_simulation(simulation_id, current_user.id)
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    state = await _state_response(simulations, simulation_id, current_user.id)
    return CompleteActionResponse(
        simulation=state,
        final_scorecard=ScorecardRead.model_validate(result.final_scorecard),
        already_completed=result.already_completed,
    )


@router.get("/{simulation_id}/scorecards", response_model=ScorecardListResponse)
async def get_scorecards(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    session: AsyncSession = Depends(get_db),
) -> ScorecardListResponse:
    try:
        await simulations.get_simulation(simulation_id, current_user.id)  # ownership check
    except DOMAIN_ERRORS as exc:
        raise http_exception_for(exc) from None

    scores = ScoreRepository(session)
    pitch = await scores.get_by_session_and_type(simulation_id, ScorecardType.PITCH)
    deal = await scores.get_by_session_and_type(simulation_id, ScorecardType.DEAL)
    final = await scores.get_by_session_and_type(simulation_id, ScorecardType.FINAL)
    return ScorecardListResponse(
        pitch=ScorecardRead.model_validate(pitch) if pitch else None,
        deal=ScorecardRead.model_validate(deal) if deal else None,
        final=ScorecardRead.model_validate(final) if final else None,
    )
