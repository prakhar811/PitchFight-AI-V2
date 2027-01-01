"""Whether the process runs, whether it can do its work, and its metrics."""

import asyncio
import logging
import secrets
from collections.abc import Awaitable
from typing import Annotated, Literal

import redis.asyncio as redis
from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import text

from app.ai.model_router import ModelRouter
from app.api.deps import get_model_router
from app.core.config import settings
from app.core.logging import log_event
from app.core.metrics import metrics
from app.database.mongo import get_conversations_collection
from app.database.postgres import engine
from app.database.redis import get_redis_client

CHECK_SECONDS = 2.0

logger = logging.getLogger(__name__)

router = APIRouter()


class ReadinessRead(BaseModel):
    """`degraded` still serves every request, only slower."""

    status: Literal["ready", "degraded", "unavailable"]
    checks: dict[str, Literal["ok", "failed"]]


@router.get("/health")
async def health() -> dict[str, str]:
    """Says only that the server process is running."""
    return {"status": "ok", "service": "pitchfight-api"}


async def _check(name: str, check: Awaitable[object]) -> tuple[str, Literal["ok", "failed"]]:
    try:
        async with asyncio.timeout(CHECK_SECONDS):
            await check
    except Exception as exc:
        # Hosts and driver messages stay out of both the answer and the log.
        log_event(
            logger, logging.WARNING, "readiness_failed", dependency=name, error=type(exc).__name__
        )
        return name, "failed"
    return name, "ok"


async def _postgres() -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _model(models: ModelRouter) -> None:
    models.get_client()
    for alias in models.task_aliases.values():
        models.get_client(alias)


@router.get(
    "/health/ready",
    responses={503: {"model": ReadinessRead, "description": "A required part is not working."}},
)
async def ready(
    response: Response,
    conversations: AsyncCollection = Depends(get_conversations_collection),
    cache: redis.Redis = Depends(get_redis_client),
    models: ModelRouter = Depends(get_model_router),
) -> ReadinessRead:
    """Says whether this server can play a simulation right now.

    `judge` only means that a model is configured. It is never called, because
    that would start, and pay for, a sleeping GPU."""
    checks = dict(
        await asyncio.gather(
            _check("postgres", _postgres()),
            _check("mongodb", conversations.database.command("ping")),
            _check("redis", cache.ping()),
            _check("judge", _model(models)),
        )
    )
    if any(checks[name] == "failed" for name in ("postgres", "mongodb", "judge")):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return ReadinessRead(status="unavailable", checks=checks)
    return ReadinessRead(status="degraded" if checks["redis"] == "failed" else "ready", checks=checks)


@router.get("/metrics", include_in_schema=False)
async def read_metrics(authorization: Annotated[str | None, Header()] = None) -> Response:
    """This process's counters. Doesn't exist unless METRICS_TOKEN is set, and
    a wrong token gets the same answer as no such page."""
    expected = f"Bearer {settings.METRICS_TOKEN}" if settings.METRICS_TOKEN else None
    if expected is None or not secrets.compare_digest(
        (authorization or "").encode(), expected.encode()
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return Response(metrics.render(), media_type="text/plain; version=0.0.4")
