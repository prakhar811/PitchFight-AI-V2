"""PitchFight AI V2 FastAPI application entrypoint."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.body_limit import BodyLimitMiddleware
from app.api.errors import register_error_handlers
from app.api.v1.router import api_router
from app.core.config import settings
from app.database.mongo import close_mongo_client, ensure_indexes
from app.database.mongo import ping as ping_mongo
from app.database.redis import close_redis_client
from app.database.redis import ping as ping_redis


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    await ping_mongo()
    await ensure_indexes()
    await ping_redis()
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
# Added before CORS, so CORS headers are on its errors too.
app.add_middleware(BodyLimitMiddleware)

if settings.cors_allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(api_router, prefix=settings.API_V1_PREFIX)
