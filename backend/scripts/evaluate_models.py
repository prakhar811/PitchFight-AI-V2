"""Manual evaluation of candidate models on PitchFight's real prompts.

Runs the six AIOrchestrator tasks against each model on NVIDIA's hosted API
(no GPU deployment needed) and checks what the product needs from the output:

    parsed      the task's schema accepted the JSON
    rules       task rules held: one question, an unvisited focus area, the
                exact rubric dimensions
    discernment the strong pitch scored above the weak one

These are pass/fail checks on small samples, not a general quality score.
Every output is saved for reading. MANUAL ONLY: makes real API calls.

Usage (from backend/, with NVIDIA_API_KEY in .env):
    python -m scripts.evaluate_models MODEL [MODEL ...] [--repeats 5] [--output FILE]
"""

import argparse
import asyncio
import json
import statistics
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.ai import AIOrchestrator
from app.ai.model_errors import ModelError
from app.ai.model_router import ModelRouter
from app.ai.orchestrator import AIOutputParseError
from app.ai.providers import NvidiaModelClient
from app.ai.schemas import (
    BattleFollowupRequest,
    BattleQuestionRequest,
    DealNegotiationRequest,
    DealScoringRequest,
    PitchScoringRequest,
    RecentEvent,
    RetryFeedbackRequest,
)
from app.core.config import settings
from app.models.enums import Difficulty
from app.scoring.engine import ScoringEngine, ScoringError

MAX_IN_FLIGHT = 3  # stay under the hosted API's rate limit

PITCH = {
    "startup_name": "StudyPlanner AI",
    "problem": "Students struggle to plan study schedules around deadlines and energy levels.",
    "target_users": "College students",
    "solution": "An AI planner that adapts a student's study schedule daily based on progress.",
    "traction": "300 student signups from two campuses",
    "competitors": "Notion, Google Calendar, generic to-do apps",
    "ask": "$25k pre-seed to fund the first semester pilot",
}
QUESTION = "Three hundred signups is not retention. How many students came back in week four?"
STRONG_ANSWER = (
    "112 of 300, so 37%. Students who import a syllabus on day one retain at 61%, so we made "
    "that the first screen. The two cohorts since then sit at 52%. 40 students pay $6 a month."
)
WEAK_ANSWER = "Lots of them, people really love it. We don't track that but it's going to be huge."


def _shared(phase: str, answer: str | None = None, **extra: Any) -> dict[str, Any]:
    events = []
    if answer:
        events = [
            RecentEvent(role="judge", content=QUESTION, round=1, event_type="QUESTION"),
            RecentEvent(role="founder", content=answer, round=1, event_type="ANSWER"),
        ]
    return {
        "judge_config_version": "skeptical_vc-v1",
        "difficulty": Difficulty.INVESTOR,
        "pitch_snapshot": PITCH,
        "current_phase": phase,
        "battle_round": 1,
        "recent_events": events,
    } | extra


def _check_question(output: Any) -> str | None:
    if output.question.count("?") != 1:
        return f"{output.question.count('?')} question marks, expected 1"
    if output.attack_tag.strip().lower() == "retention" and not output.is_follow_up:
        return "repeated a completed focus area"
    return None


def _check_scores(score: Callable[[Any], Any]) -> Callable[[Any], str | None]:
    def check(output: Any) -> str | None:
        try:
            score(output)
        except ScoringError as exc:
            return str(exc)
        return None

    return check


Call = Callable[[AIOrchestrator], Awaitable[BaseModel]]
Check = Callable[[Any], str | None]

