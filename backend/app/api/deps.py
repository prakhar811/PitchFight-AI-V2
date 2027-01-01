"""Shared FastAPI dependencies: DB session, authenticated user, and the
simulation-layer service graph (SimulationService / AIOrchestrator /
ScoringService / SimulationWorkflowService).

Provider construction (ModelRouter and its clients) and provider credential
reads happen only in get_model_router() below — never inside a route
function. Tests override get_model_router (or get_ai_orchestrator
directly) via app.dependency_overrides to inject a FakeModelClient-backed
router instead of calling this factory at all.
"""

import redis.asyncio as redis
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.model_router import ModelRouter
from app.ai.orchestrator import AIOrchestrator
from app.ai.providers import FakeModelClient, NvidiaModelClient, VLLMModelClient
from app.core.config import settings
from app.core.security import InvalidTokenError, decode_access_token
from app.database.mongo import get_conversations_collection
from app.database.postgres import get_db
from app.database.redis import get_redis_client
from app.models import User
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.mongo_conversation_repository import MongoConversationRepository
from app.repositories.redis_session_state_repository import RedisSessionStateRepository
from app.repositories.user_repository import UserRepository
from app.scoring.service import ScoringService
from app.services.simulation_service import SimulationService
from app.services.simulation_workflow_service import SimulationWorkflowService

_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: AsyncSession = Depends(get_db),
) -> User:
    """Validate the Bearer JWT and load the current user from the database.

    The JWT proves identity; the database is still the source of truth for
    whether the account still exists.
    """
    if credentials is None:
        raise _unauthorized()

    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _unauthorized() from None

    user = await UserRepository(session).get_by_id(user_id)
    if user is None:
        raise _unauthorized()

    return user


# ---------------------------------------------------------------------------
# Simulation-layer service graph
# ---------------------------------------------------------------------------


def get_conversation_repository(
    collection: AsyncCollection = Depends(get_conversations_collection),
) -> ConversationRepository:
    return MongoConversationRepository(collection)


def get_redis_state_repository(
    client: redis.Redis = Depends(get_redis_client),
) -> RedisSessionStateRepository:
    return RedisSessionStateRepository(client)


def get_simulation_service(
    session: AsyncSession = Depends(get_db),
    conversations: ConversationRepository = Depends(get_conversation_repository),
    redis_state: RedisSessionStateRepository = Depends(get_redis_state_repository),
) -> SimulationService:
    return SimulationService(session, conversations, redis_state)


_model_router: ModelRouter | None = None


def get_model_router() -> ModelRouter:
    """Process-wide ModelRouter singleton (same lazy-singleton pattern as
    app/database/mongo.py's/redis.py's clients). "fake" is always
    registered so the safe dev/test default (MODEL_DEFAULT_ALIAS="fake")
    always resolves without needing any credentials; "nemotron"
    (self-hosted vLLM) and "nvidia" (NVIDIA's hosted API) are registered too
    once their settings exist. MODEL_DEFAULT_ALIAS picks the one in use.
    Provider credentials are read here, and only here — never inside a route
    function."""
    global _model_router
    if _model_router is None:
        router = ModelRouter(default_alias=settings.MODEL_DEFAULT_ALIAS)
        router.register("fake", FakeModelClient())
        if settings.MODEL_NEMOTRON_BASE_URL and settings.MODAL_KEY and settings.MODAL_SECRET:
            router.register(
                "nemotron",
                VLLMModelClient(
                    base_url=settings.MODEL_NEMOTRON_BASE_URL,
                    served_model_name=settings.MODEL_NEMOTRON_NAME,
                    modal_key=settings.MODAL_KEY,
                    modal_secret=settings.MODAL_SECRET,
                    default_timeout_seconds=settings.MODEL_REQUEST_TIMEOUT,
                ),
            )
        if settings.NVIDIA_API_KEY:
            router.register(
                "nvidia",
                NvidiaModelClient(
                    api_key=settings.NVIDIA_API_KEY,
                    model_name=settings.MODEL_NVIDIA_NAME,
                    base_url=settings.NVIDIA_BASE_URL,
                    default_timeout_seconds=settings.MODEL_REQUEST_TIMEOUT,
                ),
            )
        _model_router = router
    return _model_router


def get_ai_orchestrator(router: ModelRouter = Depends(get_model_router)) -> AIOrchestrator:
    return AIOrchestrator(router)


def get_scoring_service(
    session: AsyncSession = Depends(get_db),
    orchestrator: AIOrchestrator = Depends(get_ai_orchestrator),
) -> ScoringService:
    return ScoringService(session, orchestrator)


def get_simulation_workflow_service(
    simulation_service: SimulationService = Depends(get_simulation_service),
    orchestrator: AIOrchestrator = Depends(get_ai_orchestrator),
    scoring_service: ScoringService = Depends(get_scoring_service),
) -> SimulationWorkflowService:
    return SimulationWorkflowService(simulation_service, orchestrator, scoring_service)
