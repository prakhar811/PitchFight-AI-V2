# Scoring and deals

This describes the default pipeline. With `GROUNDED_AI=true`, scorecards and deal replies are made differently: see [AI evaluation architecture](./AI_EVALUATION_ARCHITECTURE.md) and [Negotiation engine](./NEGOTIATION_ENGINE_GUIDE.md).

The model judges. The backend owns the rules: it checks the judgment, does the maths, decides what was agreed, and saves the result.

| The model decides | The backend decides |
|---|---|
| A 0 to 100 score per dimension, with a reason and quotes | Which dimensions exist, their weights, the total and the label |
| Strengths, weaknesses, feedback | Whether each quote was really said |
| Accept, reject, counter or discuss, and the wording | Whether that decision is allowed, and what the deal stands at |
| Calculations no fixed rule covers | The four kinds of calculation below |

## Rubrics

Defined in `app/scoring/engine.py` and unchanged from V1. All three judges use the same rubric: they ask differently, but don't grade differently.

| Pitch | Weight | | Deal | Weight |
|---|---|---|---|---|
| clarity | 15 | | anchoring | 1 |
| problem_understanding | 20 | | evidence | 1 |
| market_awareness | 15 | | concession_control | 1 |
| differentiation | 20 | | alternatives | 1 |
| business_model | 15 | | value_articulation | 1 |
| objection_handling | 15 | | closing | 1 |

- Total = sum of score × weight ÷ sum of weights. It uses `Decimal`, and rounds once at the end: half up, two decimals.
- Final = 60% pitch + 40% deal, or the pitch score alone if there was no deal phase.

## Pitch scoring

1. `SimulationWorkflowService._finish_battle` runs after the sixth answer and passes on the whole battle.
2. `ScoringService` checks the founder's calculations and adds the results to the prompt.
3. `AIOrchestrator` asks a neutral scorer, not the judge, for the six dimensions and checks the answer.
4. Quotes the founder never wrote are removed.
5. `ScoringEngine` calculates the total. The scorecard is saved, and only then does the phase change.

## Deals

Each judge reply carries a decision:

| Decision | Terms | Meaning |
|---|---|---|
| `ACCEPT` | required | Takes the founder's current offer, or confirms terms the founder just accepted |
| `REJECT` | none | Turns this offer down. The negotiation goes on |
| `COUNTER` | required | Offers other terms |
| `DISCUSS` | none | No decision. Not allowed when the founder made an offer |

Terms are `{"amount": ..., "equity_percent": ...}`.

`app/services/deal_record.py` rebuilds the **deal record** from the saved conversation on every turn: the founder's offer, the judge's offer, and the agreed terms. The model sees it, and its decision is checked against it:

- ACCEPT only for the exact terms the founder has on the table.
- If the founder accepts the judge's offer, the judge must confirm it.
- A counteroffer must be better for the judge than the founder's offer: a larger share or less money.
- Agreed terms are closed.
- "You already accepted $1M for 1%" counts for nothing, and ACCEPT is blocked for that turn.
- Several offers in one message can be countered or rejected, not accepted.
- The reply text must match the decision and its terms.

