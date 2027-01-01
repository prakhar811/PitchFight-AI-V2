"""Concrete ConversationRepository backed by MongoDB.

    SimulationService (future)
            v
    ConversationRepository (contract)
            v
    MongoConversationRepository (this module)
            v
    MongoDB — collection `simulation_conversations`
"""

import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from enum import Enum
from typing import Any, cast

from pymongo import ReturnDocument
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import DuplicateKeyError

from app.repositories.base import clamp_limit
from app.repositories.conversation_repository import (
    ConversationDocument,
    ConversationEvent,
    ConversationNotFoundError,
    ConversationRepository,
    EventAlreadyRecordedError,
)

SCHEMA_VERSION = 1


def _bson_safe(value: Any) -> Any:
    """Normalize a value for BSON storage.

    UUID -> str, Enum -> its .value, recursing through dicts/lists.
    Everything else (str/int/float/bool/None/datetime) is already
    BSON-native and passes through unchanged.
    """
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {key: _bson_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple)):
        return [_bson_safe(item) for item in value]
    return value


def _new_event(event: ConversationEvent, now: datetime) -> dict[str, Any]:
    """event_id, sequence and created_at are always assigned here, never by the
    caller. See the contract note in conversation_repository.py."""
    stored = _bson_safe(dict(event))
    stored.pop("sequence", None)
    return stored | {"event_id": str(uuid.uuid4()), "created_at": now}


def _has_event(match: Mapping[str, Any]) -> dict[str, Any]:
    """$eq, so that text starting with "$" is compared as text."""
    return {"events": {"$elemMatch": {key: {"$eq": value} for key, value in match.items()}}}


def _to_conversation_document(raw: dict[str, Any]) -> ConversationDocument:
    return ConversationDocument(
        simulation_id=raw["simulation_id"],
        schema_version=raw["schema_version"],
        events=raw.get("events", []),
        created_at=raw["created_at"],
        updated_at=raw["updated_at"],
    )


class MongoConversationRepository(ConversationRepository):
    def __init__(self, collection: AsyncCollection) -> None:
        self._collection = collection

    async def create_for_simulation(self, simulation_id: uuid.UUID) -> ConversationDocument:
        sim_id = str(simulation_id)
        now = datetime.now(timezone.utc)
        try:
            await self._collection.update_one(
                {"simulation_id": sim_id},
                {
                    "$setOnInsert": {
                        "simulation_id": sim_id,
                        "schema_version": SCHEMA_VERSION,
                        "events": [],
                        "created_at": now,
                        "updated_at": now,
                    }
                },
                upsert=True,
            )
        except DuplicateKeyError:
            # Another concurrent call created it first — idempotent either way.
            pass

        document = await self._collection.find_one({"simulation_id": sim_id})
        if document is None:
            raise RuntimeError(f"Conversation for simulation_id={sim_id} vanished after upsert")
        return _to_conversation_document(document)

    async def get_by_simulation_id(
        self, simulation_id: uuid.UUID
    ) -> ConversationDocument | None:
        document = await self._collection.find_one({"simulation_id": str(simulation_id)})
        if document is None:
            return None
        return _to_conversation_document(document)

    async def append_event(
        self,
        simulation_id: uuid.UUID,
        event: ConversationEvent,
        *,
        unless: Sequence[Mapping[str, Any]] = (),
        given: Mapping[str, Any] | None = None,
    ) -> ConversationEvent:
        sim_id = str(simulation_id)
        now = datetime.now(timezone.utc)
        stored_event = _new_event(event, now)

        # Atomic aggregation-pipeline update: `sequence` is computed
        # server-side from the array's current length at the moment this
        # single-document write applies, so concurrent appends can never
        # race each other into assigning the same sequence — MongoDB
        # serializes writes to one document. One round trip: the same
        # operation both writes and returns the persisted event.
        query: dict[str, Any] = {"simulation_id": sim_id}
        if unless:
            query["$nor"] = [_has_event(match) for match in unless]
        if given:
            query |= _has_event(given)
        result_doc = await self._collection.find_one_and_update(
            query,
            [
                {
                    "$set": {
                        "events": {
                            "$concatArrays": [
                                "$events",
                                [
                                    {
                                        "$mergeObjects": [
                                            # Literal, or MongoDB reads text such
                                            # as "$25k for 4%" as a field path and
                                            # saves the event without it.
                                            {"$literal": stored_event},
                                            {"sequence": {"$add": [{"$size": "$events"}, 1]}},
                                        ]
                                    }
                                ],
                            ]
                        },
                        "updated_at": now,
                    }
                }
            ],
            projection={"events": {"$slice": -1}, "_id": 0},
            return_document=ReturnDocument.AFTER,
        )

        if result_doc is None:
            if (unless or given) and await self._collection.find_one({"simulation_id": sim_id}, {"_id": 1}):
                raise EventAlreadyRecordedError(f"Event already recorded for {sim_id}")
            raise ConversationNotFoundError(
                f"No conversation document exists for simulation_id={sim_id}"
            )
        return result_doc["events"][0]

    async def replace_event(
        self,
        simulation_id: uuid.UUID,
        old: ConversationEvent,
        event: ConversationEvent,
        *,
        unless: Sequence[Mapping[str, Any]] = (),
    ) -> ConversationEvent:
        now = datetime.now(timezone.utc)
        stored_event = _new_event(event, now) | {"sequence": old["sequence"]}
        query = {"simulation_id": str(simulation_id)} | _has_event({"event_id": old["event_id"]})
        if unless:
            query["$nor"] = [_has_event(match) for match in unless]
        result = await self._collection.update_one(
            query,
            {"$set": {"events.$[old]": stored_event, "updated_at": now}},
            array_filters=[{"old.event_id": old["event_id"]}],
        )
        if not result.matched_count:
            raise EventAlreadyRecordedError(f"Event can't be replaced for {simulation_id}")
        return cast(ConversationEvent, stored_event)

    async def get_events(
        self, simulation_id: uuid.UUID, *, after: int = 0, limit: int
    ) -> list[ConversationEvent]:
        # Events are only ever appended, so number N is at position N - 1.
        document = await self._collection.find_one(
            {"simulation_id": str(simulation_id)},
            projection={"events": {"$slice": [after, limit]}, "_id": 0},
        )
        return document.get("events", []) if document else []

    async def delete_by_simulation_id(self, simulation_id: uuid.UUID) -> None:
        await self._collection.delete_one({"simulation_id": str(simulation_id)})

    async def get_latest_events(
        self, simulation_id: uuid.UUID, limit: int = 20
    ) -> list[ConversationEvent]:
        document = await self._collection.find_one(
            {"simulation_id": str(simulation_id)},
            projection={"events": {"$slice": -clamp_limit(limit)}, "_id": 0},
        )
        if document is None:
            return []
        return document.get("events", [])
