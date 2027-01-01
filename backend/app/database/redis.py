"""Redis connection layer: async client lifecycle and connectivity checks.

Infrastructure only — no session-state/judge-config/voice-cache business
logic here (see app/repositories/redis_*). Uses redis-py's native async
client (redis.asyncio), already a project dependency (redis[hiredis]).

Redis is a temporary live-state/cache layer. PostgreSQL and MongoDB remain
the permanent sources of truth — this module (and everything built on it)
must never become the only copy of anything important.
"""

import time
from typing import Any

import redis.asyncio as redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff

from app.core.config import settings

# After a failed connection, the next ones fail at once for this long. One request
# uses Redis several times, and would otherwise wait for every timeout in turn.
PAUSE_SECONDS = 5.0

_client: redis.Redis | None = None


class PausingConnectionPool(redis.ConnectionPool):
    _paused_until = 0.0

    async def get_connection(self, *args: Any, **kwargs: Any) -> Any:
        if time.monotonic() < self._paused_until:
            raise redis.ConnectionError("Redis was unavailable a moment ago")
        try:
            return await super().get_connection(*args, **kwargs)
        except (redis.ConnectionError, redis.TimeoutError, OSError):
            self._paused_until = time.monotonic() + PAUSE_SECONDS
            raise


def get_redis_client() -> redis.Redis:
    """Lazily create the process-wide async Redis client.

    decode_responses=True so callers get str, not bytes, matching the
    JSON-string serialization strategy used throughout the Redis repositories.
    """
    global _client
    if _client is None:
        pool = PausingConnectionPool.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=settings.REDIS_TIMEOUT_SECONDS,
            socket_timeout=settings.REDIS_TIMEOUT_SECONDS,
            # Callers go on without the cache, so waiting for it longer is no use.
            retry=Retry(NoBackoff(), 0),
        )
        _client = redis.Redis.from_pool(pool)
    return _client


async def ping() -> None:
    """Startup connectivity check."""
    await get_redis_client().ping()


async def close_redis_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None
