"""Simulation API routes.

Thin orchestration only: routes parse/validate the request, call
SimulationService (reads) or SimulationWorkflowService (state-changing
actions), and shape the result into a response schema. No scoring math, no
phase-transition rules, and no AI-task selection live here — see
app/services/simulation_workflow_service.py and app/scoring/ for that.

Every route requires an authenticated user (get_current_user) and resolves
ownership through the existing service/repository layer, which never
distinguishes "not yours" from "doesn't exist" — both surface as 404.
Errors become responses in app/api/errors.py.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_current_user,
    get_db,
    get_simulation_service,
    get_simulation_workflow_service,
    limit_ai_use,
    limit_starts,
)
from app.api.openapi import AI_ERRORS, CONFLICT, NOT_FOUND, UNAUTHORIZED, Offset
from app.models import ScorecardType, SimulationStatus, User
from app.repositories.score_repository import ScoreRepository
from app.repositories.session_repository import SimulationSessionRepository
from app.schemas.common import MAX_OFFSET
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

router = APIRouter(responses=UNAUTHORIZED)

IdempotencyKey = Annotated[
    str | None,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="A new random value for each simulation you want to start. Sending the same "
        "request again with the same key returns the same simulation.",
    ),
]


async def _state_response(
    simulations: SimulationService, simulation_id: uuid.UUID, user_id: uuid.UUID
) -> SimulationStateRead:
    session_row = await simulations.get_simulation(simulation_id, user_id)
    live_state = await simulations.get_live_state(simulation_id, user_id)
    return SimulationStateRead.from_session_and_state(session_row, live_state)


@router.post(
    "",
    response_model=StartSimulationResponse,
    status_code=status.HTTP_201_CREATED,
    responses=NOT_FOUND | CONFLICT | AI_ERRORS,
    dependencies=[Depends(limit_ai_use), Depends(limit_starts)],
)
async def start_simulation(
    payload: StartSimulationRequest,
    idempotency_key: IdempotencyKey = None,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> StartSimulationResponse:
    """Starts a battle on one of your pitches and returns the first question.

    The pitch is copied, so later edits don't change the simulation. If the
    first question fails, nothing is kept and the request can be sent again.

    Without an `Idempotency-Key`, every request starts another simulation."""
    # Read once: a start that collides with another rolls back the session, and
    # that unloads current_user.
    user_id = current_user.id
    result = await workflow.start_simulation(
        user_id=user_id,
        pitch_id=payload.pitch_id,
        persona_type=payload.persona_type,
        difficulty=payload.difficulty,
        idempotency_key=idempotency_key,
    )

    state = await _state_response(simulations, result.session.id, user_id)
    return StartSimulationResponse(
        simulation=state, judge_question=JudgeQuestionRead.model_validate(result.judge_question)
    )


@router.get("", response_model=SimulationHistoryResponse)
async def list_simulations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: Offset = 0,
    status: SimulationStatus | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SimulationHistoryResponse:
    """Your simulations, newest first."""
    # Postgres only. Mongo holds each simulation's conversation, not the list.
    sessions = SimulationSessionRepository(session)
    scores = ScoreRepository(session)

    if status is None:
        rows = await sessions.list_by_user(current_user.id, limit=limit, offset=offset)
    else:
        rows = await sessions.list_by_user_and_status(
            current_user.id, status, limit=limit, offset=offset
        )
    final_scores = await scores.final_scores(row.id for row in rows)
    items = [
        SimulationHistoryItem(
            id=row.id,
            pitch_id=row.pitch_id,
            startup_name=row.pitch_snapshot.get("startup_name"),
            persona_type=row.judge_config_version.rpartition("-v")[0],
            difficulty=row.difficulty,
            status=row.status,
            current_phase=row.current_phase,
            final_score=final_scores.get(row.id),
            started_at=row.started_at,
            completed_at=row.completed_at,
        )
        for row in rows
    ]
    return SimulationHistoryResponse(items=items, limit=limit, offset=offset)


@router.get("/{simulation_id}", response_model=SimulationStateRead, responses=NOT_FOUND)
async def get_simulation(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
) -> SimulationStateRead:
    """The phase, the rounds played and what is available next."""
    return await _state_response(simulations, simulation_id, current_user.id)


@router.get(
    "/{simulation_id}/conversation",
    response_model=ConversationReplayResponse,
    responses=NOT_FOUND,
)
async def get_conversation(
    simulation_id: uuid.UUID,
    after: Annotated[int, Query(ge=0, le=MAX_OFFSET, description="A previous `next_after`.")] = 0,
    limit: int = Query(default=200, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
) -> ConversationReplayResponse:
    """Everything said so far, oldest first. Kept after the simulation ends."""
    await simulations.get_simulation(simulation_id, current_user.id)  # ownership check
    # One more than asked for shows whether there is a next page.
    events = await simulations.conversations.get_events(simulation_id, after=after, limit=limit + 1)
    page = events[:limit]
    return ConversationReplayResponse(
        simulation_id=simulation_id,
        events=[ConversationEventRead.model_validate(event) for event in page],
        next_after=page[-1]["sequence"] if len(events) > limit else None,
    )


@router.post(
    "/{simulation_id}/answer",
    response_model=AnswerActionResponse,
    responses=NOT_FOUND | CONFLICT | AI_ERRORS,
    dependencies=[Depends(limit_ai_use)],
)
async def submit_answer(
    simulation_id: uuid.UUID,
    payload: AnswerActionRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> AnswerActionResponse:
    """Answers the current question.

    Returns the next question, or after the last round the pitch scorecard.
    After an error, send the same answer again: it is saved only once."""
    result = await workflow.submit_answer(
        simulation_id, current_user.id, answer=payload.answer, input_mode=payload.input_mode, round=payload.round
    )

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


@router.post(
    "/{simulation_id}/retry",
    response_model=RetryActionResponse,
    responses=NOT_FOUND | CONFLICT | AI_ERRORS,
    dependencies=[Depends(limit_ai_use)],
)
async def submit_retry(
    simulation_id: uuid.UUID,
    payload: RetryActionRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> RetryActionResponse:
    """Practises a better answer to one of the battle questions.

    Possible after the battle and before a deal. The score doesn't change."""
    result = await workflow.submit_retry(
        simulation_id,
        current_user.id,
        original_answer=payload.original_answer,
        retry_answer=payload.retry_answer,
    )

    state = await _state_response(simulations, simulation_id, current_user.id)
    return RetryActionResponse(simulation=state, feedback=RetryFeedbackRead.model_validate(result.feedback))


