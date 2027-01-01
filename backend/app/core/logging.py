"""Structured logs that are safe to keep.

Every line carries the time, level, logger, message, the request's ID and, inside
a simulation request, the simulation's ID. `log_event` adds named fields.

What must never be logged: passwords, tokens, keys, connection strings, pitches,
conversations, prompts, or a provider's answer. Exception messages can contain
any of those (SQLAlchemy quotes SQL, Pydantic quotes the input), so an exception
is logged as its type and the code locations it passed through, never its text.
"""

import json
import logging
import sys
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
simulation_id_var: ContextVar[str | None] = ContextVar("simulation_id", default=None)

_MAX_FRAMES = 12


@contextmanager
def simulation_context(simulation_id: object) -> Iterator[None]:
    token = simulation_id_var.set(str(simulation_id))
    try:
        yield
    finally:
        simulation_id_var.reset(token)


def log_event(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """One line with named fields. Pass IDs, counts and categories only."""
    fields = {key: value for key, value in fields.items() if value is not None}
    text = " ".join([event, *(f"{key}={value}" for key, value in fields.items())])
    logger.log(level, "%s", text, extra={"event": event, "fields": fields})


def describe_exception(
    exc_info: tuple[type[BaseException], BaseException, TracebackType | None]
    | tuple[None, None, None],
) -> dict[str, Any] | None:
    kind, error, trace = exc_info
    if kind is None or error is None:
        return None
    chain = [kind.__name__]
    cause = error.__cause__
    while cause is not None and len(chain) < 5:
        chain.append(type(cause).__name__)
        cause = cause.__cause__
    frames = traceback.extract_tb(trace)[-_MAX_FRAMES:]
    return {
        "type": " <- ".join(chain),
        "at": [f"{frame.filename}:{frame.lineno} {frame.name}" for frame in frames],
    }


def _context() -> dict[str, str]:
    values = {"request_id": request_id_var.get(), "simulation_id": simulation_id_var.get()}
    return {key: value for key, value in values.items() if value}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", None) or record.getMessage(),
            **_context(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info and (error := describe_exception(record.exc_info)):
            line["exception"] = error
        return json.dumps(line, default=str, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    """The same facts for a person reading a terminal."""

    def format(self, record: logging.LogRecord) -> str:
        time = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        context = "".join(f" {key}={value}" for key, value in _context().items())
        text = f"{time} {record.levelname:<7} {record.name}: {record.getMessage()}{context}"
        if record.exc_info and (error := describe_exception(record.exc_info)):
            text += f"\n  {error['type']}" + "".join(f"\n    at {at}" for at in error["at"])
        return text


def configure_logging(log_format: str, level: str) -> None:
    """Called when the server starts, after uvicorn has set up its own logging.
    Importing the app, as tests and scripts do, changes nothing."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter() if log_format == "json" else TextFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers, logger.propagate = [], True
    # Replaced by one line per request with an ID and a duration. Uvicorn's own
    # includes the query string.
    access = logging.getLogger("uvicorn.access")
    access.handlers, access.propagate = [], False
    for name in ("httpx", "httpcore", "openai", "pymongo"):  # may log URLs or bodies
        logging.getLogger(name).setLevel(logging.WARNING)
