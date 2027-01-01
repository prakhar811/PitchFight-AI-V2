"""Isolation and cleanup for live tests that run against the dev databases.

A LiveTestRun owns everything one script execution creates:

- The run has a unique ID, and its user's email contains that ID. Every
  pitch, simulation and scorecard belongs to that user, so ownership in
  Postgres is a complete record of what the run created, even if the script
  died before it learned an ID.
- Conversations and live state go to a separate MongoDB database and Redis
  index, never the ones the app uses.
- cleanup() deletes by exact ID only. It never matches by pattern, empties a
  collection or flushes a database.
"""

import uuid
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

import redis.asyncio as redis
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import delete, select

from app.core.config import settings
from app.database.mongo import CONVERSATIONS_COLLECTION, get_mongo_client
from app.database.postgres import async_session_maker
from app.models import Pitch, SimulationSession, User
from app.repositories.mongo_conversation_repository import MongoConversationRepository
from app.repositories.redis_session_state_repository import RedisSessionStateRepository

LIVE_TEST_MONGO_DB = "pitchfight_live_test"
LIVE_TEST_REDIS_INDEX = 14  # the app uses 0, the integration tests 15


class CleanupIncompleteError(Exception):
    """Some of the run's data could not be deleted. Its Postgres rows were
    kept, so cleanup can find the rest when it is run again."""


def live_test_conversations() -> AsyncCollection:
    return get_mongo_client()[LIVE_TEST_MONGO_DB][CONVERSATIONS_COLLECTION]


def live_test_redis() -> redis.Redis:
    # Replace the index inside the URL: one given there wins over a db= argument.
    parts = urlsplit(settings.REDIS_URL)
    url = urlunsplit(parts._replace(path=f"/{LIVE_TEST_REDIS_INDEX}"))
    return redis.from_url(url, decode_responses=True)


@dataclass
class LiveTestRun:
    conversations: AsyncCollection
    redis_client: redis.Redis
    run_id: uuid.UUID = field(default_factory=uuid.uuid4)
    # IDs the script was told about. cleanup() adds any others it finds.
    simulation_ids: set[uuid.UUID] = field(default_factory=set)

    @property
    def email(self) -> str:
        return f"live-test-{self.run_id}@example.com"

    async def cleanup(self) -> None:
        """Delete what this run created. Safe after a failure at any point,
        and safe to call again."""
        async with async_session_maker() as session:
            user_id = await session.scalar(select(User.id).where(User.email == self.email))
            if user_id is not None:
                owned = select(SimulationSession.id).where(SimulationSession.user_id == user_id)
                self.simulation_ids.update(await session.scalars(owned))

        conversations = MongoConversationRepository(self.conversations)
        live_state = RedisSessionStateRepository(self.redis_client)
        errors: list[Exception] = []
        for simulation_id in self.simulation_ids:
            for remove in (conversations.delete_by_simulation_id, live_state.delete_state):
                try:
                    await remove(simulation_id)
                except Exception as exc:  # noqa: BLE001 — try the rest, then report
                    errors.append(exc)
        if errors:
            raise CleanupIncompleteError(
                f"{len(errors)} deletions failed for run {self.run_id}: {errors[0]}"
            ) from errors[0]

        # Last, because these rows are the record of what else to delete.
        if user_id is not None:
            async with async_session_maker() as session:
                await session.execute(
                    delete(SimulationSession).where(SimulationSession.user_id == user_id)
                )
                await session.execute(delete(Pitch).where(Pitch.user_id == user_id))
                await session.execute(delete(User).where(User.id == user_id))
                await session.commit()
