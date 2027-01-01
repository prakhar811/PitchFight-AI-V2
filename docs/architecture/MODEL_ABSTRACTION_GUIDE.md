# PitchFight AI V2 — Model Abstraction

## Big Idea

```
PromptBuilder
    ↓
BuiltPrompt
    ↓
ModelRouter
    ↓
ModelClient
    ↓
Provider
```

Application code never writes `if provider == "nvidia": ... elif provider == "openai": ...`. It asks `ModelRouter` for a client by logical alias (e.g. `"fake"`), then calls `client.generate(request)`. Which real provider sits behind that alias is a configuration detail, not a code branch.

Three aliases exist, registered in `get_model_router()` (`backend/app/api/deps.py`). `MODEL_DEFAULT_ALIAS` picks the one in use:

| Alias | Client | Model runs on | Registered when |
|---|---|---|---|
| `fake` | `FakeModelClient` | nowhere: canned answers | always |
| `nemotron` | `VLLMModelClient` | our Modal GPU, through vLLM | `MODEL_NEMOTRON_BASE_URL`, `MODAL_KEY` and `MODAL_SECRET` are set |
| `nvidia` | `NvidiaModelClient` | NVIDIA's hosted API | `NVIDIA_API_KEY` is set |

vLLM and NVIDIA use the same OpenAI-compatible format, so both clients share `providers/openai_compatible.py`. Each adds only its own authentication and names. Nothing above this layer (`PromptBuilder`, `SimulationService`, scoring) knows which one is active.

## ModelClient

**"How we talk to any model."**

```python
class ModelClient(ABC):
    async def generate(self, request: ModelRequest) -> ModelResponse: ...
    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelStreamChunk, None]: ...
```

One `ModelClient` instance = one already-configured provider + model. It doesn't choose between providers (that's `ModelRouter`'s job) and it doesn't know anything about pitches, judges, difficulty, rounds, deals, or scoring — only prompts in, a response out. Always async, since real inference is network-bound.

### Streaming

```python
async with aclosing(client.stream(request)) as chunks:   # contextlib.aclosing
    async for chunk in chunks:
        if chunk.is_final:
            log(chunk.usage, chunk.ttft_ms, chunk.finish_reason)
        else:
            send(chunk.content_delta)
```

- The last chunk has `is_final=True` and carries the totals. Without it, the answer is incomplete.
- A stream that breaks, times out or produces no text raises the same `ModelError` types as `generate()`, possibly after some text has already arrived.
- The timeout covers the whole stream.
- `aclosing` closes the connection if you stop early, so the GPU stops generating.
- Each streamed request opens a new connection (the OpenAI library closes it after the last event). Far from the server this adds noticeable delay: 0.75 s in our [measurements](../MODEL_BENCHMARKS.md).
- A client without its own `stream()` falls back to `generate()` and returns the answer in one piece.

No API route streams yet. Every current task returns JSON that has to be complete before it can be validated.

### Health check

`check_health()` on the vLLM and NVIDIA clients reports whether the endpoint answers and lists the configured model. It is not exposed as an API route on purpose: on the self-hosted server, each call starts the paid GPU. Use `python -m scripts.test_real_model` instead.

## ModelRouter

**"Which registered model client should handle this request."**

```python
router = ModelRouter(default_alias="fake")
router.register("fake", FakeModelClient())

client = router.get_client()        # uses default_alias
client = router.get_client("fake")  # explicit alias
```

Registration is explicit — no scanning `app/ai/providers/` for classes. An unknown alias raises `ModelConfigurationError`. Registering the same alias twice raises unless you pass `replace=True` — that's a deliberate act, not an accident. The router only resolves aliases to clients; it doesn't build prompts, touch Mongo/Redis, retry failed calls, or fall back to another provider on failure. Nothing retries a provider error or falls back today; see [PHASE_16_RELIABILITY.md](./PHASE_16_RELIABILITY.md).

### A different model per task

`MODEL_TASK_ALIASES` sends single tasks to another alias, for example `{"PITCH_CHECKLIST": "evaluator"}`. `evaluator` is a second model on NVIDIA's API, named in `MODEL_EVALUATOR_NAME`. Without it, every task uses `MODEL_DEFAULT_ALIAS`. Services don't know which model answers.

## ModelRequest

Provider-neutral — no OpenAI message IDs, no Anthropic blocks, no Nemotron chat-template tokens.

| Field | Meaning |
|---|---|
| `system_prompt`, `user_prompt` | From `BuiltPrompt` |
| `temperature`, `max_tokens`, `top_p` | Generation options (all optional; validated — e.g. `max_tokens` must be `> 0`, `top_p` in `[0, 1]`) |
| `timeout_seconds` | Overrides `MODEL_REQUEST_TIMEOUT` for this request. Requests are never retried automatically |
| `response_format` | `TEXT` or `JSON` — "return structured JSON" is a request, not JSON-schema enforcement. The provider decides how best to satisfy it |
| `json_schema` | The exact shape, for endpoints that can enforce one. Both clients send it. Tested on the hosted NVIDIA API, not on our own vLLM server. Answers are validated either way |
| `metadata` | Passthrough (e.g. `judge_config_version`, `difficulty`, `task` from `BuiltPrompt.metadata`) |

`build_model_request(built_prompt, **overrides)` (in `app/ai/model_client.py`) converts a Phase 10 `BuiltPrompt` into a `ModelRequest`. It lives outside `prompt_builder.py` on purpose — `PromptBuilder` stays completely unaware that providers or `ModelClient` exist.

## ModelResponse

| Field | Meaning |
|---|---|
| `content` | The model's raw text output |
| `provider`, `model` | e.g. `"fake"` / `"fake-model-v1"`, or `"nvidia"` / `"nvidia/nemotron-3.5-lightning-30b-a3b"` — enables logging, benchmarking, tracing without callers knowing implementation details |
| `usage` | `TokenUsage(input_tokens, output_tokens, total_tokens)` — any field is `None` if a provider doesn't report it. Never fabricated |
| `latency_ms`, `request_id` | Observability hooks |
| `raw_metadata` | Optional diagnostics escape hatch — never the primary way callers read output |

## FakeModelClient

Why: tests and offline development need to exercise the whole prompt → request → response path without a GPU, network access, or provider credentials.

By default it answers each `PromptTask` with fixed JSON that passes that task's output schema, using the attack tag, offers and founder quote in the prompt. That is enough to play a whole simulation locally with `MODEL_DEFAULT_ALIAS=fake`. When you add a task or a required output field, add it to the fake answers too; `test_fake_model_client.py` fails until you do.

Tests can fix the answer instead:

```python
client = FakeModelClient(response_content='{"question": "Why now?"}')
response = await client.generate(request)
```

It records `last_request` and `call_count` for assertions, can simulate latency (`simulated_latency_seconds`), and can simulate a failure by raising any model-layer error you configure (`fail_with=ModelTimeoutError`, `ModelUnavailableError`, etc.) — one parameter, not three separate boolean flags.

## Adding a provider

If it speaks the OpenAI format, subclass `OpenAICompatibleModelClient`, build its `AsyncOpenAI` client, and register an alias in `get_model_router()`. Otherwise implement `ModelClient` directly and translate its errors to the types in `model_errors.py`.
