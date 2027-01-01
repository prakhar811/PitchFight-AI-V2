"""PostgreSQL connection layer.

Async SQLAlchemy engine, session factory, and the declarative base used
by all ORM models. Alembic imports `Base.metadata` from here.
"""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import suppress

import asyncpg  # type: ignore[import-untyped]
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


# A healthy server answers both at once.
CLOSE_SECONDS = 1.0
_cancelling: set[asyncio.Task[None]] = set()


class DroppingConnection(asyncpg.Connection):
    """Is dropped when its query times out or is cancelled. The pool opens another.

    asyncpg would keep it and wait, without a limit, until the server confirms that
    the query stopped. A server that hangs never does, so the request would hang
    too, whatever command_timeout says."""

    def _cancel_current_command(self, waiter: asyncio.Future[None]) -> None:
        loop = asyncio.get_running_loop()
        # Reads the server's process id first, so it has to be scheduled first.
        task = loop.create_task(self._ask_server_to_stop(waiter))
        _cancelling.add(task)
        task.add_done_callback(_cancelling.discard)
        loop.call_soon(self.terminate)

    async def _ask_server_to_stop(self, waiter: asyncio.Future[None]) -> None:
        with suppress(TimeoutError):
            async with asyncio.timeout(CLOSE_SECONDS):
                await self._cancel(waiter)

    async def close(self, *, timeout: float | None = None) -> None:
        async with asyncio.timeout(CLOSE_SECONDS if timeout is None else min(timeout, CLOSE_SECONDS)):
            await super().close(timeout=timeout)


engine = create_async_engine(
    settings.DATABASE_URL,
    future=True,
    # Replaces connections that died while idle, for example in a restart.
    pool_pre_ping=True,
    pool_timeout=settings.DATABASE_CONNECT_TIMEOUT_SECONDS,
    connect_args={
        "timeout": settings.DATABASE_CONNECT_TIMEOUT_SECONDS,
        "command_timeout": settings.DATABASE_COMMAND_TIMEOUT_SECONDS,
        "connection_class": DroppingConnection,
    },
    # Keeps pitches and password hashes out of error messages.
    hide_parameters=True,
)

async_session_maker = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a request-scoped async session."""
    async with async_session_maker() as session:
        yield session
