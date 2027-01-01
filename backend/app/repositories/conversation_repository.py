"""ConversationRepository contract.

The concrete implementation is MongoConversationRepository
(app/repositories/mongo_conversation_repository.py). This module stays the
stable abstract interface so future SimulationService / AIOrchestrator code
depends on a contract, not PyMongo directly.

Locked shape: one document per simulation, collection
`simulation_conversations`, containing an append-only list of events.

Contract note (Phase 7): `event_id`, `sequence`, and `created_at` on
ConversationEvent are persistence-assigned, not caller-assigned — see
append_event(). This isn't a structural change (all ConversationEvent
fields were already optional via total=False); it's a behavioral
clarification so sequence correctness never depends on caller discipline.
"""

import uuid
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, TypedDict


class ConversationEvent(TypedDict, total=False):
    """One event inside a simulation's conversation document.

    `metadata` is intentionally open-ended — persona-specific fields are
    never hardcoded into the repository contract.

    When passed into append_event(), `event_id`/`sequence`/`created_at`
    are ignored if present — the repository always assigns its own to
    guarantee a correct, atomic, monotonic sequence. They're populated
    fields on anything read back (get_by_simulation_id, get_latest_events,
    or the event returned by append_event itself).
    """

    event_id: str
    sequence: int
    phase: str
    event_type: str
    role: str
    content: str
    round: int
    input_mode: str
    created_at: datetime
    metadata: dict[str, Any]


class ConversationDocument(TypedDict):
    """The single Mongo document shape for one simulation's conversation."""

    simulation_id: str
    schema_version: int
    events: list[ConversationEvent]
    created_at: datetime
    updated_at: datetime


class ConversationNotFoundError(Exception):
    """Raised when an operation needs an existing conversation document and
    none exists for the given simulation_id (e.g. append_event)."""


class EventAlreadyRecordedError(Exception):
    """Nothing was saved: an `unless` event exists, or the event this one
    depends on has been replaced."""


class ConversationRepository(ABC):
    """Async contract for per-simulation conversation persistence."""

    @abstractmethod
    async def create_for_simulation(self, simulation_id: uuid.UUID) -> ConversationDocument:
        """Create the empty conversation document for a new simulation.

        Idempotent: calling this again for the same simulation_id returns
        the existing document rather than creating a duplicate.
        """

    @abstractmethod
    async def get_by_simulation_id(
        self, simulation_id: uuid.UUID
    ) -> ConversationDocument | None:
        """Fetch the conversation document, or None if it doesn't exist."""

    @abstractmethod
    async def append_event(
        self,
        simulation_id: uuid.UUID,
        event: ConversationEvent,
        *,
        unless: Sequence[Mapping[str, Any]] = (),
        given: Mapping[str, Any] | None = None,
    ) -> ConversationEvent:
        """Append one event and return it as persisted (with its assigned
        event_id, sequence, and created_at).

        Raises ConversationNotFoundError if no conversation document exists
        for simulation_id — an event is never silently dropped.

        `unless` makes an event happen once: if a saved event has all the
        given values of any entry, nothing is saved and
        EventAlreadyRecordedError is raised. Check and write are one atomic
        step, so simultaneous requests can't both pass.

        `given` is the opposite, for a reply: it is saved only while an event
        with these values, such as the message it answers, still exists.
        """

    @abstractmethod
    async def replace_event(
        self,
        simulation_id: uuid.UUID,
        old: ConversationEvent,
        event: ConversationEvent,
        *,
        unless: Sequence[Mapping[str, Any]] = (),
    ) -> ConversationEvent:
        """Put `event` in the place of `old`, with a new event_id and the same
        sequence. For a message that nobody has answered yet.

        Raises EventAlreadyRecordedError, like append_event, if an `unless`
        entry matches or `old` is no longer there. Also one atomic step."""

    @abstractmethod
    async def get_events(
        self, simulation_id: uuid.UUID, *, after: int = 0, limit: int
    ) -> list[ConversationEvent]:
        """Up to `limit` events with a sequence above `after`, oldest first."""

    @abstractmethod
    async def delete_by_simulation_id(self, simulation_id: uuid.UUID) -> None:
        """Delete the conversation document for a simulation, if it exists."""

    @abstractmethod
    async def get_latest_events(
        self, simulation_id: uuid.UUID, limit: int = 20
    ) -> list[ConversationEvent]:
        """Fetch the most recent `limit` events, in chronological order.

        Returns an empty list if the simulation has no conversation
        document or no events yet.
        """
