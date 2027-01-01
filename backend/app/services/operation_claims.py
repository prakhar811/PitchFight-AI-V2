"""One slow operation per simulation at a time, decided by PostgreSQL.

    request -> acquire() -> model call, no transaction open -> save -> release()

A claim is a token and an expiry time on the simulation's row, written by one
conditional UPDATE. Of two simultaneous requests only one can get it:

- the same request again (a double click, a client retry) waits for the first
  one, and the workflow then returns the saved result without a model call
- a different request is refused, because it was written without having seen
  the answer to the first one

The claim is released when the operation ends, whatever the outcome. If the
server dies, it expires and the next request takes over. A worker that comes
back after that has lost its claim: confirm() stops it before it saves a
scorecard, and its conversation events are refused by append_event(given=...).

What this guarantees is one accepted message and one saved result per step. It
doesn't guarantee one model call: after a crash or an expired claim the model is
asked again, and the provider may bill both calls.
"""

import asyncio
import hashlib
import json
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SimulationSession
from app.services.simulation_service import SimulationNotFoundError

POLL_SECONDS = 0.25

logger = logging.getLogger(__name__)


class OperationInProgressError(Exception):
    """Another request is working on this simulation."""


class ClaimLostError(OperationInProgressError):
    """This request took too long, and another one has taken over."""


def fingerprint(operation: str, *values: object) -> str:
    """Identifies a request without storing what the founder wrote."""
    text = json.dumps([operation, *(None if v is None else str(v) for v in values)])
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class Claim:
    simulation_id: uuid.UUID
    token: uuid.UUID
    # The same request was already running, so its result may be saved by now.
    waited: bool


class OperationClaims:
    def __init__(self, session: AsyncSession, *, lease_seconds: float) -> None:
        self.session = session
        self.lease = timedelta(seconds=lease_seconds)

    async def acquire(self, simulation_id: uuid.UUID, request: str) -> Claim:
        """Waits at most one lease for an identical request. Each check is its
        own short transaction, so waiting holds no connection or lock."""
        token = uuid.uuid4()
        give_up_at = time.monotonic() + self.lease.total_seconds()
        waited = False
        now = func.clock_timestamp()  # now() stands still inside a transaction
        while True:
            got_it = await self.session.scalar(
                update(SimulationSession)
                .where(
                    SimulationSession.id == simulation_id,
                    or_(
                        SimulationSession.operation_token.is_(None),
                        SimulationSession.operation_expires_at < now,
                    ),
                )
                .values(
                    operation_token=token,
                    operation_fingerprint=request,
                    operation_expires_at=now + self.lease,
                    updated_at=SimulationSession.updated_at,
                )
                .returning(SimulationSession.id)
                .execution_options(synchronize_session=False)
            )
            await self.session.commit()
            if got_it is not None:
                return Claim(simulation_id, token, waited)

            running = (
                await self.session.execute(
                    select(
                        SimulationSession.operation_token, SimulationSession.operation_fingerprint
                    ).where(SimulationSession.id == simulation_id)
                )
            ).one_or_none()
            await self.session.commit()
            if running is None:
                raise SimulationNotFoundError(simulation_id)
            if running.operation_token is not None:
                if running.operation_fingerprint != request or time.monotonic() > give_up_at:
                    raise OperationInProgressError(
                        "Another request for this simulation is still running. Wait for it, "
                        "then load the latest state."
                    )
                waited = True
                await asyncio.sleep(POLL_SECONDS)

    async def renew(self, claim: Claim) -> None:
        """A full lease again, before another slow step."""
        kept = await self.session.scalar(
            update(SimulationSession)
            .where(*self._mine(claim))
            .values(
                operation_expires_at=func.clock_timestamp() + self.lease,
                updated_at=SimulationSession.updated_at,
            )
            .returning(SimulationSession.id)
            .execution_options(synchronize_session=False)
        )
        await self.session.commit()
        self._ensure_kept(kept)

    async def confirm(self, claim: Claim) -> None:
        """Stops a worker that lost its claim. Nobody can take the claim over
        until this transaction ends, so what it saves next is still valid."""
        kept = await self.session.scalar(
            select(SimulationSession.id)
            .where(*self._mine(claim))
            .with_for_update(key_share=True)
        )
        self._ensure_kept(kept)

    async def release(self, claim: Claim, *, failed: bool = False) -> None:
        """Never raises: the result matters more, and the claim also expires."""
        try:
            if failed:
                await self.session.rollback()
            await self.session.execute(
                update(SimulationSession)
                .where(*self._mine(claim))
                .values(
                    operation_token=None,
                    operation_fingerprint=None,
                    operation_expires_at=None,
                    updated_at=SimulationSession.updated_at,
                )
                .execution_options(synchronize_session=False)
            )
            await self.session.commit()
        except Exception as exc:
            logger.warning(
                "Could not release the claim on %s, it will expire: %s",
                claim.simulation_id,
                type(exc).__name__,
            )

    @staticmethod
    def _mine(claim: Claim) -> tuple:
        return (
            SimulationSession.id == claim.simulation_id,
            SimulationSession.operation_token == claim.token,
        )

    @staticmethod
    def _ensure_kept(kept: uuid.UUID | None) -> None:
        if kept is None:
            raise ClaimLostError(
                "This request took too long and another one took over. Load the latest state."
            )
