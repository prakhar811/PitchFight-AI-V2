"""Runs the real FastAPI app with a deterministic, task-aware scripted AI
client in place of any real model provider — for local frontend E2E
(Playwright) only. Never touches Modal/vLLM/Nemotron.

This is separate from app/ai/providers/fake.py (the "fake" alias, for local
development) so the Playwright specs can rely on this script's exact wording
and scores. The scripted client here mirrors the same pattern
backend/tests/integration/test_simulation_api.py already uses to exercise
a full multi-task workflow (battle -> retry -> deal -> finalize) end to
end, just wired to a live server instead of an in-process test client.

Uses the same local servers as normal dev (docker-compose must be up), but
its own data: Postgres and Mongo databases named pitchfight_e2e and Redis
index 13. The Postgres database is created, migrated and seeded on start. Dev
data is never touched. CORS is set for the Vite dev server here too, so no
.env edits are needed.

Usage (from backend/):
    python -m scripts.run_e2e_backend
"""

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

os.environ["CORS_ALLOWED_ORIGINS"] = "http://localhost:5173"
# Every browser test registers from the same address.
os.environ["RATE_LIMIT_ENABLED"] = "false"

from app.core.config import settings

E2E_DATABASE = "pitchfight_e2e"
E2E_REDIS_INDEX = 13  # the app uses 0, live tests 14, integration tests 15

_DEV_DATABASE_URL = settings.DATABASE_URL


def _with_path(url: str, path: object) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{path}"))


# Before any other app import, because the database engine is created on
# import. The environment is for the two child processes below.
settings.DATABASE_URL = os.environ["DATABASE_URL"] = _with_path(_DEV_DATABASE_URL, E2E_DATABASE)
settings.MONGO_DB = os.environ["MONGO_DB"] = E2E_DATABASE
settings.REDIS_URL = os.environ["REDIS_URL"] = _with_path(settings.REDIS_URL, E2E_REDIS_INDEX)

import uvicorn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.ai.model_client import ModelClient
from app.ai.model_router import ModelRouter
from app.ai.orchestrator import AIOrchestrator
from app.ai.providers import FakeModelClient
from app.ai.schemas import ModelRequest, ModelResponse
from app.api.deps import get_ai_orchestrator
from app.main import app

_BATTLE_JSON = (
    '{{"question": "{q}", "attack_tag": "Market Size", "is_follow_up": false, "expected_evidence": []}}'
)
_RETRY_JSON = '{"feedback": "Stronger, with a real number this time.", "improved": true, "remaining_gap": null}'
_DEAL_NEGOTIATION_JSON = '{"response": "We can work with that if you show more traction.", "decision": "REJECT", "negotiation_tag": "equity"}'

_PITCH_DIMS = (
    '{"clarity": {"score": 78, "reason": "Clear framing.", "evidence": ["We solve X for Y"]}, '
    '"problem_understanding": {"score": 74, "reason": "Understands the pain.", "evidence": []}, '
    '"market_awareness": {"score": 70, "reason": "Knows the competitive set.", "evidence": []}, '
    '"differentiation": {"score": 72, "reason": "Clear wedge.", "evidence": []}, '
    '"business_model": {"score": 68, "reason": "Plausible unit economics.", "evidence": []}, '
    '"objection_handling": {"score": 65, "reason": "Handled pushback.", "evidence": []}}'
)
_PITCH_SCORING_JSON = (
    f'{{"dimensions": {_PITCH_DIMS}, "strengths": ["Clear problem framing"], '
    f'"weaknesses": ["Thin go-to-market detail"], "feedback": "Solid first pass — sharpen distribution."}}'
)

_DEAL_DIMS = (
    '{"anchoring": {"score": 64, "reason": "x", "evidence": []}, '
    '"evidence": {"score": 62, "reason": "x", "evidence": []}, '
    '"concession_control": {"score": 60, "reason": "x", "evidence": []}, '
    '"alternatives": {"score": 58, "reason": "x", "evidence": []}, '
    '"value_articulation": {"score": 66, "reason": "x", "evidence": []}, '
    '"closing": {"score": 61, "reason": "x", "evidence": []}}'
)
_DEAL_SCORING_JSON = (
    f'{{"dimensions": {_DEAL_DIMS}, "strengths": ["Held valuation firm"], '
    f'"weaknesses": ["Conceded too early on terms"], "feedback": "Solid close overall."}}'
)


class _E2EScriptedClient(ModelClient):
    """One canned, schema-correct JSON response per PromptTask, so the
    live server can run the entire battle -> retry -> deal -> finalize
    workflow deterministically without Modal."""

    async def generate(self, request: ModelRequest) -> ModelResponse:
        task = request.metadata.get("task", "")
        if task in ("BATTLE_QUESTION", "BATTLE_FOLLOWUP"):
            content = _BATTLE_JSON.format(q="Why does this need AI, specifically?")
        elif task == "RETRY_FEEDBACK":
            content = _RETRY_JSON
        elif task == "DEAL_NEGOTIATION":
            content = _DEAL_NEGOTIATION_JSON
        elif task == "PITCH_SCORING":
            content = _PITCH_SCORING_JSON
        elif task == "DEAL_SCORING":
            content = _DEAL_SCORING_JSON
        elif task in ("DEAL_REPLY", "PITCH_CHECKLIST", "DEAL_CHECKLIST"):
            # GROUNDED_AI=true: these answers depend on the prompt.
            return await FakeModelClient().generate(request)
        else:
            raise AssertionError(f"No scripted E2E response configured for task {task!r}")
        return ModelResponse(content=content, provider="scripted-e2e", model="scripted-e2e-v1")


async def _create_database() -> None:
    engine = create_async_engine(_DEV_DATABASE_URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        exists = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": E2E_DATABASE}
        )
        if not exists:
            await connection.execute(text(f"CREATE DATABASE {E2E_DATABASE}"))
    await engine.dispose()


def _prepare_database() -> None:
    asyncio.run(_create_database())
    backend = Path(__file__).resolve().parents[1]
    for module in (["alembic", "upgrade", "head"], ["app.database.seed_judge_personas"]):
        subprocess.run([sys.executable, "-m", *module], cwd=backend, check=True)


def _install_scripted_ai() -> None:
    router = ModelRouter(default_alias="scripted")
    router.register("scripted", _E2EScriptedClient())
    app.dependency_overrides[get_ai_orchestrator] = lambda: AIOrchestrator(router)


if __name__ == "__main__":
    _prepare_database()
    _install_scripted_ai()
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
