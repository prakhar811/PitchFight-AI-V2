"""For every test: request limits are off, because hundreds of tests share one
address. test_rate_limits.py switches them on for itself. GROUNDED_AI is off
too, whatever .env says: the tests for it switch it on (`grounded`)."""

import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    monkeypatch.setattr(settings, "GROUNDED_AI", False)


@pytest.fixture
def grounded(_defaults, monkeypatch):
    monkeypatch.setattr(settings, "GROUNDED_AI", True)
