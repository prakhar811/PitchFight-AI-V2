"""PitchFight AI V2 FastAPI application entrypoint."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.exceptions import RedisError

from app.api.body_limit import BodyLimitMiddleware
from app.api.errors import register_error_handlers
from app.api.request_context import HEADER as REQUEST_ID_HEADER
from app.api.request_context import RequestContextMiddleware
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging, log_event
from app.database.mongo import close_mongo_client, ensure_indexes
from app.database.mongo import ping as ping_mongo
from app.database.redis import close_redis_client
from app.database.redis import ping as ping_redis

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging(settings.LOG_FORMAT, settings.LOG_LEVEL)
    await ping_mongo()
    await ensure_indexes()
    try:
        await ping_redis()
    except (RedisError, OSError) as exc:
        # Only a cache and shared counters: everything works without it.
        log_event(logger, logging.WARNING, "redis_unavailable_at_start", error=type(exc).__name__)
    yield
    # Reverse of startup order.
    await close_redis_client()
    await close_mongo_client()


app = FastAPI(
    title=settings.APP_NAME,
    description="Practise a startup pitch against an AI judge: battle, retry, deal, score.",
    lifespan=lifespan,
)
register_error_handlers(app)
# The last one added runs first: CORS, so that its headers are on every error,
# then the request ID and log line, then the body limit.
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(RequestContextMiddleware)

if settings.cors_allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After", REQUEST_ID_HEADER],
    )

app.include_router(api_router, prefix=settings.API_V1_PREFIX)
