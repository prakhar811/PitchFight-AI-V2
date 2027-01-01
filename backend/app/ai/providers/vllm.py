"""VLLMModelClient — provider adapter for the self-hosted model on Modal + vLLM.

    ModelRequest
        v
    VLLMModelClient.generate() / .stream()
        v
    AsyncOpenAI  ->  Modal proxy auth  ->  vLLM  ->  served model
        v
    ModelResponse / ModelStreamChunk

Higher layers (ModelRouter, PromptBuilder, SimulationService, ...) never
see Modal's proxy-auth scheme — that stays inside this adapter. Request and
response handling is shared with the other OpenAI-compatible providers; see
openai_compatible.py.
"""

from openai import AsyncOpenAI

from app.ai.model_errors import ModelConfigurationError
from app.ai.providers.openai_compatible import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RETRIES,
    OpenAICompatibleModelClient,
)


class VLLMModelClient(OpenAICompatibleModelClient):
    """Talks to one Modal-hosted, OpenAI-compatible vLLM server."""

    provider_name = "vllm"
    endpoint_label = "vLLM"
    credentials_label = "Modal proxy credentials"
    starts_on_demand = True  # scales to zero; a cold start took 4 min 51 s

    def __init__(
        self,
        *,
        base_url: str,
        served_model_name: str,
        modal_key: str,
        modal_secret: str,
        default_timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not base_url:
            raise ModelConfigurationError("VLLMModelClient requires a base_url")
        if not served_model_name:
            raise ModelConfigurationError("VLLMModelClient requires a served_model_name")
        if not modal_key or not modal_secret:
            raise ModelConfigurationError(
                "VLLMModelClient requires both a Modal proxy key and secret"
            )

        # Modal proxy auth: the endpoint expects
        # `Authorization: Bearer <key>.<secret>`. Passing this combined
        # value as the OpenAI client's api_key makes it send exactly that
        # header. Never logged, never included in any exception message.
        client = AsyncOpenAI(
            base_url=f"{base_url.rstrip('/')}/v1",
            api_key=f"{modal_key}.{modal_secret}",
            max_retries=MAX_RETRIES,
        )
        super().__init__(
            client=client,
            model_name=served_model_name,
            default_timeout_seconds=default_timeout_seconds,
            use_json_schema=True,
        )
