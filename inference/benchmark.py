"""Streaming latency benchmark for any OpenAI-compatible endpoint: PitchFight's
own vLLM server or NVIDIA's hosted API.

For each scenario (prompt/output size) and concurrency level it reports, over
the successful requests:

    latency   request sent -> stream complete
    TTFT      request sent -> first content token
    decode    (output tokens - 1) / (last token time - first token time)

Token counts come from the server's usage report, never from text length.
One warmup request runs first and is excluded, so a cold start is not part of
these numbers (its duration is recorded separately as warmup_s).

Usage (credentials come from the environment, see inference/README.md):
    python inference/benchmark.py https://<server-url>
    python inference/benchmark.py --provider nvidia --model nvidia/nemotron-3.5-lightning-30b-a3b

The first form wakes the GPU deployment and is BILLED.
"""

import argparse
import asyncio
import json
import math
import os
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI, OpenAIError

from config import GPU, PROFILE

NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"

WARMUP_POLL_SECONDS = 5

# P95 of a handful of samples is just the maximum under another name.
MIN_SAMPLES_FOR_P95 = 20

SYSTEM_PROMPT = "You are a skeptical venture capitalist judging a startup pitch."
PITCH_FACTS = (
    "The startup predicts restaurant food waste from sales history, weather and local events. "
    "It has 14 paying restaurants at $180 a month and churn of 4% a month. "
    "Founders say kitchens cut waste by a fifth, measured by weekly bin weights. "
    "Competitors are Winnow, spreadsheets and the head chef's own judgement. "
)
# name -> (copies of PITCH_FACTS, max output tokens, task). Sized after real
# PitchFight calls: a judge question, a follow-up with history, a scorecard.
SCENARIOS: dict[str, tuple[int, int, str]] = {
    "short": (1, 100, "Ask one concise, sharp question."),
    "medium": (12, 250, "Ask three sharp questions and say why each one matters."),
    "long": (45, 500, "Write a detailed critique covering market, moat, pricing and risk."),
}

# See backend/app/ai/providers/openai_compatible.py for why thinking is off.
DISABLE_THINKING_EXTRA_BODY = {"chat_template_kwargs": {"enable_thinking": False}}


def build_messages(scenario: str, request_id: str) -> list[dict[str, str]]:
    copies, _, task = SCENARIOS[scenario]
    # A unique first line stops the server's prefix cache from answering
    # repeats of the same prompt faster than a real new request. Deriving it
    # from request_id gives every provider exactly the same prompts.
    session = uuid.uuid5(uuid.NAMESPACE_URL, request_id)
    return [
        {"role": "system", "content": f"Session {session}.\n{SYSTEM_PROMPT}"},
        {"role": "user", "content": f"{PITCH_FACTS * copies}\n\n{task}"},
    ]


def percentile(values: list[float], fraction: float) -> float:
    """Nearest-rank percentile: always a value that was actually measured."""
    return sorted(values)[max(0, math.ceil(fraction * len(values)) - 1)]


def summarize(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "avg": statistics.fmean(values),
        "median": statistics.median(values),
        "p95": percentile(values, 0.95) if len(values) >= MIN_SAMPLES_FOR_P95 else None,
        "min": min(values),
        "max": max(values),
    }


def decode_rate(output_tokens: int | None, first_s: float, last_s: float) -> float | None:
    """Tokens/sec after the first one. None when it cannot be measured."""
    if output_tokens is None or output_tokens < 2 or last_s <= first_s:
        return None
    return (output_tokens - 1) / (last_s - first_s)


async def run_request(
    client: AsyncOpenAI, model: str, scenario: str, request_id: str
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "scenario": scenario,
        "success": False,
    }
    first_s = last_s = None
    usage = finish_reason = None
    start = time.perf_counter()
    try:
        stream = await client.chat.completions.create(
            model=model,
            messages=build_messages(scenario, request_id),
            max_tokens=SCENARIOS[scenario][1],
            temperature=0.2,
            stream=True,
            stream_options={"include_usage": True},
            extra_body=DISABLE_THINKING_EXTRA_BODY,
        )
        async for event in stream:
            usage = event.usage or usage
            for choice in event.choices:
                finish_reason = choice.finish_reason or finish_reason
                if choice.delta.content:
                    last_s = time.perf_counter() - start
                    first_s = last_s if first_s is None else first_s
    except OpenAIError as exc:
        return result | {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}

    result |= {
        "latency_s": time.perf_counter() - start,
        "ttft_s": first_s,
        "input_tokens": usage.prompt_tokens if usage else None,
        "output_tokens": usage.completion_tokens if usage else None,
        "finish_reason": finish_reason,
    }
    if first_s is None or finish_reason is None:
        return result | {"error": "stream ended without content or without a finish reason"}
    decode = decode_rate(result["output_tokens"], first_s, last_s)
    return result | {"success": True, "decode_tokens_per_s": decode}


