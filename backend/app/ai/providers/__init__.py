"""Model provider adapters — each wraps one provider behind ModelClient.

fake.py              deterministic in-process client for tests/offline development.
openai_compatible.py shared request/response/stream/error handling (not used directly).
vllm.py              self-hosted model on Modal + vLLM (Phase 12).
nvidia.py            NVIDIA's hosted API (Phase 12).
"""

from app.ai.providers.fake import FakeModelClient
from app.ai.providers.nvidia import NvidiaModelClient
from app.ai.providers.vllm import VLLMModelClient

__all__ = ["FakeModelClient", "NvidiaModelClient", "VLLMModelClient"]
