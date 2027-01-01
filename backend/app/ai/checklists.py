"""The rubric as observable checks (GROUNDED_AI).

Every dimension has four checks. The model only says which numbered sentences
of the founder show each one, and [] means "not shown". The application turns
the number of checks met into a level from 0 to 4 and the level into points
(app/scoring/checklist.py). The dimensions and their weights are unchanged.

Checks marked `decided` are never asked: the application works them out from
the offers, the calculations or the other answers.
"""

from dataclasses import dataclass

from app.ai.schemas import PromptTask

# Raise it when a check, its meaning or the conversion to points changes.
CHECKLIST_PROMPT_VERSION = "checklist-v3"


@dataclass(frozen=True)
class Check:
    key: str
    label: str  # completes "Shown: ..." and "Missing: ..." for the founder
    asks: str = ""  # what the model looks for
    decided: bool = False
    # What a cited sentence must contain, so that a real quote can't support a
    # conclusion it has nothing to do with.
    number: bool = False
    money: bool = False
    said_live: bool = False  # in an answer or message, not in the pitch form
    concrete: bool = False  # a boast, a commonplace or a refusal doesn't count
    not_from: str = ""  # a pitch field that says something else, so it never counts
    compares: bool = False  # in the pitch form, only words that compare count
    their_gain: bool = False  # asking the judge for something doesn't count


PITCH_CHECKS: dict[str, tuple[Check, ...]] = {
    "clarity": (
        Check("what", "what the product does", "says what the product does", concrete=True),
        Check("who", "who it is for", "names a specific group it is for", concrete=True),
        Check(
            "how", "how it works for a user",
            "describes concretely what the user does or gets, or how it works", concrete=True,
        ),
        Check(
            "plain", "a clear answer in plain words",
            "explains the product, its use or its users clearly in an answer to the judge",
            said_live=True, concrete=True,
        ),
    ),
    "problem_understanding": (
        Check(
            "problem", "a specific problem", "names a specific problem someone has", concrete=True
        ),
        Check(
            "effect", "what the problem costs people",
            "says what the problem causes or costs the people who have it", concrete=True,
        ),
        Check(
            "proof", "proof that the problem is real",
            "shows that people have the problem, with a number, an interview, a test or a real "
            "case. That people use the product is no proof of the problem",
            concrete=True, not_from="Traction",
        ),
        Check(
            "depth", "more about the problem when asked",
            "adds something about the problem or the people who have it in an answer to the judge",
            said_live=True, concrete=True,
        ),
    ),
    "market_awareness": (
        Check(
            "rival", "a named competitor or alternative",
            "names a competitor, or what people use today instead",
        ),
        Check(
            "rival_detail", "what that alternative does or lacks",
            "says what a competitor or alternative does, lacks or would need", concrete=True,
        ),
        Check(
            "size", "a number for the market or its demand",
            "gives a number for the market, the demand or the customers reached", number=True,
        ),
        Check(
            "segment", "where the first customers come from",
            "says which customers come first, or how they are reached. Naming who it is for is not "
            "enough", concrete=True, not_from="Target Users",
        ),
    ),
    "differentiation": (
        Check(
            "difference", "a clear difference",
            "states something this product does that the alternatives don't", concrete=True,
            compares=True,
        ),
        Check(
            "benefit", "why the difference matters",
            "says why that difference matters to a user", concrete=True,
        ),
        Check(
            "proof", "proof that the difference works",
            "backs the difference with a result, a test, an interview or what users did",
            number=True, concrete=True,
        ),
        Check(
            "lasting", "why it is hard to copy",
            "gives a reason why others can't easily copy it, or why users would stay", concrete=True,
        ),
    ),
    "business_model": (
        Check("payer", "who pays", "says who pays or would pay", concrete=True),
        Check("price", "a price", "states a price or what a customer pays", money=True),
        Check(
            "paying", "proof that someone pays, or the cost side",
            "shows that someone already pays, or gives a real revenue or cost figure", number=True,
        ),
        Check("adds_up", "figures that add up", decided=True),
    ),
    "objection_handling": (
        Check(
            "direct", "a direct answer to the judge",
            "answers the judge's own question directly. Cite one sentence for EVERY question "
            "that was answered directly, not only the best one. Saying that they don't know, won't "
            "say or will decide later is no answer, and neither is praise or vision",
            said_live=True, concrete=True,
        ),
        Check("half", "direct answers to at least half of the questions", decided=True),
        Check("nearly_all", "direct answers to nearly all questions", decided=True),
        Check(
            "backed", "an answer backed by a fact",
            "backs an answer to the judge with a number, a result or a real example",
            said_live=True, number=True, concrete=True,
        ),
    ),
}  # fmt: skip

