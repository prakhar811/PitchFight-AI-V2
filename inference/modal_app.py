"""Modal + vLLM inference server for PitchFight.

    Modal H100
        v
    vLLM (official image, tag set by the profile)
        v
    the profile's model (default: Nemotron 3.5 Lightning)
        v
    OpenAI-compatible HTTP API (/health, /v1/models, /v1/chat/completions)

The backend reaches it through backend/app/ai/providers/vllm.py.

Deploy (add INFERENCE_PROFILE=qwen in front to deploy the other profile):
    modal deploy inference/modal_app.py

Logs:
    modal app logs pitchfight-nemotron-inference

Stop (scale down / tear down the deployment):
    modal app stop pitchfight-nemotron-inference

See inference/README.md for the full command reference, costs, and how to
authenticate a client against this server (Modal proxy auth stays ON —
see the `unauthenticated` note below).
"""

import subprocess

import modal

from config import (
    GPU,
    HF_CACHE_MOUNT_PATH,
    HF_CACHE_VOLUME_NAME,
    HF_SECRET_NAME,
    PROFILE,
    PROFILE_ENV_VAR,
    PROFILE_NAME,
    SCALEDOWN_WINDOW_SECONDS,
    STARTUP_TIMEOUT_SECONDS,
    VLLM_CACHE_MOUNT_PATH,
    VLLM_CACHE_VOLUME_NAME,
    VLLM_PORT,
)
from serving import build_vllm_command, wait_until_ready

# ---------------------------------------------------------------------------
# Container image — the official vLLM image validated for the profile's model
# (see config.py). Its own ENTRYPOINT is cleared so Modal can run its
# container lifecycle (@modal.enter/@modal.exit) instead of the image
# immediately launching vLLM itself.
# ---------------------------------------------------------------------------

vllm_image = (
    modal.Image.from_registry(PROFILE.image)
    .entrypoint([])
    .run_commands("ln -sf $(which python3) /usr/bin/python")
    .env(
        {
            "HF_XET_HIGH_PERFORMANCE": "1",  # faster weight downloads into the cache volume
            # config.py is imported again inside the container, where it must
            # resolve to the profile chosen on the deploying machine.
            PROFILE_ENV_VAR: PROFILE_NAME,
            **PROFILE.image_env,
        }
    )
    # Modal only auto-mounts modal_app.py itself into the remote container,
    # not sibling local modules — without this the imports above fail remotely
    # with ModuleNotFoundError even though they work locally.
    .add_local_python_source("config", "serving")
)

# ---------------------------------------------------------------------------
# Persistent caches — first cold boot downloads weights into these; later
# containers reuse them instead of re-downloading ~20+ GB every start.
# ---------------------------------------------------------------------------

hf_cache_volume = modal.Volume.from_name(HF_CACHE_VOLUME_NAME, create_if_missing=True)
vllm_cache_volume = modal.Volume.from_name(VLLM_CACHE_VOLUME_NAME, create_if_missing=True)

app = modal.App(PROFILE.app_name)


@app.server(
    image=vllm_image,
    gpu=GPU,
    memory=PROFILE.memory_mib,
    secrets=[modal.Secret.from_name(HF_SECRET_NAME)],  # injects HF_TOKEN only — value never touches our code
    volumes={
        HF_CACHE_MOUNT_PATH: hf_cache_volume,
        VLLM_CACHE_MOUNT_PATH: vllm_cache_volume,
    },
    port=VLLM_PORT,
    startup_timeout=STARTUP_TIMEOUT_SECONDS,
    scaledown_window=SCALEDOWN_WINDOW_SECONDS,
    # Cost safety: min_containers is left unset (defaults to 0 — true
    # scale-to-zero when idle) and max_containers is capped at exactly 1,
    # so this can never accidentally scale out to a second H100 replica.
    max_containers=1,
    # unauthenticated defaults to False — Modal proxy authentication stays
    # required. See inference/README.md for how clients authenticate.
)
class Server:
    @modal.enter()
    def start(self) -> None:
        cmd = build_vllm_command(PROFILE)
        print("Starting vLLM:", " ".join(cmd))
        self.process = subprocess.Popen(cmd)
        # Without this, a failed model load would hold the GPU until
        # STARTUP_TIMEOUT_SECONDS with nothing listening on the port.
        wait_until_ready(self.process, port=VLLM_PORT, timeout_seconds=STARTUP_TIMEOUT_SECONDS)

    @modal.exit()
    def stop(self) -> None:
        self.process.terminate()