async def run_batch(
    client: AsyncOpenAI, model: str, scenario: str, concurrency: int, requests: int, seed: str
) -> dict[str, Any]:
    """Keep `concurrency` requests in flight until `requests` have finished."""
    remaining = iter(range(requests))
    results: list[dict[str, Any]] = []

    async def worker() -> None:
        for index in remaining:
            request_id = f"{seed}/{scenario}/{concurrency}/{index}"
            results.append(await run_request(client, model, scenario, request_id))

    start = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(concurrency)))
    wall_s = time.perf_counter() - start

    ok = [r for r in results if r["success"]]

    def values(key: str) -> list[float]:
        return [r[key] for r in ok if r[key] is not None]

    return {
        "scenario": scenario,
        "concurrency": concurrency,
        "succeeded": len(ok),
        "failed": len(results) - len(ok),
        "latency_s": summarize(values("latency_s")),
        "ttft_s": summarize(values("ttft_s")),
        "decode_tokens_per_s": summarize(values("decode_tokens_per_s")),
        "input_tokens": summarize(values("input_tokens")),
        "output_tokens": summarize(values("output_tokens")),
        # Tokens from all requests together over wall-clock time.
        "aggregate_output_tokens_per_s": sum(values("output_tokens")) / wall_s,
        "requests": results,
    }


def _format(stats: dict[str, Any], digits: int = 2) -> str:
    def cell(key: str) -> str:
        value = stats.get(key)
        return "-" if value is None else f"{value:.{digits}f}"

    return " / ".join(cell(key) for key in ("avg", "median", "p95", "min", "max"))


def to_markdown(batches: list[dict[str, Any]]) -> str:
    lines = [
        "Each cell: avg / median / P95 / min / max. '-' = too few samples.",
        "",
        "| Scenario | In flight | OK | In/out tokens (avg) | Latency s | TTFT s | Decode tok/s | Aggregate tok/s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for b in batches:
        tokens = "/".join(f"{b[k].get('avg', 0):.0f}" for k in ("input_tokens", "output_tokens"))
        lines.append(
            f"| {b['scenario']} | {b['concurrency']} | {b['succeeded']}/{b['succeeded'] + b['failed']} "
            f"| {tokens} | {_format(b['latency_s'])} | {_format(b['ttft_s'])} "
            f"| {_format(b['decode_tokens_per_s'], 0)} | {b['aggregate_output_tokens_per_s']:.0f} |"
        )
    return "\n".join(lines)


def build_client(args: argparse.Namespace) -> AsyncOpenAI:
    if args.provider == "nvidia":
        names, base_url = ("NVIDIA_API_KEY",), args.base_url or NVIDIA_BASE_URL
    else:
        if not args.base_url:
            raise SystemExit("base_url is required for --provider vllm")
        names, base_url = ("MODAL_KEY", "MODAL_SECRET"), f"{args.base_url.rstrip('/')}/v1"
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise SystemExit(f"Set {' and '.join(missing)} in the environment first.")
    api_key = ".".join(os.environ[name] for name in names)
    return AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=args.timeout, max_retries=0)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Streaming latency benchmark")
    parser.add_argument("base_url", nargs="?", help="server URL (without /v1 for vllm)")
    parser.add_argument("requests", nargs="?", type=int, default=20, help="per scenario and concurrency")
    parser.add_argument("--provider", choices=("vllm", "nvidia"), default="vllm")
    parser.add_argument("--model", default=PROFILE.served_name)
    parser.add_argument("--scenarios", default=",".join(SCENARIOS))
    parser.add_argument("--concurrency", default="1,4")
    parser.add_argument("--timeout", type=float, default=60, help="seconds per request")
    parser.add_argument(
        "--warmup-timeout", type=float, default=900, help="seconds to wait for a cold start"
    )
    parser.add_argument(
        "--seed",
        default="1",
        help="same seed = same prompts; change it to rerun against a server that has seen them",
    )
    parser.add_argument("--output", type=Path, help="write all measurements to this JSON file")
    args = parser.parse_args()
    unknown = set(args.scenarios.split(",")) - set(SCENARIOS)
    if unknown:
        parser.error(f"unknown scenarios: {sorted(unknown)}")
    return args


async def main() -> int:
    args = parse_args()
    client = build_client(args)

    print(f"Warmup request to {args.model} (excluded from stats)...", flush=True)
    start = time.perf_counter()
    while True:
        warmup = await run_request(client, args.model, "short", f"{args.seed}/warmup")
        warmup_s = time.perf_counter() - start
        # Modal answers 503 at once while the GPU container is starting; it
        # doesn't hold the request until the server is ready.
        starting = "Error code: 503" in warmup.get("error", "")
        if not starting or warmup_s > args.warmup_timeout:
            break
        await asyncio.sleep(WARMUP_POLL_SECONDS)
    if not warmup["success"]:
        print(f"Warmup failed after {warmup_s:.1f}s: {warmup['error']}", file=sys.stderr)
        return 1
    print(f"  {warmup_s:.2f}s", flush=True)

    batches = []
    for scenario in args.scenarios.split(","):
        for concurrency in map(int, args.concurrency.split(",")):
            batch = await run_batch(
                client, args.model, scenario, concurrency, args.requests, args.seed
            )
            batches.append(batch)
            print(f"  {scenario} x{concurrency}: {batch['succeeded']}/{args.requests} ok", flush=True)

    print("\n" + to_markdown(batches))
    for error in sorted({r["error"] for b in batches for r in b["requests"] if "error" in r}):
        print(f"error: {error}")

    if args.output:
        report = {
            "provider": args.provider,
            "model": args.model,
            "gpu": GPU if args.provider == "vllm" else "not disclosed by NVIDIA",
            "seed": args.seed,
            "started_at": warmup["timestamp"],
            "warmup_s": warmup_s,
            "batches": batches,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(f"\nWrote {args.output}")
    return 0 if any(b["succeeded"] for b in batches) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
