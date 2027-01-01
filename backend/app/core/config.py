"""Application settings.

Exposes generic app configuration, PostgreSQL connection settings, JWT
authentication settings, MongoDB connection settings, Redis live-state
settings, and model-abstraction settings (default alias, plus the
self-hosted vLLM endpoint and NVIDIA hosted API provider settings).
"""

from ipaddress import ip_network
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> repo root is three levels up from backend/.
_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Safe generic application configuration."""

    model_config = SettingsConfigDict(
        env_file=_REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "PitchFight AI"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api/v1"

    # PostgreSQL — asyncpg driver, no sync fallback configured.
    DATABASE_URL: str

    # JWT authentication — secret must come from the environment, never a
    # hardcoded default.
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # MongoDB — durable conversation event history.
    MONGO_URL: str
    MONGO_DB: str

    # Redis — temporary live-state/cache layer only, never sole source of truth.
    REDIS_URL: str
    REDIS_SESSION_TTL_SECONDS: int = 86400
    REDIS_JUDGE_CONFIG_TTL_SECONDS: int = 10800
    REDIS_VOICE_TTL_SECONDS: int = 1200

    # Model abstraction — which registered ModelRouter alias to use by
    # default. "fake" requires no external provider/credentials at all.
    MODEL_DEFAULT_ALIAS: str = "fake"
    # Another model for some tasks, as JSON: {"PITCH_CHECKLIST": "evaluator"}.
    # The names are app/ai/schemas.py's PromptTask values.
    MODEL_TASK_ALIASES: dict[str, str] = Field(default_factory=dict)
    # Phase 16.2: scores from cited evidence, and deal decisions from the
    # negotiation policy. Off: the live comparison missed two quality targets.
    GROUNDED_AI: bool = False

    # Real provider (Phase 12B) — the Modal-hosted vLLM/Nemotron endpoint
    # validated standalone in Phase 12A. All optional: importing Settings
    # (and running the test suite) never requires real credentials to
    # exist; a "nemotron" client just can't be constructed until they do.
    MODEL_NEMOTRON_BASE_URL: str | None = None
    MODEL_NEMOTRON_NAME: str = "pitchfight-nemotron"
    MODAL_KEY: str | None = None
    MODAL_SECRET: str | None = None
    MODEL_REQUEST_TIMEOUT: float = 30.0
    # Model calls at the same time in one server process, and how long a request
    # waits for its turn before it gets a 503.
    MODEL_MAX_CONCURRENT: int = Field(default=8, ge=1)
    MODEL_QUEUE_SECONDS: float = Field(default=10.0, ge=0)

    # Limits per simulation. The battle always has six rounds.
    MAX_RETRY_ATTEMPTS: int = Field(default=10, ge=1)
    MAX_DEAL_ROUNDS: int = Field(default=8, ge=1)

    # NVIDIA hosted API — registered as the "nvidia" alias when a key is set.
    # The key and base URL are the same variables V1 (legacy/) reads; the V2
    # model has its own name because V1's NVIDIA_OMNI_MODEL is an audio model.
    NVIDIA_API_KEY: str | None = None
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    MODEL_NVIDIA_NAME: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    # A second hosted model, registered as the "evaluator" alias.
    MODEL_EVALUATOR_NAME: str | None = None

    # Connecting to PostgreSQL, MongoDB and Redis, and waiting for a reply. Redis
    # is only a cache, so it gets less time.
    DATABASE_CONNECT_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0)
    DATABASE_COMMAND_TIMEOUT_SECONDS: float = Field(default=15.0, gt=0)
    REDIS_TIMEOUT_SECONDS: float = Field(default=1.0, gt=0)

    # Request limits. Per source address, per account (email) or per user.
    RATE_LIMIT_ENABLED: bool = True
    LOGIN_LIMIT_PER_ACCOUNT_AND_SOURCE: int = Field(default=10, ge=1)  # in 15 minutes
    LOGIN_LIMIT_PER_SOURCE: int = Field(default=50, ge=1)  # in 15 minutes
    LOGIN_LIMIT_PER_ACCOUNT: int = Field(default=100, ge=1)  # in 15 minutes
    REGISTER_LIMIT_PER_SOURCE: int = Field(default=20, ge=1)  # in an hour
    START_LIMIT_PER_USER: int = Field(default=20, ge=1)  # in an hour
    AI_LIMIT_PER_USER_MINUTE: int = Field(default=30, ge=1)
    AI_LIMIT_PER_USER_DAY: int = Field(default=500, ge=1)
    # Addresses or networks of our own reverse proxies, comma-separated. Only
    # they may say who the client is with X-Forwarded-For.
    TRUSTED_PROXIES: str = ""

    # "json" for a log collector, "text" for reading in a terminal.
    LOG_FORMAT: Literal["json", "text"] = "text"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # GET /metrics needs this as a Bearer token, and doesn't exist without it.
    METRICS_TOKEN: str | None = None

    # CORS — comma-separated list of allowed frontend origins for local/dev
    # use. Empty by default so no origin is allowed until explicitly
    # configured; production origins are never hardcoded here.
    CORS_ALLOWED_ORIGINS: str = ""

    @property
    def trusted_proxies(self) -> list[str]:
        return [value.strip() for value in self.TRUSTED_PROXIES.split(",") if value.strip()]

    @field_validator("TRUSTED_PROXIES")
    @classmethod
    def _valid_networks(cls, value: str) -> str:
        """A typing mistake should stop the server, not switch a check off."""
        for part in filter(None, map(str.strip, value.split(","))):
            ip_network(part, strict=False)
        return value

    @property
    def operation_lease_seconds(self) -> float:
        """How long one slow step may keep a simulation claimed: a first model
        attempt short enough to allow a second one (15 s), the second attempt,
        two waits for a free model slot, and time to save."""
        return 15 + self.MODEL_REQUEST_TIMEOUT + 2 * self.MODEL_QUEUE_SECONDS + 15

    @property
    def cors_allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()]


settings = Settings()  # type: ignore[call-arg]  # values come from the environment
