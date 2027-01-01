"""Sanity checks for env-driven CORS origin parsing (no hardcoded domains)."""

from app.core.config import Settings


def test_empty_cors_origins_by_default(monkeypatch) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    test_settings = Settings(
        _env_file=None,  # the developer's own .env may set origins
        DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
        JWT_SECRET_KEY="test-secret",
        MONGO_URL="mongodb://localhost/db",
        MONGO_DB="db",
        REDIS_URL="redis://localhost:6379/0",
    )
    assert test_settings.cors_allowed_origins == []


def test_parses_comma_separated_origins() -> None:
    test_settings = Settings(
        DATABASE_URL="postgresql+asyncpg://u:p@localhost/db",
        JWT_SECRET_KEY="test-secret",
        MONGO_URL="mongodb://localhost/db",
        MONGO_DB="db",
        REDIS_URL="redis://localhost:6379/0",
        CORS_ALLOWED_ORIGINS="http://localhost:5173, http://localhost:4173",
    )
    assert test_settings.cors_allowed_origins == ["http://localhost:5173", "http://localhost:4173"]