TASKS: dict[str, tuple[Call, Check]] = {
    "battle_question": (
        lambda o: o.generate_battle_question(
            BattleQuestionRequest(
                **_shared("PITCH_BATTLE", STRONG_ANSWER, completed_attack_tags=["Retention"])
            )
        ),
        _check_question,
    ),
    "battle_followup": (
        lambda o: o.generate_battle_followup(
            BattleFollowupRequest(
                **_shared("PITCH_BATTLE", WEAK_ANSWER, active_attack_tag="Retention"),
                prior_answer=WEAK_ANSWER,
            )
        ),
        lambda out: None if out.question.count("?") == 1 else "not exactly one question",
    ),
    "retry_feedback": (
        lambda o: o.generate_retry_feedback(
            RetryFeedbackRequest(
                **_shared("RETRY", WEAK_ANSWER),
                original_answer=WEAK_ANSWER,
                retry_answer=STRONG_ANSWER,
            )
        ),
        lambda out: None if out.improved else "missed a clear improvement",
    ),
    "deal_negotiation": (
        lambda o: o.generate_deal_negotiation(
            DealNegotiationRequest(
                **_shared("DEAL", STRONG_ANSWER, deal_round=1), founder_offer="$25k for 4%"
            )
        ),
        lambda out: None if out.response.strip() else "empty response",
    ),
    "pitch_scoring_strong": (
        lambda o: o.generate_pitch_scoring(
            PitchScoringRequest(**_shared("PITCH_SCORING", STRONG_ANSWER))
        ),
        _check_scores(ScoringEngine.score_pitch),
    ),
    "pitch_scoring_weak": (
        lambda o: o.generate_pitch_scoring(
            PitchScoringRequest(**_shared("PITCH_SCORING", WEAK_ANSWER))
        ),
        _check_scores(ScoringEngine.score_pitch),
    ),
    "deal_scoring": (
        lambda o: o.generate_deal_scoring(
            DealScoringRequest(
                **_shared("DEAL_SCORING", STRONG_ANSWER),
                original_ask="$25k for 4%",
                final_terms="$25k for 6%",
                outcome="ACCEPTED",
            )
        ),
        _check_scores(ScoringEngine.score_deal),
    ),
}


async def run_one(
    orchestrator: AIOrchestrator, model: str, task: str, limit: asyncio.Semaphore
) -> dict[str, Any]:
    result = await _run_one(orchestrator, model, task, limit)
    print(f"{model} {task}: {result['outcome']} {result.get('latency_s', '')}", flush=True)
    return result


async def _run_one(
    orchestrator: AIOrchestrator, model: str, task: str, limit: asyncio.Semaphore
) -> dict[str, Any]:
    call, check = TASKS[task]
    result: dict[str, Any] = {"model": model, "task": task, "outcome": "ok"}
    async with limit:
        start = time.perf_counter()
        try:
            output = await call(orchestrator)
        except AIOutputParseError as exc:
            return result | {"outcome": "unparseable", "detail": f"{exc}: {exc.raw_output}"[:300]}
        except ModelError as exc:
            # The provider failed, which says nothing about the model.
            return result | {"outcome": "no response", "detail": f"{type(exc).__name__}: {exc}"[:300]}
        result["latency_s"] = round(time.perf_counter() - start, 2)
    result["output"] = output.model_dump()
    if problem := check(output):
        result |= {"outcome": "broke a rule", "detail": problem}
    elif task.startswith("pitch_scoring"):
        result["score"] = float(ScoringEngine.score_pitch(output).overall_score)
    return result


def report(model: str, results: list[dict[str, Any]]) -> None:
    print(f"\n## {model}")
    for task in TASKS:
        rows = [r for r in results if r["task"] == task]
        answered = [r for r in rows if r["outcome"] != "no response"]
        passed = sum(r["outcome"] == "ok" for r in rows)
        latencies = [r["latency_s"] for r in rows if "latency_s" in r]
        median = f"{statistics.median(latencies):.1f}s" if latencies else "-"
        scores = [r["score"] for r in rows if "score" in r]
        print(
            f"{task:22} {passed}/{len(answered)} passed, {len(rows) - len(answered)} no response, "
            f"median {median}" + (f", scores {scores}" if scores else "")
        )
    for r in results:
        if r["outcome"] != "ok":
            print(f"  {r['task']}: {r['outcome']}: {r['detail']}")


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("models", nargs="+")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    async def evaluate(model: str) -> list[dict[str, Any]]:
        router = ModelRouter(default_alias="candidate")
        router.register(
            "candidate",
            NvidiaModelClient(
                api_key=settings.NVIDIA_API_KEY or "",
                model_name=model,
                base_url=settings.NVIDIA_BASE_URL,
                default_timeout_seconds=args.timeout,
            ),
        )
        orchestrator, limit = AIOrchestrator(router), asyncio.Semaphore(MAX_IN_FLIGHT)
        return await asyncio.gather(
            *(run_one(orchestrator, model, t, limit) for _ in range(args.repeats) for t in TASKS)
        )

    all_results = await asyncio.gather(*(evaluate(model) for model in args.models))
    for model, results in zip(args.models, all_results, strict=True):
        report(model, results)
    if args.output:
        flat = [r for results in all_results for r in results]
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(flat, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
