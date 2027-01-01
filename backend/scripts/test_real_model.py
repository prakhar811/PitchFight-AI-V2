"""Manual, one-off live check of a real model provider through PitchFight's
backend model layer (app config -> ModelRouter -> provider client).

Runs a health check, one normal generation and one streamed generation. This
is separate from inference/smoke_test.py, which tests the Modal endpoint
without the backend.

MANUAL ONLY.
- Never runs during pytest (lives outside backend/tests/).
- `nemotron` makes real calls that START THE PAID GPU if it is scaled to zero.
- Never prints credentials.

Usage (from backend/):
    python -m scripts.test_real_model              # self-hosted vLLM (billed)
    python -m scripts.test_real_model nvidia       # NVIDIA hosted API

Settings are read from .env or exported environment variables; .env.example
lists the ones each provider needs.
"""

import argparse
import asyncio
import sys

from app.ai.model_errors import ModelError, ModelUnavailableError
from app.ai.schemas import ModelRequest, TokenUsage
from app.api.deps import get_model_router

REQUEST = ModelRequest(
    system_prompt="You are a concise startup pitch judge.",
    user_prompt="Ask one sharp question to a founder building an AI study planner.",
    max_tokens=100,
)


def _tokens(usage: TokenUsage | None) -> str:
    return f"{usage.input_tokens} in, {usage.output_tokens} out" if usage else "not reported"


async def main() -> int:
    parser = argparse.ArgumentParser(description="Live provider check")
    parser.add_argument("alias", nargs="?", default="nemotron", choices=("nemotron", "nvidia"))
    alias = parser.parse_args().alias

    try:
        client = get_model_router().get_client(alias)

        health = await client.check_health()
        print(f"health: healthy={health.healthy} model={health.model} ({health.latency_ms:.0f} ms)")
        if not health.healthy:
            raise ModelUnavailableError(health.detail)

        response = await client.generate(REQUEST)
        print(f"\ngenerate: {response.content!r}")
        print(f"  {response.latency_ms:.0f} ms, tokens: {_tokens(response.usage)}")

        print("\nstream: ", end="")
        pieces = 0
        async for chunk in client.stream(REQUEST):
            if chunk.is_final:
                print(
                    f"\n  {pieces} pieces, first after {chunk.ttft_ms:.0f} ms, "
                    f"{chunk.latency_ms:.0f} ms total, tokens: {_tokens(chunk.usage)}"
                )
            else:
                pieces += 1
                print(chunk.content_delta, end="", flush=True)
    except ModelError as exc:
        print(f"\nFAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        if alias == "nemotron":
            print(
                "A 503 usually means the GPU was scaled to zero and is now starting. "
                "Try again in about 5 minutes.",
                file=sys.stderr,
            )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
