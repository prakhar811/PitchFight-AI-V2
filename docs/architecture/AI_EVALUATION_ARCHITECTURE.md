# AI evaluation architecture

How scorecards are made with `GROUNDED_AI=true`. The model finds evidence, and the application turns it into scores. Without the setting, [the Phase 16 pipeline](./SCORING_GUIDE.md) runs unchanged.

**Off by default, because it missed two of its targets in the [live comparison](../MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162).** It was improved since (Phase 16.3) and compared again on new cases, where it [missed two of 12 targets](../research/FINAL_EVALUATION_RESULTS.md): a quote often stands beside the wrong check. Reasons and research are in [AI evaluation research](../research/AI_EVALUATION_RESEARCH.md). Deals are played by the [negotiation engine](./NEGOTIATION_ENGINE_GUIDE.md).

## Old and new

| | Phase 16 | `GROUNDED_AI` |
|---|---|---|
| The model returns | A score from 0 to 100, a reason and quotes per dimension | Sentence numbers per check, and advice |
| The score comes from | The model | The number of checks met |
| Quotes | Copied by the model, then checked | Looked up by number, so always real |
| What the founder did or didn't do | Written by the model | Stated by the application, with quotes |
| Requests per scorecard | 1, or 2 if something is wrong | The same |

## From conversation to score

```
pitch form + saved conversation
  -> ledger       numbered sentences, each with its source and status
  -> model        for each check: which sentences show it?
  -> grade()      refuses citations that don't fit, counts the checks
  -> engine       points x weights, as before
  -> scorecard    score, reason, quotes, sources, what is missing
```

### 1. The ledger (`app/scoring/ledger.py`)

| ID | Is |
|---|---|
| `P2.1` | The first sentence of a pitch form field |
| `A3.2` | The second sentence of the founder's third answer |
| `J3` | The judge's third message. It can't be cited as proof |

Each ID leads back to the saved event. The startup's name is shown but has no ID, because a name proves nothing.

Code sets a status where it can:

| Status | Meaning |
|---|---|
| `SUPPORTED` | A calculation that is right |
| `CONTRADICTED` | A calculation that is wrong. Proves no figure, but can still name a price or answer a question |
| `AMBIGUOUS` | Can't be checked, or the same figure was given twice with different values |
| `UNSUPPORTED` | A boast, a commonplace, praise, or words that avoid the question ("I'd rather not say") |
| `STATED` | A figure the founder gave. **Nobody has verified it** |

A changed figure may be a correction, so it is pointed out and costs nothing by itself.

Offers, agreements and their order come from the existing `DealRecord`. There is no second record of the deal.

### 2. The checklist (`app/ai/checklists.py`)

The dimensions and weights are the same as before. Each dimension has four checks that can be seen in the text, such as "states a price". The model lists the sentences that show it, or `[]`. Some checks are `decided` by the application and never asked, such as whether the figures add up or whether the founder gave in at once. Prices, customer numbers, facts and what the judge would get are also looked for by code, so they count even if the model overlooks them.

### 3. Grading (`app/scoring/checklist.py`)

A citation counts only if the sentence is the founder's and fits the check. A price needs an amount, a fact needs a figure other than the offer, and "answered the judge" needs an answer, not the form.

| Checks met | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| Pitch points | 15 | 40 | 60 | 78 | 93 |
| Deal points | 10 | 30 | 50 | 70 | 90 |

The points are the middles of the score bands the rubric already used. They are a choice, not a measurement. Totals, rounding and the 60/40 final score are unchanged.

**The application states facts, and the model advises.** The reason is "Shown: …", "Not found: …" and "Not counted: …, because …", without any words of the model. A strength is the check and the founder's quote, plus the model's comment on why it matters. A weakness is the check that wasn't found, plus what to do next time. Feedback is the model's advice. Sentences of the model that say what happened, or contain an unknown number, are deleted ([why](../research/FALSE_STATEMENTS.md)).

### Who may negotiate

After a pitch, the score of 40 is no longer enough: the conversation must hold direct answers, and facts if there are few of them. The rule is in `app/scoring/eligibility.py`, and the comparison with other rules in [Who may negotiate](../research/DEAL_ELIGIBILITY.md).

### 4. When the model is asked again

Once at most, and only if the answer

- is incomplete or not valid JSON,
- cites only sentences that don't exist or aren't the founder's, or
- misses something the deal record clearly shows, such as a condition attached to an offer.

A citation that merely doesn't fit is dropped without asking again. If the second answer is still incomplete, the player gets the same 502 as before and can retry.

## What is saved

`rubric_version` is `pitch_rubric-v3` or `deal_rubric-v3`, and `coaching.scoring_prompt_version` is `checklist-v3`. Each dimension also has `level`, `refs` and `missing`. `coaching` has `sources`, `claims`, the refused citations and, for pitches, `deal_eligibility`. No migration is needed, and old scorecards read as before.

**Don't compare scores of different versions.** The same performance gets different numbers.

## Settings

| Setting | Default | Does |
|---|---|---|
| `GROUNDED_AI` | `false` | Turns on this pipeline and the negotiation engine |
| `MODEL_EVALUATOR_NAME` | empty | A second model on NVIDIA's API, available as the alias `evaluator` |
| `MODEL_TASK_ALIASES` | `{}` | Which alias does which task, such as `{"PITCH_CHECKLIST": "evaluator"}` |

Choosing a model is the router's job. The scoring and deal code doesn't know which one answers.

To go back, set `GROUNDED_AI=false` and restart. Simulations in progress continue: both pipelines use the same saved events.

## Decisions

| Decision | Because | Price |
|---|---|---|
| The model never gives a number | That is where most of the variation came from | Only five levels per dimension |
| Citations by number instead of copied quotes | A quote can't be invented | A long sentence counts as one piece of evidence |
| One request for the whole checklist | Same cost as before | One bad answer affects the whole card |
| Old pipeline stays | Needed for comparison and as a way back | Two paths to maintain until one is chosen |
| No second model as reviewer | No evidence yet that it pays off | The model can still misjudge what a sentence shows |

Remove the losing pipeline once the comparison has been decided.

## Known limits

- The model can still cite a real sentence that fits the form of a check but not its meaning.
- Checks reward saying a thing, not how good it is. A complete pitch form alone is still worth up to 48 points. It no longer opens the deal phase.
- "Not found" can still be wrong if the model overlooks something that code can't see.
- Average negotiations get about 30 points and weak ones 13 to 20.
- Sentence splitting, boasts and repeated figures are found with English patterns.
- Scores are not calibrated against people.

## Tests

| What | Where (`backend/tests/`) |
|---|---|
| Ledger, citations, points | `unit/test_checklist.py` |
| Good and bad performances separate | `unit/test_rubric_separation.py` |
| Who may negotiate | `unit/test_eligibility.py` |
| The final comparison and the review sheet | `unit/test_final_comparison.py` |
| Whole simulations, retries, errors | `integration/test_grounded_workflow.py` |

`scripts/run_e2e_backend.py` works with the setting on, so the browser tests can run in both modes.
