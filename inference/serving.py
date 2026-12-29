"""How the vLLM process is launched and watched. Standard library only, so it
imports inside the vLLM image and in local tests alike."""

import subprocess
import time
import urllib.error
import urllib.request

from config import (
    MAX_MODEL_LEN,
    MAX_NUM_BATCHED_TOKENS,
    MAX_NUM_SEQS,
    VLLM_PORT,
    ServingProfile,
)


def build_vllm_command(profile: ServingProfile) -> list[str]:
    return [
        "vllm", "serve", profile.model_id,
        "--revision", profile.revision,
        "--tokenizer-revision", profile.revision,
        "--served-model-name", profile.served_name,
        "--host", "0.0.0.0",
        "--port", str(VLLM_PORT),
        "--tensor-parallel-size", "1",
        "--max-model-len", str(MAX_MODEL_LEN),
        "--max-num-seqs", str(MAX_NUM_SEQS),
        "--max-num-batched-tokens", str(MAX_NUM_BATCHED_TOKENS),
        "--enable-prefix-caching",
        *profile.vllm_args,
        # Deliberately NOT included:
        #   --enable-auto-tool-choice / --tool-call-parser
        #       (PitchFight doesn't need tool calling yet)
        #   --speculative-config (stable baseline first)
    ]


def wait_until_ready(
    process: subprocess.Popen, *, port: int, timeout_seconds: float, poll_seconds: float = 2
) -> None:
    """Block until vLLM's /health answers. Raise as soon as the process exits
    (bad flag, failed download, GPU out of memory while loading) or time is up."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        exit_code = process.poll()
        if exit_code is not None:
            raise RuntimeError(
                f"vLLM exited with code {exit_code} before it was ready; see the log above"
            )
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5):
                return
        except (urllib.error.URLError, OSError):
            time.sleep(poll_seconds)
    process.terminate()
    raise RuntimeError(f"vLLM was not ready after {timeout_seconds:.0f}s")
