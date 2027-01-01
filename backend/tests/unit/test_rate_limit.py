"""Counting requests, with and without Redis, and who counts as the caller."""

import asyncio

import pytest
from pydantic import ValidationError
from redis.asyncio import Connection, Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import rate_limit
from app.core.config import Settings
from app.core.rate_limit import Limit, RateLimitedError, RateLimiter, client_address
from app.database.redis import PausingConnectionPool

LIMIT = Limit("test", 3, 3600)


class _DownRedis:
    def pipeline(self, *_, **__):
        raise RedisConnectionError("down")

    delete = pipeline


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(rate_limit, "_local", rate_limit._Local())


async def test_limits_still_apply_without_redis() -> None:
    limiter = RateLimiter(_DownRedis())
    results = await asyncio.gather(
        *(limiter.check(LIMIT, "a@example.com") for _ in range(5)), return_exceptions=True
    )
    assert [type(r) for r in results].count(RateLimitedError) == 2
    await limiter.check(LIMIT, "b@example.com")
    await limiter.forget(LIMIT, "a@example.com")
    await limiter.check(LIMIT, "a@example.com")


async def test_redis_is_left_alone_for_a_moment_after_a_failure(monkeypatch) -> None:
    connects = 0

    async def refused(self):
        nonlocal connects
        connects += 1
        raise RedisConnectionError("down")

    monkeypatch.setattr(Connection, "connect", refused)
    client = Redis.from_pool(
        PausingConnectionPool.from_url("redis://127.0.0.1:1", retry=Retry(NoBackoff(), 0))
    )
    for _ in range(3):
        with pytest.raises(RedisConnectionError):
            await client.get("x")
    assert connects == 1
    client.connection_pool._paused_until = 0.0
    with pytest.raises(RedisConnectionError):
        await client.get("x")
    assert connects == 2


async def test_wait_is_until_the_window_ends(monkeypatch) -> None:
    now = 7200.0 + 3000
    monkeypatch.setattr(rate_limit.time, "time", lambda: now)
    limiter = RateLimiter(_DownRedis())
    for _ in range(3):
        await limiter.check(LIMIT, "a")
    with pytest.raises(RateLimitedError) as error:
        await limiter.check(LIMIT, "a")
    assert error.value.retry_after == 600
    now += 600
    await limiter.check(LIMIT, "a")


def test_local_counters_cannot_grow_without_end(monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "MAX_LOCAL_KEYS", 100)
    local = rate_limit._Local()
    for number in range(1000):
        local.add(str(number), ends_at=4e9)
    assert len(local.counts) <= 101


@pytest.mark.parametrize(
    "peer, header, trusted, expected",
    [
        ("9.9.9.9", "1.1.1.1", [], "9.9.9.9"),  # anyone can write the header
        ("9.9.9.9", "1.1.1.1", ["10.0.0.0/8"], "9.9.9.9"),
        ("10.0.0.1", "1.1.1.1", ["10.0.0.0/8"], "1.1.1.1"),
        # The client wrote 6.6.6.6 itself. Our proxy added 1.1.1.1.
        ("10.0.0.1", "6.6.6.6, 1.1.1.1", ["10.0.0.0/8"], "1.1.1.1"),
        ("10.0.0.1", "6.6.6.6, 1.1.1.1, 10.0.0.2", ["10.0.0.0/8"], "1.1.1.1"),
        ("10.0.0.1", "1.1.1.1, rubbish", ["10.0.0.0/8"], "10.0.0.1"),
        ("10.0.0.1", "", ["10.0.0.0/8"], "10.0.0.1"),
        ("2001:db8::1", None, [], "2001:db8::/64"),
        ("::ffff:1.2.3.4", None, [], "1.2.3.4"),
        (None, None, [], "unknown"),
    ],
)
def test_client_address(peer, header, trusted, expected) -> None:
    assert client_address(peer, header, trusted) == expected


def test_mistyped_proxies_stop_the_server() -> None:
    with pytest.raises(ValidationError):
        Settings(TRUSTED_PROXIES="10.0.0.0/8, 10.0.0")
