# Final comparison: Qwen4 with the old and the grounded scoring

**Status: prepared, not run. It needs the owner's approval.** Written on 2027-01-02, before any live request. The targets don't change afterwards.

Phase 16.2 compared Nemotron old, Nemotron new and Qwen4 new, so nobody knows whether Qwen4 or the architecture made the difference. This run changes only the architecture.

| | A | B |
|---|---|---|
| Model | `qwen/qwen4-35b-a3b` on NVIDIA's hosted API | the same |
| Scoring and deal replies | Phase 16 (`GROUNDED_AI=false`) | `checklist-v3`, `deal_policy` (`GROUNDED_AI=true`) |
| Deal phase | score of 40 | [new rule](./DEAL_ELIGIBILITY.md) |

## Cases

`backend/scripts/heldout_cases_163.py`: 9 pitches and 9 negotiations (3 strong, 3 average, 3 weak each) and 6 deal decisions. All startups are invented. No model has seen them, and no pitch answer repeats one from an earlier case.

The scoring rules were finished before the cases were written. Afterwards only wording changed: one label, and quotes from different answers now stand apart. The code is frozen as `code_sha256` **b99086dcffdeee61**, and every result file records its hash. If the two differ, the run doesn't count.

Limit: the author knew the code when writing the cases.

## Labels by a second person

`inference/review/phase-16-3/` has everything for a reviewer:

1. Read `conversations.md`. Cases are numbered and shuffled, without hints about their level.
2. Fill in `answers.csv`: 139 questions, answered with yes/no or strong/average/weak.
3. Only then open `author-labels.csv`.

```bash
cd backend
python -m scripts.review_sheet compare ../inference/review/phase-16-3/answers.csv
```

The reviewer should finish **before** the live run. Where they disagree with the author, their answer counts, and disagreements are reported. Without a reviewer, results can only be called "agreement with the author's labels".

### Freeze, written before the first request

The owner approved the run on 2027-01-02 and had the cases labelled by **ChatGPT, not by a person**. By the owner's account it didn't see the author's labels. So this is a second opinion from an AI model, and no human has reviewed the labels. That changes how they are used. The targets below stay as they are.

- ChatGPT agrees with the author on 18 of 18 levels, 9 of 9 deal-phase answers and 107 of 112 checks.
- The rule that the reviewer's answer wins was meant for a person. Instead, target 9 is reported against both sets separately and has to hold for **both**.
- The five disputed answers: four times whether naming target users in the form says which customers come first, and once whether a form says what the problem causes. For targets 1 and 2 the author's stricter reading counts.
- The checksums of labels, cases, targets and code are in `inference/review/phase-16-3/frozen.json`.

## Requests

| | Cases | Repeats | Per side | Both sides |
|---|---|---|---|---|
| Pitch scorecards | 9 | 3 | 27 | 54 |
| Deal scorecards | 9 | 3 | 27 | 54 |
| Deal decisions | 6 | 2 | 12 | 24 |
| **Total** | | | **66** | **132** |
| Second attempts, at most | | | | 18 |
| **Hard limit** | | | | **150** |

- **Cost:** $0 expected. The 198 requests of the last run on the same trial access caused no charge. About 400,000 tokens. The run stops at the first billing, quota or credentials error. No Modal GPU.
- **Duration:** about 15 minutes, up to 45 if the shared service is slow. Three requests at a time.
- **Order:** the sides take turns in three rounds (A B, B A, A B), so that a slow period hits both.

```bash
cd backend
python -m scripts.evaluate_scoring --alias nvidia --compare --model qwen/qwen4-35b-a3b --max-requests 150 --output ../inference/results/final.json
```

Without `--alias nvidia` it is a free rehearsal. That passed on 2027-01-02 with 132 requests to the fake model.

## Targets for B

Factual accuracy, by reading every scorecard of both sides:

| # | Measure | Target |
|---|---|---|
| 1 | Severe false statements: an invented or changed figure, offer or agreement, or denying one the founder gave | 0 |
| 2 | Scorecards with any other false statement | at most 5 of 54, and fewer than A |
| 3 | Invented or modified agreements in deal replies | 0 |

Scoring quality, measured by code:

| # | Measure | Target |
|---|---|---|
| 4 | Largest difference between repeats, pitch and deal | 8 points |
| 5 | Strong above weak | every pair |
| 6 | Lowest average case minus highest weak case, pitch and deal | more than 8 points |
| 7 | Usable scorecards | at least 95% (52 of 54) |
| 8 | Deal phase | no weak founder in, every strong one in, at least 8 of 9 average scorecards in |
| 9 | Agreement with the labels | at least 85% |
| 10 | Deal replies usable and sensible | 12 of 12 |
| 11 | Median time | 15 s per pitch scorecard, 19 s per deal scorecard |
| 12 | Automated tests | all pass |

Every false statement is written down with its scorecard, text and cause, so that the count can be checked.

## What happens next

- **All targets met, and B makes fewer false statements than A:** recommend `GROUNDED_AI=true`. The owner decides.
- **Only time (11) missed:** report it and leave the decision to the owner.
- **Anything else missed:** it stays off. Defects are fixed, and these cases count as used.
- **A as good as B:** the architecture isn't worth its complexity, and the simpler pipeline should stay, with Qwen4.

No false statement in 54 scorecards would still allow a true rate of up to about 5%.
