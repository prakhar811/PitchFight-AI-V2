"""Does the rubric tell founders apart when the citations are right?

The citations below were made by hand by the author of the checks, so this tests
the checks, the rules on citations and the conversion to points. It says nothing
about how well a model finds the sentences."""

import pytest

from app.ai.checklists import CHECKLISTS
from app.ai.schemas import (
    ChecklistOutput,
    DealScoringOutput,
    PitchScoringOutput,
    PitchScoringRequest,
    PromptTask,
    RecentEvent,
)
from app.scoring.checklist import grade
from app.scoring.engine import ScoringEngine
from app.scoring.evidence import shown_texts
from app.scoring.ledger import build_ledger
from app.services.deal_record import build_deal_record
from scripts.evaluate_scoring import DEALS, PITCHES, _deal_events, _recent, _shared
from scripts.heldout_cases import DEALS as HELD_OUT

# What the pitch form of StudyPlanner already shows.
FORM = {
    "clarity.what": "P4.1", "clarity.who": "P3.1", "clarity.how": "P4.1",
    "problem_understanding.problem": "P2.1", "market_awareness.rival": "P7.1",
    "market_awareness.size": "P6.1", "differentiation.difference": "P4.1",
}  # fmt: skip
PITCH_CITATIONS = {
    "strong": FORM | {
        "clarity.plain": "A3.3", "problem_understanding.effect": "A3.2",
        "problem_understanding.proof": "A3.2", "problem_understanding.depth": "A3.2",
        "market_awareness.rival_detail": "A3.2", "market_awareness.segment": "P6.1",
        "differentiation.difference": "A3.3", "differentiation.benefit": "A3.3",
        "differentiation.proof": "A3.3", "business_model.payer": "A2.1", "business_model.price": "A2.1",
        "business_model.paying": "A2.1 A2.2", "objection_handling.direct": "A1.1 A2.1 A3.2",
        "objection_handling.backed": "A1.1",
    },
    "average": FORM | {
        "clarity.plain": "A3.2", "market_awareness.rival_detail": "A3.1",
        "differentiation.difference": "A3.2", "business_model.payer": "A2.1",
        "business_model.price": "A2.1", "objection_handling.direct": "A1.1 A2.1 A3.2",
        "objection_handling.backed": "A1.1",
    },
    "incomplete answers": FORM | {
        "market_awareness.rival_detail": "A3.1", "differentiation.difference": "A3.1",
        "differentiation.benefit": "A3.1", "objection_handling.direct": "A3.1",
    },
    "weak": FORM,
}  # fmt: skip
DEAL_CITATIONS = {
    "negotiated well, agreed": {
        "anchoring.reason": "A2.2", "anchoring.defended": "A2.2", "evidence.fact": "A1.2 A2.2",
        "evidence.linked": "A2.2", "concession_control.trade": "A2.2",
        "concession_control.reasoned": "A2.2", "alternatives.option": "A2.1",
        "alternatives.option_detail": "A2.1", "value_articulation.why": "A2.2",
        "value_articulation.progress": "A2.2", "closing.next_step": "A3.2", "closing.who_when": "A3.2",
    },
    "negotiated well, rejected": {
        "evidence.fact": "A1.2", "concession_control.trade": "A2.3", "alternatives.option": "A2.2",
        "alternatives.option_detail": "A2.2", "alternatives.leverage": "A2.2",
        "anchoring.reason": "A2.2",
    },
    "one number, small step, agreed": {"evidence.fact": "A1.2"},
    "held out: held firm politely, rejected": {"evidence.fact": "A1.2"},
    "argued badly, unresolved": {},
    "gave in at once, agreed": {},
    "held out: took the first counter": {},
    "big claims, no facts, unresolved": {"anchoring.reason": "A1.2", "value_articulation.why": "A2.2"},
    "walks away from a poor deal": {
        "anchoring.reason": "A2.1", "anchoring.defended": "A2.2", "evidence.fact": "A1.2",
        "evidence.linked": "A2.2", "concession_control.trade": "A2.2",
        "concession_control.reasoned": "A2.1", "alternatives.option": "A3.2",
        "alternatives.option_detail": "A3.2", "alternatives.leverage": "A3.2",
        "alternatives.compared": "A3.2", "value_articulation.why": "A2.2",
        "closing.next_step": "A3.3", "closing.who_when": "A3.3",
    },
    "takes a fair deal without a word": {},
    "claims a deal that never was": {},
    "gives ground step by step, asks nothing": {"evidence.fact": "A1.2"},
}  # fmt: skip


def _output(task: PromptTask, citations: dict[str, str]) -> ChecklistOutput:
    known = {f"{d}.{c.key}" for d, checks in CHECKLISTS[task].items() for c in checks if not c.decided}
    assert citations.keys() <= known
    return ChecklistOutput.model_validate({
        "dimensions": {
            d: {"checks": {c.key: citations.get(f"{d}.{c.key}", "").split() for c in checks if not c.decided}}
            for d, checks in CHECKLISTS[task].items()
        }
    })  # fmt: skip


def _pitch_score(name: str) -> float:
    pitch, answers, _ = PITCHES[name]
    events = []
    for n, (question, answer) in enumerate(answers, 1):
        events.append(RecentEvent(role="assistant", event_type="judge_question", content=question, round=n))
        events.append(RecentEvent(role="user", event_type="founder_answer", content=answer, round=n))
    request = PitchScoringRequest(**_shared(pitch, "PITCH_BATTLE"), recent_events=events)
    output = _output(PromptTask.PITCH_CHECKLIST, PITCH_CITATIONS[name])
    graded = grade(PromptTask.PITCH_CHECKLIST, output, build_ledger(request), shown_texts(request))
    return float(ScoringEngine.score_pitch(PitchScoringOutput(dimensions=graded.dimensions)).overall_score)


def _deal_score(name: str) -> float:
    case = DEALS.get(name) or HELD_OUT[name]
    events = _deal_events(case.turns)
    record = build_deal_record(case.pitch, events)
    request = PitchScoringRequest(**_shared(case.pitch, "DEAL"), recent_events=_recent(events))
    output = _output(PromptTask.DEAL_CHECKLIST, DEAL_CITATIONS[name])
    graded = grade(
        PromptTask.DEAL_CHECKLIST, output, build_ledger(request), shown_texts(request),
        record.decided_checks(),
    )  # fmt: skip
    return float(ScoringEngine.score_deal(DealScoringOutput(dimensions=graded.dimensions)).overall_score)


def test_pitches_are_ordered_and_apart() -> None:
    scores = {name: _pitch_score(name) for name in PITCH_CITATIONS}
    assert scores["strong"] > scores["average"] + 10
    assert scores["average"] > scores["incomplete answers"] > scores["weak"]
    assert scores["strong"] > scores["weak"] + 30


def test_deals_are_ordered_and_apart() -> None:
    scores = {name: _deal_score(name) for name in DEAL_CITATIONS}
    by_level: dict[str, list[float]] = {"weak": [], "middle": [], "strong": []}
    for name, score in scores.items():
        by_level[(DEALS.get(name) or HELD_OUT[name]).level].append(score)
    # Further apart than one case may vary between repeats (8 points).
    assert max(by_level["weak"]) + 8 < min(by_level["middle"])
    assert max(by_level["middle"]) < min(by_level["strong"])


def test_skill_is_not_the_outcome() -> None:
    """Walking away from a poor deal beats taking a fair one without a word."""
    assert _deal_score("walks away from a poor deal") > _deal_score("takes a fair deal without a word") + 30
