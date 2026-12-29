"""Centralized configuration for PitchFight's Modal + vLLM inference deployment.

Deliberately isolated from backend/ — inference dependencies (vLLM, CUDA,
Modal) never get installed into the backend virtualenv, and nothing in
backend/app/ imports from here. The backend reaches the server over HTTP
only (backend/app/ai/providers/vllm.py).

Each servable model is a ServingProfile. Pick one at deploy time with the
INFERENCE_PROFILE environment variable (default: nemotron). Profiles deploy
as separate Modal apps, so evaluating a candidate never replaces the model
in use. See docs/MODEL_EVALUATION.md for why these models.
"""

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ServingProfile:
    app_name: str
    model_id: str
    # Exact commit, so a new upload to the model repo can't change what we serve.
    revision: str
    served_name: str
    image: str
    # Model-specific `vllm serve` flags. Shared ones are in serving.py.
    vllm_args: tuple[str, ...]
    image_env: dict[str, str] = field(default_factory=dict)
    # Host RAM request. None = Modal's default.
    memory_mib: int | None = None


PROFILES = {
    # In use. Validated on a live H100 — see PHASE_12A_RESULTS.md.
    "nemotron": ServingProfile(
        app_name="pitchfight-nemotron-inference",
        model_id="nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4",
        # Unchanged since 2026-09-10, so this is what "main" resolved to when
        # Phase 12A validated the model on 2026-09-20.
        revision="bee7596271d1495f6992ae224aefde4410e816b8",
        served_name="pitchfight-nemotron",
        # The official NVIDIA/vLLM day-0 recipe image for this exact model —
        # not a from-scratch pip install. Its hybrid Mamba+MoE architecture
        # depends on kernel libraries (Humming, FlashInfer) whose versions are
        # tightly matched to this tag.
        # https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4
        image="vllm/vllm-openai:v0.27.1",
        # Required for this model's Humming MoE kernels.
        image_env={"VLLM_HUMMING_MOE_GEMM_TYPE": "indexed"},
        # NVIDIA-recommended H100 serving path for this architecture.
        vllm_args=(
            "--mamba-backend", "flashinfer",
            "--moe-backend", "humming",
            "--linear-backend", "humming",
            "--mamba-ssu-algorithm", "horizontal",
            "--mamba-cache-mode", "align",
            "--mamba-ssm-cache-dtype", "float16",
            "--enable-mamba-cache-stochastic-rounding",
            "--mamba-cache-philox-rounds", "5",
            "--reasoning-parser", "nemotron_v3",
        ),
    ),
    # Evaluation candidate. NOT YET DEPLOYED: these flags follow vLLM's
    # published recipe but have not run on our infrastructure.
    # https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B?hardware=h100
    "qwen": ServingProfile(
        app_name="pitchfight-qwen-inference",
        model_id="Qwen/Qwen4-35B-A3B-FP8",
        revision="96ea0a8503cae69ab63ba4710bce595e50d2998e",
        served_name="pitchfight-qwen",
        image="vllm/vllm-openai:v0.36.0",  # first release with Qwen4 support
        # The recipe keeps a 20.5 GB lookup table in host RAM.
        memory_mib=40 * 1024,
        vllm_args=(
            # The tokenizer ships as Python code in the model repo; pinned to
            # the same commit as the weights.
            "--trust-remote-code",
            "--code-revision", "96ea0a8503cae69ab63ba4710bce595e50d2998e",
            "--disable-flashinfer-autotune",
            "--kv-cache-dtype", "nvfp4",
            "--attention-config.indexer_kv_dtype", "fp8",
            "--reasoning-parser", "qwen4",
        ),
    ),
}

PROFILE_ENV_VAR = "INFERENCE_PROFILE"
PROFILE_NAME = os.environ.get(PROFILE_ENV_VAR, "nemotron")
if PROFILE_NAME not in PROFILES:
    raise ValueError(f"{PROFILE_ENV_VAR}={PROFILE_NAME!r} is not one of {sorted(PROFILES)}")
PROFILE = PROFILES[PROFILE_NAME]

# --- Context / concurrency — product decisions, not NVIDIA's defaults ------

# Both models support up to ~1M tokens of context. PitchFight doesn't need
# anywhere close to that for a pitch simulation — 32768 keeps KV-cache
# memory small and GPU headroom large for this first deployment.
MAX_MODEL_LEN = 32768

# NVIDIA's published max-throughput recipe uses max-num-seqs=256, tuned for
# batch throughput. PitchFight needs interactive latency, not batch
# throughput — start much lower and tune up later from real benchmark data.
MAX_NUM_SEQS = 32

# Kept from the official recipe's batched-token budget. Safe to leave as-is
# since MAX_MODEL_LEN here is already far smaller than the recipe's context.
MAX_NUM_BATCHED_TOKENS = 16384

# --- GPU / infra -------------------------------------------------------------

GPU = "H100"  # exactly one GPU — no tensor parallelism, no multi-replica.
VLLM_PORT = 8000

HF_SECRET_NAME = "huggingface-secret"  # Modal Secret NAME only — never the value.

HF_CACHE_VOLUME_NAME = "pitchfight-hf-cache"
VLLM_CACHE_VOLUME_NAME = "pitchfight-vllm-cache"

HF_CACHE_MOUNT_PATH = "/root/.cache/huggingface"
VLLM_CACHE_MOUNT_PATH = "/root/.cache/vllm"

# First cold boot downloads ~20+ GB of weights, then loads/compiles them —
# budget generously so a slow download doesn't get killed mid-way.
STARTUP_TIMEOUT_SECONDS = 20 * 60

# Development deployment: scale to zero after this long with no requests.
SCALEDOWN_WINDOW_SECONDS = 10 * 60

# Speculative decoding is off in every profile: stable baseline first.
