"""Counts requests per caller and refuses those over a limit.

Counters live in Redis, so that all server processes share them. If Redis can't
be reached, each process counts in its own memory: the limits get looser with
several processes but never disappear.

Windows are fixed (a limit per quarter of an hour starts again at :00, :15 ...),
so a caller can use up to twice the limit around a boundary. That is accepted
for one atomic Redis command per check.
"""

import hashlib
import ipaddress
import logging
import math
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

import redis.asyncio as redis
from redis.exceptions import RedisError

from app.core.logging import log_event
from app.core.metrics import metrics

logger = logging.getLogger(__name__)

MAX_LOCAL_KEYS = 50_000


class RateLimitedError(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many requests. Wait a moment and try again.")
        self.retry_after = retry_after


@dataclass(frozen=True)
class Limit:
    name: str  # in metrics and logs
    requests: int
    seconds: int


class _Local:
    """This process's own counters, used while Redis is away."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.ends_at: dict[str, float] = {}

    def add(self, key: str, ends_at: float) -> int:
        if len(self.counts) >= MAX_LOCAL_KEYS and key not in self.counts:
            now = time.time()
            for old in [k for k, end in self.ends_at.items() if end <= now] or list(self.counts)[:1000]:
                self.forget(old)
        self.counts[key] += 1
        self.ends_at[key] = ends_at
        return self.counts[key]

    def forget(self, key: str) -> None:
        self.counts.pop(key, None)
        self.ends_at.pop(key, None)


_local = _Local()


class RateLimiter:
    def __init__(self, client: redis.Redis, *, enabled: bool = True) -> None:
        self.client = client
        self.enabled = enabled

    async def check(self, limit: Limit, caller: str) -> None:
        """Counts this request, and raises RateLimitedError if it is one too
        many. Counting first means simultaneous requests can't slip through."""
        if not self.enabled:
            return
        now = time.time()
        window = int(now // limit.seconds)
        ends_at = (window + 1) * limit.seconds
        used = await self._add(self._key(limit, caller, window), ends_at, limit.seconds)
        if used > limit.requests:
            metrics.count("rate_limited_total", limit=limit.name)
            if used == limit.requests + 1:  # once per window, not once per request
                log_event(logger, logging.WARNING, "rate_limited", limit=limit.name)
            raise RateLimitedError(max(1, math.ceil(ends_at - now)))

    async def forget(self, limit: Limit, caller: str) -> None:
        """After a correct password, earlier typing mistakes no longer count."""
        if not self.enabled:
            return
        key = self._key(limit, caller, int(time.time() // limit.seconds))
        _local.forget(key)
        try:
            await self.client.delete(key)
        except (RedisError, OSError):
            pass  # the earlier mistakes count until the window ends

    async def _add(self, key: str, ends_at: float, seconds: int) -> int:
        try:
            async with self.client.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, seconds + 1)
                used, _ = await pipe.execute()
            return int(used)
        except (RedisError, OSError) as exc:
            metrics.count("rate_limit_fallback_total")
            log_event(logger, logging.WARNING, "rate_limit_fallback", error=type(exc).__name__)
            return _local.add(key, ends_at)

    @staticmethod
    def _key(limit: Limit, caller: str, window: int) -> str:
        # Hashed: callers are email and IP addresses.
        digest = hashlib.sha256(caller.encode("utf-8", "replace")).hexdigest()[:32]
        return f"ratelimit:{limit.name}:{digest}:{window}"


def client_address(peer: str | None, forwarded_for: str | None, trusted: Iterable[str]) -> str:
    """Who sent the request.

    X-Forwarded-For can be written by anyone, so it only counts if the direct
    connection comes from a trusted proxy, and then only the part that trusted
    proxies added: read from the right, the first address that isn't ours."""
    networks = [ipaddress.ip_network(value, strict=False) for value in trusted]

    def is_trusted(address: str) -> bool:
        try:
            return any(ipaddress.ip_address(address) in network for network in networks)
        except ValueError:
            return False

    source = peer or "unknown"
    if forwarded_for and is_trusted(source):
        for hop in reversed([part.strip() for part in forwarded_for.split(",")]):
            try:
                ipaddress.ip_address(hop)
            except ValueError:
                break
            source = hop
            if not is_trusted(hop):
                break
    try:
        address = ipaddress.ip_address(source)
    except ValueError:
        return source
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # One customer usually gets a whole /64, so it counts as one caller.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)