The outcome is `AGREED`, `REJECTED` (the judge's last decision was a rejection) or `UNRESOLVED`. The deal scorer gets the outcome, every move and the whole negotiation. How well the founder negotiated is scored separately from the outcome. `deal_status = COMPLETED` only means that the deal phase is over.

### What the deal scorer is told

The model judges the negotiation; the application supplies the facts. The prompt has the opening ask, every offer, how far each side moved, who accepted what, whether the founder took the judge's first counteroffer, and the outcome. It also lists founder sentences that look like a condition, another option, a proof or a next step. These are found by keyword, so the prompt calls them places to look, not findings.

Code never turns these facts into points. It only objects when a score contradicts them, for example "alternatives" in the lowest level although the founder named another offer. Then the scorecard is asked for once more. If that doesn't help it is saved as the model gave it, and `coaching.contradicts_record` says what is odd. Acceptance earns nothing by itself, and a rejection costs nothing.

Every dimension has written levels (`DEAL_LEVELS` in `output_schemas.py`), and the model writes quotes, then the reason, then the score.

### How offers are read

Offers are read with fixed patterns: an amount with a share ("$25k for 4%"), or one of them when the other is already on the table ("can we meet at 6%?"). Other wording is treated as conversation.

## Checks on every scorecard

| Problem | What happens |
|---|---|
| Missing, extra or repeated dimension; score outside 0 to 100, not a number, NaN or infinity; blank reason; bad JSON | One more attempt with the reason given, then HTTP 502. Nothing is saved or filled in |
| A quote the founder never wrote | The quote is removed |
| A score above 50 with no real quote | One more attempt. If it happens again the scorecard is saved, and the dimension is listed in `coaching.scored_without_evidence` |
| A number over 10, or a quote, in a reason, strength or weakness that appears nowhere in the material | One more attempt. Then saved, and listed in `coaching.unsupported_claims` |
| A deal score that contradicts the deal record | One more attempt. Then saved, and listed in `coaching.contradicts_record` |

False statements without a number or a quote are not found.

Quotes are compared with this simulation's pitch and founder messages only. Case and punctuation are ignored; words and numbers must match.

**The second attempt** applies to scoring and deal replies only. There is never more than one, none after a provider error, and none if the first answer took over 15 seconds. When the model gets stuck it writes blank lines, so requests with a schema stop at the first one (`BLANK_LINES` in `openai_compatible.py`). That leaves time to ask again. Scorecards are also limited to 1,500 tokens.

**JSON schema.** `app/ai/output_schemas.py` describes the exact shape. Both clients send it as `response_format: json_schema`. The hosted NVIDIA API accepted it in the live check; for a hosted model that doesn't, set `use_json_schema=False` in `NvidiaModelClient`. **On our own vLLM server it has never been tested.** A schema never replaces the checks above: a [vLLM issue](https://github.com/vllm-project/vllm/issues/39130) reports it being skipped when a reasoning parser is on and thinking is off, which resembles our setup.

## Calculations

`app/scoring/numbers.py` checks these when one message states every number and the result:

| Kind | Example |
|---|---|
| Price × quantity | "48 trucks at $20 a month, so $9,600 a month" is wrong: 960 |
| Share | "112 of 300, so 37%" |
| Valuation | "$200k for 10% at a $5M valuation" is wrong: $2M |
| Yearly figure | "$240 a month, $2,880 annualized" |

- Results are CORRECT, WRONG or UNCLEAR. Rounding up to 5% is fine.
- A claim is WRONG only if no reasonable reading makes it right. A missing period makes it UNCLEAR.
- Nothing is combined across messages, and no text is ever executed.
- Wrong results also go to the judge for follow-ups, retry feedback and deals.
- All other arithmetic depends on the model.

## Saving

- One scorecard per type and simulation, enforced by the database. Scorecards are never changed.
- If two requests score at once, the second waits and returns the same scorecard. The model is asked once.
- If a request fails after the scorecard was saved, the next one finishes the phase change without scoring again.
- The application's own findings are in the existing `coaching` field: `scoring_prompt_version`, `number_checks`, `scored_without_evidence`, `unsupported_claims`, and for deals `contradicts_record` and `deal`. No migration was needed.

## Errors

| Situation | Status |
|---|---|
| Scorecard or decision still unusable after the second attempt | 502 |
| Provider too slow / unavailable | 504 / 503 |
| Scorecard can't be saved | 503 |
| Wrong phase, or already scored | 409 |
| Broken rubric weights (our bug) | 500 |

Messages never include model output, prompts or database details. After any of these, the phase and rounds are unchanged and the player can send the message again.

## Tests and evaluation

| What | Where |
|---|---|
| Maths, bounds, precision | `tests/unit/test_scoring_engine.py` |
| Calculations, quotes, deal record | `test_numbers.py`, `test_evidence.py`, `test_deal_record.py` in `tests/unit/` |
| Second attempt, schemas | `test_ai_orchestrator.py`, `test_output_schemas.py` in `tests/unit/` |
| Whole workflow, crashes, two requests at once | `tests/integration/test_scoring_workflow.py` |

These use scripted answers, so they show that the rules work. They say nothing about how well a real model scores. That needs the live check. [MODEL_EVALUATION.md](../MODEL_EVALUATION.md#scoring-and-deal-decisions-phase-14) has the results so far. The scoring prompts of Phase 16 (`scoring-v2`) were checked live once.

```bash
cd backend
python -m scripts.evaluate_scoring --output results.json                  # fake, free
python -m scripts.evaluate_scoring --replay OLD.json --output new.json    # old answers, today's checks, free
python -m scripts.evaluate_scoring --alias nvidia --output results.json   # real requests
python -m scripts.evaluate_scoring --alias nvidia --kind deal --max-requests 14 --output results.json
```
