"""Gives every request an ID, and writes one log line and metric per request.

The ID is in the X-Request-ID response header and in every log line of the
request. A caller may send its own, if it looks like an ID.
"""

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import log_event, request_id_var
from app.core.metrics import metrics

HEADER = "X-Request-ID"
# Strict, because the value ends up in logs and in a response header.
_VALID = re.compile(r"[A-Za-z0-9_-]{8,64}")

logger = logging.getLogger("app.request")


def _template(scope: Scope) -> str:
    """Such as /api/v1/simulations/{simulation_id}. Otherwise every ID, and
    every path a scanner tries, would be a metric of its own. (The matched
    route's own path lacks the prefixes of the routers around it.)"""
    if "route" not in scope:
        return "(unknown)"
    path: str = scope["path"]
    for name, value in (scope.get("path_params") or {}).items():
        path = path.replace(f"/{value}", f"/{{{name}}}", 1)
    return path


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        given = Headers(scope=scope).get(HEADER, "")
        request_id = given if _VALID.fullmatch(given) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        status = 0
        start = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[HEADER] = request_id
            await send(message)

        error: str | None = None
        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            # Answered here, so that a 500 has the ID and CORS headers too. It is
            # raised again for the server to log.
            error = type(exc).__name__
            if not status:
                response = JSONResponse({"detail": "Internal Server Error"}, 500)
                await response(scope, receive, send_with_id)
            raise
        finally:
            self._record(scope, status, time.perf_counter() - start, error)
            request_id_var.reset(token)

    @staticmethod
    def _record(scope: Scope, status: int, seconds: float, error: str | None) -> None:
        route = _template(scope)
        # 0: the client or the server went away before there was an answer.
        method = scope["method"] if route != "(unknown)" else "-"
        metrics.count("http_requests_total", status=status, method=method, route=route)
        metrics.observe("http_request_seconds", seconds, method=method, route=route)
        level = logging.ERROR if status >= 500 or error else logging.INFO
        log_event(
            logger,
            level,
            "http_request",
            method=method,
            route=route,
            status=status,
            duration_ms=round(seconds * 1000),
            simulation_id=(scope.get("path_params") or {}).get("simulation_id"),
            error=error,
        )