DEAL_CHECKS: dict[str, tuple[Check, ...]] = {
    "anchoring": (
        Check("terms", "clear terms of your own", decided=True),
        Check(
            "reason", "a reason for your terms",
            "gives a reason for the terms they ask for or refuse", said_live=True, concrete=True,
        ),
        Check("kept", "terms of your own after the judge pushed back", decided=True),
        Check(
            "defended", "a fact in defence of your terms",
            "defends their terms with a specific fact", said_live=True, number=True, concrete=True,
        ),
    ),
    "evidence": (
        Check(
            "fact", "a specific fact",
            "uses a specific fact or figure other than the terms themselves. Cite every one",
            said_live=True, number=True, concrete=True,
        ),
        Check("several", "more than one fact", decided=True),
        Check(
            "linked", "a fact tied to the terms",
            "uses a fact to support the price, the share or the amount", said_live=True,
            number=True, concrete=True,
        ),
        Check(
            "objection", "a fact that answers the judge's doubt",
            "answers a doubt the judge raised with a fact", said_live=True, number=True,
            concrete=True,
        ),
    ),
    "concession_control": (
        Check("not_at_once", "not giving in at once", decided=True),
        Check(
            "trade", "something asked for in return",
            "asks for something in return, or ties a concession to a condition", said_live=True,
        ),
        Check(
            "reasoned", "a reason for moving or for staying",
            "gives a reason why they move, or why they won't", said_live=True, concrete=True,
        ),
        Check(
            "protected", "a better result than the judge's first terms, or a position held for a reason",
            decided=True,
        ),
    ),
    "alternatives": (
        Check(
            "option", "another option",
            "says they have another option, such as an offer, an investor or going on without one",
            said_live=True,
        ),
        Check(
            "option_detail", "who or what that option is",
            "says something specific about that option: who it is, its terms or its timing",
            said_live=True,
        ),
        Check(
            "leverage", "using that option in the negotiation",
            "uses the option to support their own terms", said_live=True,
        ),
        Check(
            "compared", "comparing it with the judge's terms",
            "compares the option with what the judge offers", said_live=True,
        ),
    ),
    "value_articulation": (
        Check(
            "why", "why the terms are fair",
            "says why the terms or the value of the company are fair", said_live=True,
            concrete=True,
        ),
        Check(
            "progress", "a link to real progress",
            "links the terms to traction or progress", said_live=True, number=True, concrete=True,
        ),
        Check(
            "use_of_money", "what the money will achieve",
            "says what the money will be used for or make possible", said_live=True, concrete=True,
        ),
        Check(
            "both_sides", "what the judge gains",
            "says what the investor gets out of the deal, such as growth or a return. What the "
            "founder asks the investor to do is not the investor's gain", said_live=True,
            concrete=True, their_gain=True,
        ),
    ),
    "closing": (
        Check("offer", "an offer or agreement you bargained for", decided=True),
        Check(
            "next_step", "a concrete next step",
            "proposes a next step, such as signing, sending papers or meeting", said_live=True,
        ),
        Check(
            "who_when", "who does it or when",
            "says who does that step, or by when", said_live=True,
        ),
        Check(
            "asks_decision", "asking for a decision or confirming the terms",
            "asks the judge for a decision, or repeats the agreed terms to confirm them",
            said_live=True,
        ),
    ),
}  # fmt: skip

CHECKLISTS: dict[PromptTask, dict[str, tuple[Check, ...]]] = {
    PromptTask.PITCH_CHECKLIST: PITCH_CHECKS,
    PromptTask.DEAL_CHECKLIST: DEAL_CHECKS,
}


def check_names(checks: dict[str, tuple[Check, ...]]) -> list[str]:
    return [f"{dimension}.{check.key}" for dimension, items in checks.items() for check in items]
