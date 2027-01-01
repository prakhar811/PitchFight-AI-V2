"""Manual, one-off end-to-end smoke test (Phase 16) of the real FastAPI app
with the configured model provider. Exercises exactly:

    register -> start simulation -> submit ONE battle answer

That's it — deliberately short. This is a smoke test that the full stack
(auth -> SimulationWorkflowService -> AIOrchestrator -> ModelRouter ->
provider -> typed result -> Mongo/Redis/Postgres persistence) works end to
end, not a full battle-to-FINAL replay.

MODEL_DEFAULT_ALIAS chooses the provider:
    fake      free rehearsal, no model is called
    nvidia    two calls to NVIDIA's hosted API
    nemotron  two calls to the self-hosted model: STARTS THE PAID GPU. Warm it
              up first (see inference/README.md), or this fails with a 503.

Data safety: Mongo and Redis data goes to databases used only by this script.
Postgres rows go to the dev database, under a user unique to the run. Only
that run's data is deleted afterwards, even on failure. See live_test_run.py.

MANUAL ONLY: never runs during pytest. Never prints credentials.

Usage (from backend/, with docker-compose services up):
    python -m scripts.test_live_end_to_end
    python -m scripts.test_live_end_to_end --cleanup RUN_ID   # after a killed run
"""

import argparse
import asyncio
import sys
import traceback
import uuid

import httpx

from app.api.deps import get_conversations_collection, get_redis_client
from app.core.config import settings
from app.database.mongo import close_mongo_client
from app.database.postgres import async_session_maker
from app.main import app
from app.repositories.pitch_repository import PitchRepository
from scripts.live_test_run import (
    CleanupIncompleteError,
    LiveTestRun,
    live_test_conversations,
    live_test_redis,
)

PITCH = {
    "startup_name": "StudyPlanner AI",
    "problem": "Students struggle to plan study schedules around deadlines and energy levels.",
    "target_users": "College students",
    "solution": "An AI planner that adapts a student's study schedule daily based on progress.",
    "why_ai": "Static planners don't adapt; an AI planner reschedules automatically as plans slip.",
    "traction": "300 student signups from two campuses",
    "competitors": "Notion, Google Calendar, generic to-do apps",
    "ask": "$25k pre-seed to fund the first semester pilot",
}
PASSWORD = "correcthorse123"


class StepFailedError(Exception):
    """The app answered a request with an unexpected status."""


def _check(step: str, response: httpx.Response, expected_status: int) -> dict:
    if response.status_code != expected_status:
        raise StepFailedError(f"{step} returned {response.status_code}: {response.text}")
    return response.json()


async def run_scenario(run: LiveTestRun) -> None:
    """Play the scenario, storing its data where `run` says. Doesn't clean up."""
    overrides = {
        get_conversations_collection: lambda: run.conversations,
        get_redis_client: lambda: run.redis_client,
    }
    app.dependency_overrides.update(overrides)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver/api/v1"
        ) as client:
            credentials = {"email": run.email, "password": PASSWORD}
            user = _check("register", await client.post("/auth/register", json=credentials), 201)
            login = _check("login", await client.post("/auth/login", json=credentials), 200)
            client.headers["Authorization"] = f"Bearer {login['access_token']}"

            async with async_session_maker() as session:
                pitch = await PitchRepository(session).create(
                    user_id=uuid.UUID(user["id"]), **PITCH
                )
                await session.commit()
                await session.refresh(pitch)

            start = {
                "pitch_id": str(pitch.id),
                "persona_type": "skeptical_vc",
                "difficulty": "INVESTOR",
            }
            started = _check("start", await client.post("/simulations", json=start), 201)
            simulation_id = started["simulation"]["id"]
            run.simulation_ids.add(uuid.UUID(simulation_id))
            print(f"Judge question: {started['judge_question']['question']!r}")
            print(f"Attack tag: {started['judge_question']['attack_tag']!r}")

            answer = {"answer": "We have 300 signups across two campuses and grew 20% last month."}
            answered = _check(
                "answer", await client.post(f"/simulations/{simulation_id}/answer", json=answer), 200
            )
            print(f"Next judge question: {answered['judge_question']['question']!r}")
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)


async def main() -> int:
    parser = argparse.ArgumentParser(description="End-to-end smoke test")
    parser.add_argument(
        "--cleanup", type=uuid.UUID, metavar="RUN_ID", help="only delete an earlier run's data"
    )
    args = parser.parse_args()

    run = LiveTestRun(live_test_conversations(), live_test_redis())
    try:
        if args.cleanup:
            run.run_id = args.cleanup
            await run.cleanup()
            print(f"Cleaned up run {run.run_id}")
            return 0

        print(f"Run {run.run_id}, provider {settings.MODEL_DEFAULT_ALIAS!r}")
        try:
            await run_scenario(run)
        except StepFailedError as exc:
            print(f"FAILED: {exc}", file=sys.stderr)
            return 1
        except Exception:  # noqa: BLE001 — report it even if cleanup fails too
            traceback.print_exc()
            return 1
        finally:
            await run.cleanup()
        print(f"OK: the full stack works with provider {settings.MODEL_DEFAULT_ALIAS!r}.")
        return 0
    except CleanupIncompleteError as exc:
        print(
            f"CLEANUP INCOMPLETE: {exc}\nRun again with: --cleanup {run.run_id}", file=sys.stderr
        )
        return 1
    finally:
        await run.redis_client.aclose()
        await close_mongo_client()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
