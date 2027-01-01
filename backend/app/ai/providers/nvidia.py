"""NvidiaModelClient — provider adapter for NVIDIA's hosted API.

NVIDIA hosts the same Nemotron 3.5 Lightning model PitchFight serves itself,
so this is the no-GPU alternative to VLLMModelClient. legacy/ has its own V1
client for this API; V2 must not import from legacy/.
"""

from openai import AsyncOpenAI

from app.ai.model_errors import ModelConfigurationError
from app.ai.providers.openai_compatible import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_RETRIES,
    OpenAICompatibleModelClient,
)


class NvidiaModelClient(OpenAICompatibleModelClient):
    """Talks to one model on NVIDIA's OpenAI-compatible hosted API."""

    provider_name = "nvidia"
    endpoint_label = "NVIDIA"
    credentials_label = "API key"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        base_url: str,
        default_timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        # Nemotron accepted schemas here in the Phase 14 live check. Turn this
        # off for a hosted model that rejects them.
        use_json_schema: bool = True,
    ) -> None:
        if not api_key:
            raise ModelConfigurationError("NvidiaModelClient requires an api_key")
        if not model_name:
            raise ModelConfigurationError("NvidiaModelClient requires a model_name")
        if not base_url:
            raise ModelConfigurationError("NvidiaModelClient requires a base_url")

        # Unlike vllm.py's, this base URL already ends in /v1.
        client = AsyncOpenAI(
            base_url=base_url.rstrip("/"), api_key=api_key, max_retries=MAX_RETRIES
        )
        super().__init__(
            client=client,
            model_name=model_name,
            default_timeout_seconds=default_timeout_seconds,
            use_json_schema=use_json_schema,
        )
