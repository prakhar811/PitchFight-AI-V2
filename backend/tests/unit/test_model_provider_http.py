"""Provider tests over real HTTP, against a local stand-in for the
OpenAI-compatible API that vLLM and NVIDIA expose.

test_vllm_model_client.py mocks the OpenAI SDK away. Here the real SDK talks
to a real socket, which is what proves stream parsing, timeouts, mid-stream
failures and connection release. No GPU, credentials or internet needed.
"""

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from app.ai import AIOrchestrator, AIOutputParseError
from app.ai.model_client import ModelClient
from app.ai.model_errors import (
    ModelConfigurationError,
    ModelRateLimitedError,
    ModelRequestError,
    ModelResponseError,
    ModelStartingError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.model_router import ModelRouter
from app.ai.providers import FakeModelClient, NvidiaModelClient, VLLMModelClient
from app.ai.providers.openai_compatible import BLANK_LINES
from app.ai.schemas import (
    BattleFollowupRequest,
    ModelRequest,
    ModelResponseFormat,
    ModelStreamChunk,
)
from app.api import deps
from app.models.enums import Difficulty

MODEL = "test-model"
WORDS = ["What ", "evidence ", "supports ", "that?"]


class StubServer:
    """Behaviour is chosen per test through `mode`."""

    def __init__(self) -> None:
        self.reset()
        self.base_url = ""
        self.app = FastAPI()
        self.app.get("/v1/models")(self.models)
        self.app.post("/v1/chat/completions")(self.chat)

    def reset(self) -> None:
        self.mode = "ok"
        self.answer = "".join(WORDS)
        self.requests: list[dict] = []
        self.auth_headers: list[str | None] = []
        self.client_disconnected = asyncio.Event()

    async def models(self, request: Request) -> Response:
        self.auth_headers.append(request.headers.get("authorization"))
        if self.mode == "unauthorized":
            return JSONResponse({"error": {"message": "nope"}}, status_code=401)
        name = "another-model" if self.mode == "wrong-model" else MODEL
        return JSONResponse(
            {"object": "list", "data": [{"id": name, "object": "model", "created": 0, "owned_by": "x"}]}
        )

    async def chat(self, request: Request) -> Response:
        self.auth_headers.append(request.headers.get("authorization"))
        body = await request.json()
        self.requests.append(body)
        statuses = {"unauthorized": 401, "bad-request": 400, "rate-limit": 429, "oom": 500}
        statuses |= {"no-credit": 402, "forbidden": 403, "no-model": 404, "loading": 503}
        if self.mode in statuses:
            return JSONResponse(
                {"error": {"message": f"simulated {self.mode}"}}, status_code=statuses[self.mode]
            )
        if self.mode == "slow":
            await asyncio.sleep(1)
        if self.mode == "trickle":
            return StreamingResponse(self._trickle(), media_type="application/json")
        if body.get("stream"):
            return StreamingResponse(self._events(), media_type="text/event-stream")
        return JSONResponse(
            {
                "id": "req-1",
                "object": "chat.completion",
                "created": 0,
                "model": MODEL,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": self.answer},
                    }
                ],
                "usage": {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13},
            }
        )

    async def _trickle(self) -> AsyncGenerator[str, None]:
        for _ in range(50):
            yield " "
            await asyncio.sleep(0.05)

    async def _events(self) -> AsyncGenerator[str, None]:
        def event(delta: dict, finish_reason: str | None = None, **extra: object) -> str:
            choices = [{"index": 0, "delta": delta, "finish_reason": finish_reason}]
            payload = {
                "id": "req-1",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": MODEL,
                "choices": choices,
            } | extra
            return f"data: {json.dumps(payload)}\n\n"

        try:
            yield event({"role": "assistant", "content": ""})
            if self.mode == "empty":
                yield event({}, "length")
                yield "data: [DONE]\n\n"
                return
            for index, word in enumerate(WORDS):
                if index == 2:
                    if self.mode == "error-mid-stream":
                        yield 'data: {"error": {"message": "engine died", "code": 500}}\n\n'
                        return
                    if self.mode == "malformed":
                        yield "data: {not json\n\n"
                        return
                    if self.mode == "truncated":
                        return
                yield event({"content": word})
                await asyncio.sleep(0.03)
            while self.mode == "endless":
                yield event({"content": "more "})
                await asyncio.sleep(0.03)
            yield event({}, "stop")
            yield event(
                {},
                choices=[],
                usage={"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13},
            )
            yield "data: [DONE]\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            self.client_disconnected.set()
            raise


@pytest.fixture(scope="module")
async def stub_server() -> AsyncGenerator[StubServer, None]:
    stub_server = StubServer()
    server = uvicorn.Server(
        uvicorn.Config(stub_server.app, host="127.0.0.1", port=0, log_level="critical", lifespan="off")
    )
    task = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    stub_server.base_url = f"http://127.0.0.1:{port}"
    yield stub_server
    server.should_exit = True
    server.force_exit = True
    await task


@pytest.fixture
def stub(stub_server: StubServer) -> StubServer:
    stub_server.reset()
    return stub_server


def _vllm(stub: StubServer, **kwargs) -> VLLMModelClient:
    return VLLMModelClient(
        base_url=stub.base_url,
        served_model_name=MODEL,
        modal_key="wk-test",
        modal_secret="ws-test",
        **kwargs,
    )


def _nvidia(stub: StubServer, **kwargs) -> NvidiaModelClient:
    return NvidiaModelClient(
        api_key="nvapi-test", model_name=MODEL, base_url=f"{stub.base_url}/v1", **kwargs
    )


@pytest.fixture(params=[_vllm, _nvidia], ids=["vllm", "nvidia"])
def client(request, stub: StubServer) -> ModelClient:
    return request.param(stub, default_timeout_seconds=5)


REQUEST = ModelRequest(system_prompt="You are a judge.", user_prompt="Evaluate.", max_tokens=50)


async def _collect(client: ModelClient, request: ModelRequest = REQUEST) -> list[ModelStreamChunk]:
    return [chunk async for chunk in client.stream(request)]


# --- Both providers behave identically behind ModelClient -------------------


async def test_generate(client, stub) -> None:
    response = await client.generate(REQUEST)
    assert response.content == "".join(WORDS)
    assert response.provider == client.provider_name
    assert response.usage.output_tokens == 4


async def test_stream_arrives_progressively_and_ends_with_totals(client, stub) -> None:
    arrivals: list[float] = []
    chunks: list[ModelStreamChunk] = []
    async for chunk in client.stream(REQUEST):
        arrivals.append(time.perf_counter())
        chunks.append(chunk)

    *deltas, final = chunks
    assert [chunk.content_delta for chunk in deltas] == WORDS
    assert not any(chunk.is_final for chunk in deltas)
    # The server spaces four words 30 ms apart; a buffered response would
    # deliver them all at once.
    assert arrivals[3] - arrivals[0] > 0.05

    assert final.is_final
    assert final.finish_reason == "stop"
    assert final.request_id == "req-1"
    assert (final.usage.input_tokens, final.usage.output_tokens) == (9, 4)
    assert 0 < final.ttft_ms < final.latency_ms


async def test_stream_request_serialization(client, stub) -> None:
    await _collect(
        client,
        ModelRequest(
            system_prompt="S",
            user_prompt="U",
            temperature=0.2,
            max_tokens=10,
            response_format=ModelResponseFormat.JSON,
        ),
    )
    assert stub.requests == [
        {
            "model": MODEL,
            "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}],
            "temperature": 0.2,
            "max_tokens": 10,
            "response_format": {"type": "json_object"},
            "stream": True,
            "stream_options": {"include_usage": True},
            "chat_template_kwargs": {"enable_thinking": False},
        }
    ]


@pytest.mark.parametrize("streaming", [False, True], ids=["generate", "stream"])
@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("unauthorized", ModelConfigurationError),
        ("bad-request", ModelRequestError),
        ("rate-limit", ModelRateLimitedError),
        ("oom", ModelUnavailableError),
        ("no-credit", ModelConfigurationError),
        ("forbidden", ModelConfigurationError),
        ("no-model", ModelConfigurationError),
    ],
)
async def test_http_errors_are_translated_without_retrying(
    client, stub, mode, expected, streaming
) -> None:
    stub.mode = mode
    with pytest.raises(expected):
        await (_collect(client) if streaming else client.generate(REQUEST))
    assert len(stub.requests) == 1