@router.post(
    "/{simulation_id}/deal",
    response_model=DealActionResponse,
    responses=NOT_FOUND | CONFLICT | AI_ERRORS,
    dependencies=[Depends(limit_ai_use)],
)
async def submit_deal(
    simulation_id: uuid.UUID,
    payload: DealActionRequest,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> DealActionResponse:
    """Sends an offer or message to the judge. The first one starts the deal.

    With `finalize`, the deal is then scored and the simulation completed. If
    that fails, send the same message again: no round is added."""
    result = await workflow.submit_deal_action(
        simulation_id,
        current_user.id,
        founder_message=payload.message,
        finalize=payload.finalize,
        round=payload.round,
    )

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


@router.post(
    "/{simulation_id}/complete",
    response_model=CompleteActionResponse,
    responses=NOT_FOUND | CONFLICT,
)
async def complete_simulation(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    workflow: SimulationWorkflowService = Depends(get_simulation_workflow_service),
) -> CompleteActionResponse:
    """Ends the simulation without a deal and creates the final scorecard.

    Repeating it returns the same scorecard. Not possible during a deal: end
    that with `finalize`."""
    result = await workflow.complete_simulation(simulation_id, current_user.id)

    state = await _state_response(simulations, simulation_id, current_user.id)
    return CompleteActionResponse(
        simulation=state,
        final_scorecard=ScorecardRead.model_validate(result.final_scorecard),
        already_completed=result.already_completed,
    )


@router.get(
    "/{simulation_id}/scorecards", response_model=ScorecardListResponse, responses=NOT_FOUND
)
async def get_scorecards(
    simulation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    simulations: SimulationService = Depends(get_simulation_service),
    session: AsyncSession = Depends(get_db),
) -> ScorecardListResponse:
    """The simulation's scorecards. Those that don't exist yet are null."""
    await simulations.get_simulation(simulation_id, current_user.id)  # ownership check

    scores = ScoreRepository(session)
    pitch = await scores.get_by_session_and_type(simulation_id, ScorecardType.PITCH)
    deal = await scores.get_by_session_and_type(simulation_id, ScorecardType.DEAL)
    final = await scores.get_by_session_and_type(simulation_id, ScorecardType.FINAL)
    return ScorecardListResponse(
        pitch=ScorecardRead.model_validate(pitch) if pitch else None,
        deal=ScorecardRead.model_validate(deal) if deal else None,
        final=ScorecardRead.model_validate(final) if final else None,
    )
