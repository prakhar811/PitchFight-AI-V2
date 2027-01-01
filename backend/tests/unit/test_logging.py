"""What gets into the logs, what never does, and the process's metrics."""

import io
import json
import logging

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.exc import OperationalError

from app.api.request_context import RequestContextMiddleware
from app.core.logging import JsonFormatter, TextFormatter, log_event, simulation_context
from app.core.metrics import MAX_SERIES, Metrics, metrics

SECRET = "my-secret-pitch"


@pytest.fixture(params=[JsonFormatter, TextFormatter])
def output(request):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(request.param())
    root, ours = logging.getLogger(), logging.getLogger("app")
    level = ours.level
    root.addHandler(handler)
    ours.setLevel(logging.INFO)
    yield stream
    ours.setLevel(level)
    root.removeHandler(handler)


def test_exceptions_are_logged_without_their_text(output) -> None:
    def fail() -> None:
        try:
            raise ValueError(SECRET)
        except ValueError as exc:
            raise OperationalError(f"INSERT {SECRET}", {"p": SECRET}, exc) from exc

    try:
        fail()
    except OperationalError:
        logging.getLogger("test").exception("Saving failed")
    text = output.getvalue()
    assert SECRET not in text
    assert "OperationalError <- ValueError" in text and "test_logging.py" in text


def test_json_lines_have_the_documented_fields() -> None:
    record = logging.LogRecord("app.x", logging.INFO, __file__, 1, "%s", ("done n=1",), None)
    record.event, record.fields = "done", {"n": 1}
    with simulation_context("sim-1"):
        line = json.loads(JsonFormatter().format(record))
    assert line.pop("timestamp").endswith("+00:00")
    assert line == {
        "level": "INFO", "logger": "app.x", "event": "done", "simulation_id": "sim-1", "n": 1,
    }  # fmt: skip


def test_a_line_break_cannot_fake_a_json_line() -> None:
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "a\n{}", (), None)
    assert "\n" not in JsonFormatter().format(record)


@pytest.fixture
async def http():
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)

    @app.get("/items/{item_id}")
    async def item(item_id: str) -> dict:
        log_event(logging.getLogger("app.test"), logging.INFO, "inside")
        if item_id == "broken":
            raise RuntimeError(SECRET)
        return {}

    metrics.reset()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    metrics.reset()


@pytest.mark.parametrize(
    "given", ["", "short", "x" * 65, "has space in it", "semi;colon;here", "caf\u00e9-caf\u00e9".encode()]
)
async def test_unusable_request_ids_are_replaced(http, given) -> None:
    response = await http.get("/items/1", headers={"X-Request-ID": given})
    assert len(response.headers["X-Request-ID"]) == 32


async def test_request_id_is_in_every_line_of_the_request(http, output) -> None:
    response = await http.get("/items/1?q=" + SECRET, headers={"X-Request-ID": "client-id-1"})
    assert response.headers["X-Request-ID"] == "client-id-1"
    lines = [line for line in output.getvalue().splitlines() if "inside" in line or "http_request" in line]
    assert len(lines) == 2 and all("client-id-1" in line for line in lines)
    assert SECRET not in output.getvalue()


async def test_a_crash_is_a_500_with_an_id_and_without_details(http, output) -> None:
    response = await http.get("/items/broken")
    assert response.status_code == 500 and response.json() == {"detail": "Internal Server Error"}
    assert response.headers["X-Request-ID"]
    assert SECRET not in output.getvalue() and "RuntimeError" in output.getvalue()


async def test_metrics_use_route_templates(http) -> None:
    for path in ("/items/1", "/items/2", "/scanner/1", "/scanner/2"):
        await http.get(path)
    count = metrics.value
    assert count("http_requests_total", method="GET", route="/items/{item_id}", status=200) == 2
    assert count("http_requests_total", method="-", route="(unknown)", status=404) == 2
    assert "scanner" not in metrics.render()


def test_metrics_text_and_size_limit() -> None:
    own = Metrics()
    own.observe("call_seconds", 0.3, task='a"b')
    text = own.render()
    assert 'call_seconds_bucket{task="a\\"b",le="0.25"} 0' in text
    assert 'call_seconds_bucket{task="a\\"b",le="0.5"} 1' in text
    assert 'call_seconds_count{task="a\\"b"} 1' in text
    for number in range(MAX_SERIES + 50):
        own.count("n_total", label=number)
    assert own.render().count("n_total{") == MAX_SERIES
