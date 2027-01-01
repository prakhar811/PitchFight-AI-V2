"""Request limits through the real app and Redis."""

import uuid

import httpx
import pytest

from app.core import rate_limit
from app.core.config import settings
from app.main import app
from scripts.test_live_end_to_end import PASSWORD
from tests.integration.test_api_hardening import _new
from tests.integration.test_concurrency import _at_once, _start_body
from tests.integration.test_fake_provider_workflow import (  # noqa: F401
    STRONG_ANSWER,
    client,
)
from tests.integration.test_scoring_workflow import model  # noqa: F401


@pytest.fixture(autouse=True)
def _limits_on(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(rate_limit, "_local", rate_limit._Local())


def _from(address: str, headers=None) -> httpx.AsyncClient:
    """A caller with an address of their own: 198.18.0.0/15 is for tests."""
    transport = httpx.ASGITransport(app=app, client=(address, 1234))
    return httpx.AsyncClient(
        transport=transport, base_url="http://testserver/api/v1", headers=headers
    )


def _address() -> str:
    number = uuid.uuid4().int
    return f"198.18.{number % 256}.{number // 256 % 256}"


async def _email(client) -> str:  # noqa: F811
    return (await client.get("/auth/me")).json()["email"]


async def _login(http, email: str, password: str = "wrong-password") -> httpx.Response:
    return await http.post("/auth/login", json={"email": email, "password": password})


async def test_password_guessing_is_stopped_for_known_and_unknown_accounts(
    client,  # noqa: F811
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "LOGIN_LIMIT_PER_ACCOUNT_AND_SOURCE", 3)
    known = await _email(client)
    answers = []
    for email in (known, f"{uuid.uuid4()}@example.com"):
        async with _from(_address()) as http:
            replies = [await _login(http, email) for _ in range(4)]
            # Changing capitals doesn't make it another account.
            replies.append(await _login(http, email.upper()))
        answers.append([(r.status_code, r.json()) for r in replies])
        assert 1 <= int(replies[-1].headers["Retry-After"]) <= 900
    assert [status for status, _ in answers[0]] == [401, 401, 401, 429, 429]
    assert answers[0] == answers[1]  # nothing shows which account exists

    async with _from(_address()) as http:  # the owner isn't locked out
        assert (await _login(http, known, PASSWORD)).status_code == 200


async def test_correct_password_clears_earlier_mistakes(client, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "LOGIN_LIMIT_PER_ACCOUNT_AND_SOURCE", 3)
    email = await _email(client)
    async with _from(_address()) as http:
        for _ in range(3):
            statuses = [(await _login(http, email)).status_code for _ in range(2)]
            assert statuses == [401, 401]
            assert (await _login(http, email, PASSWORD)).status_code == 200


async def test_one_source_cannot_try_many_accounts(client, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "LOGIN_LIMIT_PER_SOURCE", 3)
    # A made-up X-Forwarded-For doesn't make it another source.
    async with _from(_address()) as http:
        statuses = [
            (
                await http.post(
                    "/auth/login",
                    json={"email": f"{uuid.uuid4()}@example.com", "password": "wrong-password"},
                    headers={"X-Forwarded-For": f"1.1.1.{n}"},
                )
            ).status_code
            for n in range(4)
        ]
    assert statuses == [401, 401, 401, 429]


async def test_many_sources_cannot_try_one_account(client, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "LOGIN_LIMIT_PER_ACCOUNT", 3)
    email = f"{uuid.uuid4()}@example.com"
    statuses = []
    for _ in range(4):
        async with _from(_address()) as http:
            statuses.append((await _login(http, email)).status_code)
    assert statuses == [401, 401, 401, 429]


async def test_registration_is_limited_per_source(client, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(settings, "REGISTER_LIMIT_PER_SOURCE", 2)
    taken = {"email": await _email(client), "password": PASSWORD}
    async with _from(_address()) as http:
        statuses = [(await http.post("/auth/register", json=taken)).status_code for _ in range(3)]
    assert statuses == [409, 409, 429]


async def test_ai_limit_belongs_to_the_user_and_stops_before_the_model(
    client,  # noqa: F811
    model,  # noqa: F811
    monkeypatch,
) -> None:
    simulation_id = await _new(client)
    monkeypatch.setattr(settings, "AI_LIMIT_PER_USER_MINUTE", 1)
    calls = len(model.requests)
    # Any address, and any route that can ask the model: it's the same user.
    for action, body in (
        ("answer", {"answer": STRONG_ANSWER}),
        ("retry", {"original_answer": "a", "retry_answer": "b"}),
        ("deal", {"message": "$25k for 4%"}),
    ):
        async with _from(_address(), dict(client.headers)) as http:
            reply = await http.post(f"/simulations/{simulation_id}/{action}", json=body)
        assert reply.status_code == 429, action
        assert reply.json()["code"] == "rate_limited"
        assert 1 <= int(reply.headers["Retry-After"]) <= 60
    assert len(model.requests) == calls
    assert (await client.get(f"/simulations/{simulation_id}")).status_code == 200


async def test_simultaneous_starts_cannot_slip_past_the_limit(
    client,  # noqa: F811
    model,  # noqa: F811
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "START_LIMIT_PER_USER", 2)
    body = await _start_body(client)
    replies = await _at_once(client, "/simulations", *[body] * 5)
    assert sorted(r.status_code for r in replies) == [201, 201, 429, 429, 429]
