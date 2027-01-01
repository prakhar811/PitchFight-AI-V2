"""ModelRouter — resolves a logical alias to a registered ModelClient.

    alias (e.g. "default", "fake")
        v
    ModelRouter.get_client(alias)
        v
    ModelClient

Routing only. ModelRouter does NOT build prompts, call PromptBuilder,
inspect MongoDB/Redis, mutate a SimulationSession, score answers, retry a
failed call, or fall back to another provider on failure — those are
future AIOrchestrator/SimulationService responsibilities, deliberately not
here.

Registration is explicit — no scanning of app/ai/providers/ to auto-discover
clients.
"""

import asyncio
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager

from app.ai.model_client import ModelClient
from app.ai.model_errors import ModelBusyError, ModelConfigurationError


class ModelRouter:
    def __init__(
        self,
        *,
        default_alias: str | None = None,
        max_concurrent: int | None = None,
        queue_seconds: float = 0.0,
        task_aliases: Mapping[str, str] | None = None,
    ) -> None:
        """`max_concurrent` model calls may run at once in this process. Others
        wait up to `queue_seconds` for their turn. None means no limit."""
        self._clients: dict[str, ModelClient] = {}
        self._default_alias = default_alias
        # Tasks that use another model than the default one.
        self.task_aliases = dict(task_aliases or {})
        self._slots = asyncio.Semaphore(max_concurrent) if max_concurrent else None
        self._queue_seconds = queue_seconds

    @asynccontextmanager
    async def slot(self) -> AsyncGenerator[None, None]:
        """Use around every model call."""
        if self._slots is None:
            yield
            return
        try:
            async with asyncio.timeout(self._queue_seconds):
                await self._slots.acquire()
        except TimeoutError as exc:
            raise ModelBusyError("The AI judge is busy. Try again in a moment") from exc
        try:
            yield
        finally:
            self._slots.release()

    def register(self, alias: str, client: ModelClient, *, replace: bool = False) -> None:
        """Register `client` under `alias`. Re-registering an existing
        alias fails unless `replace=True` is passed intentionally."""
        if alias in self._clients and not replace:
            raise ModelConfigurationError(
                f"Model alias {alias!r} is already registered; pass replace=True "
                "to intentionally replace it"
            )
        self._clients[alias] = client

    def get_client(self, alias: str | None = None, *, task: str | None = None) -> ModelClient:
        """Resolve `alias` to its registered ModelClient. Omit `alias` to
        use the alias configured for `task`, or else the default_alias."""
        if alias is None and task is not None:
            alias = self.task_aliases.get(task)
        resolved_alias = alias if alias is not None else self._default_alias
        if resolved_alias is None:
            raise ModelConfigurationError(
                "No alias given and no default_alias configured on this ModelRouter"
            )
        try:
            return self._clients[resolved_alias]
        except KeyError as exc:
            raise ModelConfigurationError(f"Unknown model alias: {resolved_alias!r}") from exc

    @property
    def default_alias(self) -> str | None:
        return self._default_alias

    @property
    def registered_aliases(self) -> frozenset[str]:
        return frozenset(self._clients)