@pytest.mark.parametrize("streaming", [False, True], ids=["generate", "stream"])
async def test_timeout_is_enforced_once(client, stub, streaming) -> None:
    stub.mode = "slow"
    request = REQUEST.model_copy(update={"timeout_seconds": 0.2})
    start = time.perf_counter()
    with pytest.raises(ModelTimeoutError):
        await (_collect(client, request) if streaming else client.generate(request))
    assert time.perf_counter() - start < 0.9
    assert len(stub.requests) == 1


async def test_timeout_covers_a_body_that_trickles_in(client, stub) -> None:
    """Every byte restarts the HTTP library's own timeout."""
    stub.mode = "trickle"
    start = time.perf_counter()
    with pytest.raises(ModelTimeoutError):
        await client.generate(REQUEST.model_copy(update={"timeout_seconds": 0.3}))
    assert time.perf_counter() - start < 0.9


def test_the_blank_line_stop_never_cuts_valid_json() -> None:
    """Line breaks inside JSON text are escaped, so only layout can match."""
    answer = {"feedback": "one\n\ntwo\n  \nthree", "dimensions": {"a": {"evidence": ["x\n\ny"]}}}
    for indent in (None, 1, 2, 4):
        text = json.dumps(answer, indent=indent)
        assert not any(blank in text for blank in BLANK_LINES)


