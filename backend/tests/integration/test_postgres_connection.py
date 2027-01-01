"""A PostgreSQL that accepts connections but stops answering."""

import asyncio
import time

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.database.postgres import DroppingConnection
from scripts.check_reliability import Gate, _with_port


@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.asyncio
async def test_frozen_server_cannot_hold_a_request(cancelled) -> None:
    """asyncpg itself waits forever here, in both cases."""
    gate = Gate(settings.DATABASE_URL)
    port = await gate.listen()
    engine = create_async_engine(
        _with_port(settings.DATABASE_URL, port),
        connect_args={"command_timeout": 30 if cancelled else 0.5, "connection_class": DroppingConnection},
    )

    async def query() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
            gate.open.clear()
            await connection.execute(text("SELECT 2"))

    try:
        started = time.perf_counter()
        task = asyncio.create_task(asyncio.wait_for(query(), 0.5 if cancelled else None))
        done, _ = await asyncio.wait({task}, timeout=6)
        assert done, "still waiting"
        assert task.exception() is not None
        assert time.perf_counter() - started < 5
        gate.open.set()
        async with engine.connect() as connection:
            assert await connection.scalar(text("SELECT 3")) == 3
    finally:
        gate.open.set()
        await engine.dispose()
        gate.close()


@pytest.mark.asyncio
async def test_server_is_still_asked_to_stop_the_query() -> None:
    url = settings.DATABASE_URL.replace("+asyncpg", "")
    watcher = await asyncpg.connect(url)
    worker = await asyncpg.connect(url, connection_class=DroppingConnection)
    pid = worker.get_server_pid()
    try:
        with pytest.raises(TimeoutError):
            await worker.execute("SELECT pg_sleep(20)", timeout=0.3)
        assert worker.is_closed()
        for _ in range(30):
            if not await watcher.fetchval("SELECT count(*) FROM pg_stat_activity WHERE pid = $1", pid):
                return
            await asyncio.sleep(0.1)
        pytest.fail("the query is still running")
    finally:
        await watcher.close()
