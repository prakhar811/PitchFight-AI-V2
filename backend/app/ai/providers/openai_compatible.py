"""Shared adapter for providers that speak the OpenAI chat-completions API.

vLLM and NVIDIA's hosted API use the same wire format, so request mapping,
response and stream parsing, error translation and health checks live here
once. A subclass supplies only what differs: how the SDK client is
authenticated, and the names used in results and messages.
"""

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from typing import Any, ClassVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    OpenAIError,
    RateLimitError,
)

from app.ai.model_client import ModelClient
from app.ai.model_errors import (
    ModelConfigurationError,
    ModelEmptyResponseError,
    ModelError,
    ModelRateLimitedError,
    ModelRequestError,
    ModelResponseError,
    ModelStartingError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from app.ai.schemas import (
    ModelHealth,
    ModelRequest,
    ModelResponse,
    ModelResponseFormat,
    ModelStreamChunk,
    TokenUsage,
)

DEFAULT_TIMEOUT_SECONDS = 30.0

# The OpenAI SDK retries twice by default, which would let one call run for
# three times its timeout. No retry happens in the model layer (see
# docs/architecture/PHASE_16_RELIABILITY.md): the caller decides.
MAX_RETRIES = 0

# Nemotron 3.5 and Qwen have "thinking" enabled by default, which can
# consume an entire small max_tokens budget before any final content is
# produced — discovered during Phase 12A standalone validation (responses
# came back with finish_reason="length" and empty content). Every normal
# PitchFight interactive call disables it through the chat template. This
# never leaks above the provider adapters.
DISABLE_THINKING_EXTRA_BODY = {"chat_template_kwargs": {"enable_thinking": False}}

# With a schema, Nemotron sometimes loses its place in the JSON and writes blank
# lines up to the token limit. Normal answers have none, so stop there: the
# caller sees broken JSON within seconds and can ask again. Four is the API's
# limit, and these cover the indents seen.
BLANK_LINES = ["\n\n", "\n  \n", "\n   \n", "\n    \n"]


class OpenAICompatibleModelClient(ModelClient):
    """One model behind one OpenAI-compatible endpoint."""

    provider_name: ClassVar[str]
    # Used in error messages, which can reach API responses.
    endpoint_label: ClassVar[str]
    credentials_label: ClassVar[str]
    # Whether the endpoint can be asleep: it then answers 503 until it has loaded.
    starts_on_demand: ClassVar[bool] = False

    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        model_name: str,
        default_timeout_seconds: float,
        use_json_schema: bool,
    ) -> None:
        self._client = client
        self._model_name = model_name
        self._default_timeout_seconds = default_timeout_seconds
        # Whether the endpoint accepts response_format "json_schema".
        self._use_json_schema = use_json_schema

    async def generate(self, request: ModelRequest) -> ModelResponse:
        start = time.perf_counter()
        try:
            # The SDK's own timeout restarts with every chunk of bytes received,
            # so a slow trickle could outlast it. This one covers the whole call.
            kwargs = self._build_kwargs(request)
            async with asyncio.timeout(kwargs["timeout"]):
                response = await self._client.chat.completions.create(**kwargs)
        except TimeoutError as exc:
            raise self._timeout_error() from exc
        except OpenAIError as exc:
            raise self._translate_error(exc) from exc
        latency_ms = (time.perf_counter() - start) * 1000

        if not response.choices:
            raise ModelResponseError(f"{self.endpoint_label} response contained no choices")

        choice = response.choices[0]
        content = choice.message.content if choice.message else None
        if not content or not content.strip():
            raise self._empty_content_error(choice.finish_reason)

        return ModelResponse(
            content=content,
            provider=self.provider_name,
            model=response.model or self._model_name,
            finish_reason=choice.finish_reason,
            usage=_map_usage(response.usage),
            latency_ms=latency_ms,
            request_id=response.id,
            raw_metadata={},
        )

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelStreamChunk, None]:
        """Stream over Server-Sent Events.

        The request timeout covers the whole stream, not just the gap between
        two tokens, so a slow trickle cannot run forever.
        """
        kwargs = self._build_kwargs(request)
        kwargs["stream"] = True
        kwargs["stream_options"] = {"include_usage": True}

        start = time.perf_counter()
        deadline = asyncio.get_running_loop().time() + kwargs["timeout"]
        ttft_ms: float | None = None
        finish_reason: str | None = None
        usage: TokenUsage | None = None
        request_id: str | None = None
        model = self._model_name
        has_text = False

        try:
            async with asyncio.timeout_at(deadline):
                sse_stream = await self._client.chat.completions.create(**kwargs)

            # Releases the connection when the consumer stops early.
            async with sse_stream:
                events = aiter(sse_stream)
                while True:
                    try:
                        # The deadline wraps only the read: time the consumer
                        # spends between chunks must not be cancelled.
                        async with asyncio.timeout_at(deadline):
                            event = await anext(events)
                    except StopAsyncIteration:
                        break

                    request_id = event.id or request_id
                    model = event.model or model
                    if event.usage:
                        usage = _map_usage(event.usage)
                    if not event.choices:
                        continue  # the trailing usage-only event

                    choice = event.choices[0]
                    finish_reason = choice.finish_reason or finish_reason
                    delta = choice.delta.content if choice.delta else None
                    if delta:
                        if ttft_ms is None:
                            ttft_ms = (time.perf_counter() - start) * 1000
                        has_text = has_text or bool(delta.strip())
                        yield ModelStreamChunk(
                            content_delta=delta, provider=self.provider_name, model=model
                        )
        except TimeoutError as exc:
            raise self._timeout_error() from exc
        except json.JSONDecodeError as exc:
            raise ModelResponseError(f"{self.endpoint_label} sent a malformed stream event") from exc
        except OpenAIError as exc:
            raise self._translate_error(exc) from exc

        if finish_reason is None:
            raise ModelResponseError(f"{self.endpoint_label} stream ended before it was complete")
        if not has_text:
            raise self._empty_content_error(finish_reason)

        yield ModelStreamChunk(
            is_final=True,
            provider=self.provider_name,
            model=model,
            finish_reason=finish_reason,
            usage=usage or TokenUsage(),
            ttft_ms=ttft_ms,
            latency_ms=(time.perf_counter() - start) * 1000,
            request_id=request_id,
        )

    async def check_health(self, *, timeout_seconds: float | None = None) -> ModelHealth:
        """Check that the endpoint answers and lists the configured model.

        Never raises for a provider failure. Calling this on a scale-to-zero
        deployment STARTS ITS GPU, so it must not back a polled health route.
        """
        start = time.perf_counter()
        detail: str | None = None
        try:
            page = await self._client.models.list(
                timeout=timeout_seconds or self._default_timeout_seconds
            )
            if self._model_name not in {model.id for model in page.data}:
                detail = f"{self.endpoint_label} does not list model {self._model_name!r}"
        except OpenAIError as exc:
            detail = str(self._translate_error(exc))
        return ModelHealth(
            healthy=detail is None,
            provider=self.provider_name,
            model=self._model_name,
            latency_ms=(time.perf_counter() - start) * 1000,
            detail=detail,
        )

    def _build_kwargs(self, request: ModelRequest) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "extra_body": DISABLE_THINKING_EXTRA_BODY,
            "timeout": request.timeout_seconds or self._default_timeout_seconds,
        }
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.max_tokens is not None:
            kwargs["max_tokens"] = request.max_tokens
        if request.top_p is not None:
            kwargs["top_p"] = request.top_p
        if request.response_format == ModelResponseFormat.JSON:
            kwargs["response_format"] = {"type": "json_object"}
            if request.json_schema and self._use_json_schema:
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "answer", "schema": request.json_schema, "strict": True},
                }
                kwargs["stop"] = BLANK_LINES
        return kwargs

    def _timeout_error(self) -> ModelTimeoutError:
        return ModelTimeoutError(f"{self.endpoint_label} request timed out")

    def _empty_content_error(self, finish_reason: str | None) -> ModelResponseError:
        return ModelEmptyResponseError(
            f"{self.endpoint_label} returned empty content (finish_reason={finish_reason!r}); "
            "this usually means enable_thinking wasn't honored or max_tokens was too small"
        )

    def _translate_error(self, exc: OpenAIError) -> ModelError:
        """Map an SDK error to the model layer's own types. Order matters:
        the SDK's timeout is a connection error, and its 4xx are status errors."""
        label = self.endpoint_label
        if isinstance(exc, APITimeoutError):
            return self._timeout_error()
        if isinstance(exc, AuthenticationError):
            return ModelConfigurationError(
                f"{label} endpoint rejected the {self.credentials_label} (401)"
            )
        if isinstance(exc, RateLimitError):
            return ModelRateLimitedError(f"{label} endpoint is rate-limiting requests")
        if isinstance(exc, BadRequestError):
            # The provider's message may quote the prompt; it stays in __cause__.
            return ModelRequestError(f"{label} endpoint rejected the request")
        if isinstance(exc, APIStatusError):
            if exc.status_code in (402, 403, 404):
                # No credit, no permission, no such model: waiting doesn't help.
                return ModelConfigurationError(
                    f"{label} endpoint refused the configured account or model "
                    f"({exc.status_code})"
                )
            if exc.status_code == 503 and self.starts_on_demand:
                return ModelStartingError(f"The {label} endpoint is starting. Try again shortly")
            return ModelUnavailableError(
                f"{label} endpoint returned an error status ({exc.status_code})"
            )
        if isinstance(exc, APIConnectionError):
            return ModelUnavailableError(f"Could not reach the {label} endpoint")
        return ModelUnavailableError(f"Unexpected error calling {label}")


def _map_usage(usage: Any) -> TokenUsage:
    return TokenUsage(
        input_tokens=usage.prompt_tokens if usage else None,
        output_tokens=usage.completion_tokens if usage else None,
        total_tokens=usage.total_tokens if usage else None,
    )