async def test_stream_timeout_covers_the_whole_stream(client, stub) -> None:
    """Tokens keep arriving, so only a total deadline can stop this."""
    stub.mode = "endless"
    with pytest.raises(ModelTimeoutError):
        await _collect(client, REQUEST.model_copy(update={"timeout_seconds": 0.4}))


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("error-mid-stream", ModelUnavailableError),
        ("malformed", ModelResponseError),
        ("truncated", ModelResponseError),
    ],
)
async def test_broken_stream_raises_after_partial_output(client, stub, mode, expected) -> None:
    stub.mode = mode
    received: list[ModelStreamChunk] = []
    with pytest.raises(expected):
        async for chunk in client.stream(REQUEST):
            received.append(chunk)
    assert [chunk.content_delta for chunk in received] == WORDS[:2]


async def test_empty_stream_raises(client, stub) -> None:
    stub.mode = "empty"
    with pytest.raises(ModelResponseError, match="length"):
        await _collect(client)


async def test_closing_the_stream_early_disconnects_from_the_server(client, stub) -> None:
    stub.mode = "endless"
    async with aclosing(client.stream(REQUEST)) as stream:
        async for _ in stream:
            break
    async with asyncio.timeout(3):
        await stub.client_disconnected.wait()


# --- Health -----------------------------------------------------------------


async def test_health_ok(client, stub) -> None:
    health = await client.check_health()
    assert health.healthy
    assert health.detail is None


@pytest.mark.parametrize(
    ("mode", "detail"), [("wrong-model", "does not list"), ("unauthorized", "401")]
)
async def test_unhealthy_is_reported_not_raised(client, stub, mode, detail) -> None:
    stub.mode = mode
    health = await client.check_health()
    assert not health.healthy
    assert detail in health.detail


async def test_unreachable_endpoint() -> None:
    client = NvidiaModelClient(api_key="k", model_name=MODEL, base_url="http://127.0.0.1:9/v1")
    health, stream_error = await asyncio.gather(
        client.check_health(), _collect(client), return_exceptions=True
    )
    assert not health.healthy
    assert isinstance(stream_error, ModelUnavailableError)


# --- What differs between the providers -------------------------------------


async def test_each_provider_sends_its_own_credentials(stub) -> None:
    await _vllm(stub).check_health()
    await _nvidia(stub).check_health()
    assert stub.auth_headers == ["Bearer wk-test.ws-test", "Bearer nvapi-test"]


@pytest.mark.parametrize("missing", ["api_key", "model_name", "base_url"])
def test_nvidia_client_requires_its_configuration(missing) -> None:
    kwargs = {"api_key": "k", "model_name": MODEL, "base_url": "http://x/v1"} | {missing: ""}
    with pytest.raises(ModelConfigurationError):
        NvidiaModelClient(**kwargs)


# --- Clients without native streaming ---------------------------------------


async def test_default_stream_falls_back_to_generate() -> None:
    delta, final = await _collect(FakeModelClient(response_content="hello"))
    assert delta.content_delta == "hello"
    assert final.is_final and final.finish_reason == "stop"


# --- Provider selection by configuration ------------------------------------


