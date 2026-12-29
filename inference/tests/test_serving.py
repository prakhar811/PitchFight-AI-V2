"""Local tests for the launcher and the benchmark's arithmetic. No Modal,
GPU or network access: the vLLM process is replaced by small Python ones."""

import argparse
import asyncio
import importlib
import subprocess
import sys

import pytest

import benchmark
import config
from serving import build_vllm_command, wait_until_ready

HEALTHY_SERVER = """
import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
    def log_message(self, *a): pass
s = http.server.HTTPServer(("127.0.0.1", 0), H)
print(s.server_port, flush=True)
s.serve_forever()
"""


@pytest.mark.parametrize("profile", config.PROFILES.values(), ids=config.PROFILES)
def test_command_pins_the_model_and_limits(profile) -> None:
    command = build_vllm_command(profile)
    assert command[:3] == ["vllm", "serve", profile.model_id]
    for flag, value in [
        ("--revision", profile.revision),
        ("--tokenizer-revision", profile.revision),
        ("--served-model-name", profile.served_name),
        ("--max-model-len", "32768"),
    ]:
        assert command[command.index(flag) + 1] == value
    assert len(profile.revision) == 40, "a commit sha, not a branch"
    if "--trust-remote-code" in command:
        assert command[command.index("--code-revision") + 1] == profile.revision


def test_profiles_deploy_side_by_side() -> None:
    assert len({p.app_name for p in config.PROFILES.values()}) == len(config.PROFILES)


def test_profile_selection(monkeypatch) -> None:
    try:
        monkeypatch.setenv(config.PROFILE_ENV_VAR, "qwen")
        assert importlib.reload(config).PROFILE.served_name == "pitchfight-qwen"
        monkeypatch.setenv(config.PROFILE_ENV_VAR, "nope")
        with pytest.raises(ValueError, match="nope"):
            importlib.reload(config)
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_wait_returns_once_healthy() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", HEALTHY_SERVER], stdout=subprocess.PIPE, text=True
    ) as process:
        try:
            port = int(process.stdout.readline())
            wait_until_ready(process, port=port, timeout_seconds=10, poll_seconds=0.05)
        finally:
            process.kill()


def test_wait_fails_fast_when_the_model_does_not_load() -> None:
    with subprocess.Popen([sys.executable, "-c", "raise SystemExit(3)"]) as process:
        process.wait()
        with pytest.raises(RuntimeError, match="code 3"):
            wait_until_ready(process, port=9, timeout_seconds=600)


def test_wait_gives_up_and_stops_the_process() -> None:
    with subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]) as process:
        with pytest.raises(RuntimeError, match="not ready"):
            wait_until_ready(process, port=9, timeout_seconds=0.1, poll_seconds=0.05)
        assert process.wait(timeout=5) is not None


def test_percentile_is_a_measured_value() -> None:
    values = [float(n) for n in range(1, 21)]
    assert benchmark.percentile(values, 0.95) == 19
    assert benchmark.percentile([7.0], 0.95) == 7


def test_p95_needs_enough_samples() -> None:
    assert benchmark.summarize([1.0] * 19)["p95"] is None
    assert benchmark.summarize([1.0] * 20)["p95"] == 1
    assert benchmark.summarize([]) == {"n": 0}


def test_decode_rate_excludes_the_first_token() -> None:
    assert benchmark.decode_rate(11, first_s=1.0, last_s=2.0) == 10
    assert benchmark.decode_rate(1, 1.0, 1.0) is None
    assert benchmark.decode_rate(None, 1.0, 2.0) is None


def test_prompts_differ_per_request_but_repeat_across_providers() -> None:
    first, second = (benchmark.build_messages("short", f"1/short/1/{i}") for i in range(2))
    # The first line must differ, or the prefix cache would speed up repeats.
    assert first[0]["content"].split("\n")[0] != second[0]["content"].split("\n")[0]
    assert first == benchmark.build_messages("short", "1/short/1/0")


def test_markdown_survives_a_batch_with_no_successes() -> None:
    batch = {
        "scenario": "short", "concurrency": 1, "succeeded": 0, "failed": 2,
        "aggregate_output_tokens_per_s": 0.0,
    } | {k: {"n": 0} for k in ("latency_s", "ttft_s", "decode_tokens_per_s", "input_tokens", "output_tokens")}
    assert "0/2" in benchmark.to_markdown([batch])


def test_warmup_waits_while_the_gpu_container_starts(monkeypatch, capsys) -> None:
    outcomes = iter(
        [
            {"success": False, "error": "InternalServerError: Error code: 503 - no upstreams"},
            {"success": False, "error": "AuthenticationError: Error code: 401 - no"},
        ]
    )
    calls = []

    async def fake_request(*args):
        calls.append(args)
        return next(outcomes)

    args = argparse.Namespace(model="m", seed="1", warmup_timeout=60)
    monkeypatch.setattr(benchmark, "parse_args", lambda: args)
    monkeypatch.setattr(benchmark, "build_client", lambda _: None)
    monkeypatch.setattr(benchmark, "run_request", fake_request)
    monkeypatch.setattr(benchmark, "WARMUP_POLL_SECONDS", 0)
    # 503 means "still starting" and is tried again; a 401 never gets better.
    assert asyncio.run(benchmark.main()) == 1
    assert len(calls) == 2
    assert "401" in capsys.readouterr().err