@pytest.fixture
def configure(monkeypatch):
    def _configure(alias: str, *, vllm: bool = True, nvidia: bool = True):
        values = {
            "MODEL_DEFAULT_ALIAS": alias,
            "MODEL_NEMOTRON_BASE_URL": "http://vllm.test" if vllm else None,
            "MODAL_KEY": "wk" if vllm else None,
            "MODAL_SECRET": "ws" if vllm else None,
            "NVIDIA_API_KEY": "nv" if nvidia else None,
        }
        for name, value in values.items():
            monkeypatch.setattr(deps.settings, name, value)
        monkeypatch.setattr(deps, "_model_router", None)
        return deps.get_model_router()

    return _configure


@pytest.mark.parametrize(
    ("alias", "expected"),
    [("fake", FakeModelClient), ("nemotron", VLLMModelClient), ("nvidia", NvidiaModelClient)],
)
def test_configured_alias_selects_the_provider(configure, alias, expected) -> None:
    assert isinstance(configure(alias).get_client(), expected)


def test_providers_without_credentials_are_not_registered(configure) -> None:
    router = configure("nvidia", vllm=False, nvidia=False)
    assert router.registered_aliases == {"fake"}
    with pytest.raises(ModelConfigurationError):
        router.get_client()


# --- The orchestrator on the real clients -----------------------------------


@pytest.mark.parametrize(
    ("make_client", "expected"), [(_vllm, ModelStartingError), (_nvidia, ModelUnavailableError)]
)
async def test_only_the_model_that_sleeps_is_starting(stub, make_client, expected) -> None:
    stub.mode = "loading"
    with pytest.raises(ModelUnavailableError) as error:
        await make_client(stub).generate(REQUEST)
    assert type(error.value) is expected
    assert len(stub.requests) == 1


async def _ask_followup(client: ModelClient):
    router = ModelRouter(default_alias="provider")
    router.register("provider", client)
    return await AIOrchestrator(router).generate_battle_followup(
        BattleFollowupRequest(
            judge_config_version="skeptical_vc-v1",
            difficulty=Difficulty.JUDGE,
            pitch_snapshot={"startup_name": "Acme"},
            current_phase="PITCH_BATTLE",
            active_attack_tag="Moat",
            prior_answer="We have 112 of 300 users left.",
        )
    )


async def test_orchestrator_works_through_each_provider(client, stub) -> None:
    stub.answer = '{"question": "Why you?", "attack_tag": "moat", "is_follow_up": false}'
    result = await _ask_followup(client)
    assert (result.question, result.attack_tag, result.is_follow_up) == ("Why you?", "Moat", True)

    (sent,) = stub.requests
    assert [message["role"] for message in sent["messages"]] == ["system", "user"]
    assert "112 of 300" in sent["messages"][1]["content"]
    assert "112 of 300" not in sent["messages"][0]["content"]
    assert sent["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize(
    ("mode", "error"),
    [
        ("ok", AIOutputParseError),  # the stub's default answer is prose
        ("slow", ModelTimeoutError),
        ("bad-request", ModelRequestError),
        ("oom", ModelUnavailableError),
    ],
)
@pytest.mark.parametrize("make_client", [_vllm, _nvidia])
async def test_orchestrator_reports_each_providers_failures(stub, make_client, mode, error) -> None:
    stub.mode = mode
    with pytest.raises(error):
        await _ask_followup(make_client(stub, default_timeout_seconds=0.4))
    assert len(stub.requests) == 1  # never retried


@pytest.mark.parametrize(
    ("options", "sent_type"),
    [({}, "json_schema"), ({"use_json_schema": False}, "json_object")],
)
async def test_nvidia_sends_a_schema_unless_switched_off(stub, options, sent_type) -> None:
    stub.answer = "{}"
    client = NvidiaModelClient(
        api_key="k", model_name=MODEL, base_url=f"{stub.base_url}/v1", **options
    )
    await client.generate(
        ModelRequest(
            system_prompt="S",
            user_prompt="U",
            response_format=ModelResponseFormat.JSON,
            json_schema={"type": "object"},
        )
    )
    sent = stub.requests[0]
    assert sent["response_format"]["type"] == sent_type
    # Live check: with a schema, a stuck model writes blank lines to the limit.
    assert ("\n   \n" in sent.get("stop", [])) == (sent_type == "json_schema")
