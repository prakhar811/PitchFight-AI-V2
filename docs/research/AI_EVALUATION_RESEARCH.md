# AI evaluation research

Why scores and deals were unreliable, what published research suggests, what we built from it, and how we will find out whether it works.

**Status: compared live on 2027-01-01. The new pipeline with Qwen4 did best but missed two targets, so it stays off by default (`GROUNDED_AI=false`).** [Results](../MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162). A [second comparison](./FINAL_EVALUATION_RESULTS.md) on 2027-01-02 ended the same way. Whenever this document says something works, it says who showed it: a paper, or our own test.

The design itself is in [AI evaluation architecture](../architecture/AI_EVALUATION_ARCHITECTURE.md) and [Negotiation engine](../architecture/NEGOTIATION_ENGINE_GUIDE.md).

## What was wrong

Measured in Phase 16 on NVIDIA's hosted Nemotron 3.5 Lightning ([results](../MODEL_EVALUATION.md#scoring-after-the-prompt-rewrite-phase-16)) and in the analysis of those saved answers afterwards.

| Problem | Evidence | Root cause |
|---|---|---|
| The same pitch scored 38 and 59 | In 29 of 44 repeated dimensions that cited the same quotes, the number still differed, by 8.6 points on average and 40 at most | The model picks the number. Nothing ties it to the evidence |
| All dimensions rise or fall together | An average pitch's total varied with a standard deviation of 11.8. Independent dimensions would give 5.7 | One overall impression colors every dimension |
| Identical requests give different answers | Seen at temperature 0 | The hosted service isn't deterministic, and we send no seed |
| False statements in reasons: 4 of 18 deal scorecards and at least 4 of 15 pitch scorecards | Found by reading | Free text. Code can check quotes and numbers, not descriptions |
| A fair offer ended in a 502 | The judge was offered 10% and asked for 6%, then 7.5% | The model had to work out good terms itself, and nothing told it which ones were sound |

Checked and ruled out: cut-off answers. Rounding scores to bands was also tested on the saved answers and barely helped: the largest pitch difference fell from 20.6 to 18.4 points.

Not proven: that reasoning mode or the Phase 16 prompt increased the differences.

## What the research says, and what we did with it

The figures were checked in the papers themselves. For CICERO only the abstract was available.

| Paper | What its authors found | What we took from it | What we left out |
|---|---|---|---|
| [LLM-Rubric](https://arxiv.org/abs/2501.00274) | Many rubric questions plus a small network trained on human judges predicted satisfaction on a 1 to 4 scale with an error below 0.5, twice as good as uncalibrated | Many small questions instead of one big score | The calibration. It needs human ratings, and we have none |
| [G-Eval](https://arxiv.org/abs/2303.16634) | Filling in a form helps. Averaging 20 samples gives finer scores | The model fills in a form | 20 samples per score: 20 times the cost |
| [FActScore](https://arxiv.org/abs/2305.14251) | Long text is judged better as single facts, each supported or not | Every sentence is numbered and has its own status | Checking against an outside source. Founders' claims about their own startup have none |
| [Judging LLM-as-a-Judge](https://arxiv.org/abs/2306.05685) | Judges prefer long answers and grade maths badly. A reference solution cut failures from 14 to 3 of 20 | Code does the maths and gives the result to the model. Test cases include long, empty answers | Pairwise comparison: one player has nobody to be compared with |
| [JudgeBench](https://arxiv.org/abs/2410.12784) | On hard pairs, strong models do only slightly better than guessing | No LLM grades our results. People read them | |
| [Prometheus 2](https://arxiv.org/abs/2405.01535) | An open model trained for judging can follow a custom rubric | Explicit written criteria | The model itself: one more model to host, without evidence yet that we need it |
| [CICERO](https://doi.org/10.1126/science.ade9097) | A language model guided by plans from a separate strategy module | Strategy and wording are separate | Learned planning. Simple rules are enough for a price and a share |
| [NegotiationArena](https://arxiv.org/abs/2402.05863) | Pretending to be desperate raised payoffs by 20%. Models negotiate irrationally | Pleading earns nothing, and every option has been checked | Model against model tournaments |

These results come from other tasks and models. They were reasons to try something, not proof that it works here.

## Alternatives considered

| Alternative | Decision | Why |
|---|---|---|
| Rewrite the prompts again | Rejected | Phase 16 did. Deals improved, but pitches repeated worse |
| Round or band the model's scores | Rejected | Barely helps, and hides the problem |
| Save and reuse earlier scores | Rejected | Would look consistent without being so |
| Average several runs | Rejected for now | Multiplies cost and wait, and repeats the same bias |
| A second model reviews every scorecard | Rejected for now | Doubles cost. JudgeBench gives little reason to trust the reviewer more |
| Code scores by keywords alone | Rejected | Can't tell a direct answer from an evasive one |
| Scripted negotiation | Rejected | Same game every time |
| Fine-tuning | Later | Needs human-rated examples first |
| **Model finds evidence, code scores. Code plans deals, model speaks** | **Chosen** | Aims at each root cause at no extra request |

## Model choice

One model for everything stays the default. Each task can be sent to another one through configuration, without code changes. In the [comparison](../MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162), Qwen4 judged and negotiated best, but slowly and too generously.

| Model | Role in the experiment | Licence | Notes |
|---|---|---|---|
| [Nemotron 3.5 Lightning 30B](https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b/modelcard) | Baseline | OpenMDW 1.1 | In use since Phase 12. Also fits our own GPU |
| [Qwen4 35B](https://build.nvidia.com/qwen/qwen4-35b-a3b/modelcard) | First alternative | Apache 2.0 | Similar size. Repeated itself better in Phase 12 but often took over a minute on the shared service |
| [Nemotron 3.5 Super VL 120B](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/modelcard) | Only if both miss the targets | OpenMDW 1.1 | Four times larger, so hosting it ourselves would cost more |
| [Nemotron 3.5 Decision 8B](https://build.nvidia.com/nvidia/nemotron-3.5-decision-8b/modelcard) | Not tested | See card | Has its own API and writes no explanations |

NVIDIA's free access is for trials, not production, and inputs may be logged. Use invented startups only.

## The experiment

Run on 2027-01-01 with 198 requests. This is the plan as written before the run. [Results](../MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162).

| Run | Model | Pipeline | Cases | Requests, at most |
|---|---|---|---|---|
| A | Nemotron Lightning | Phase 16 | Held out: 46 | 53 |
| B | Nemotron Lightning | New | Held out: 46 | 53 |
| C | Qwen4 35B | New | Held out: 46 | 53 |
| B, benchmark | Nemotron Lightning | New | Phase 16's 43 | What is left of 200 |
| D | Best of B and C | New, plus a second check | Decided after B and C | Needs its own approval |

- **Request limit:** 200 in total, approved on 2027-01-01. The cases need 181. The other 19 are for second attempts. The benchmark runs last. If fewer than 48 requests are left for it, the decisions "founder accepts", "accepts in words" and "question" are left out, because their answer is nearly given. Fixed before the run.
- **Benchmark:** the 43 requests of Phase 16. Its saved answers are the old pipeline's result, so that part of A isn't paid for twice.
- **Held out:** 46 requests. Five new pitches and five new negotiations, three times each, and eight deal decisions, twice each (`backend/scripts/heldout_cases.py`). Written before any live run of the new pipeline.
- **Same for all runs:** temperature 0 for scoring, no saved answers reused, three requests at a time. Deal replies differ by design: the old pipeline sends no temperature, the new one sends 0.6. Prompt versions, model, tokens, time and raw answers are saved with each run.
- **Reading:** deal replies of A, B and C are shuffled and read without knowing which run wrote them. Scorecards can't be read blind, because the new pipeline's "Shown: … Missing: …" gives it away.

The labels of the held-out cases are their author's opinion, **not independent human references**. Agreement with people can only be claimed after others have rated the same cases.

### Targets, set before the run

Written on 2027-01-01, before any live request with the new pipeline. They did not change after the results came in.

| # | Measure | Target for B (and C) | Why this number |
|---|---|---|---|
| 1 | Calculations of the supported kinds | 100% right | Plain arithmetic in code |
| 2 | Invalid states, or invented or changed agreements | 0 | One is enough to break trust |
| 3 | Severe false statements in scorecards, by reading | 0 | Phase 16 had at least 8 in 33 |
| 4 | Usable scorecards | at least 95% | Phase 16's target |
| 5 | Largest difference between repeats of one case | 8 points, pitch and deal | Phase 16's target |
| 6 | Strong cases score above weak ones | every pair | The least a score must do |
| 7 | Agreement with the author's labels | at least 85%, no check wrong in all repeats of two or more cases | In the MT-Bench paper, people agreed with each other 81% of the time |
| 8 | Deal replies that are usable and sensible | all, and the fair offer is accepted | Phase 16 failed here |
| 9 | Deal replies written by the application | at most 10% | They are correct but plain |
| 10 | Deal replies, blind: B worse than A | in at most 25% of cases | Some loss is chance. More is a regression |
| 11 | Median time per scorecard | at most 15 s for pitches, 19 s for deals | Twice Phase 16's 7.5 s and 9.3 s |
| 12 | Tokens per scorecard | at most 1.5 times Phase 16 | Limits the price of the change |

**What happens next.** If B meets all of them, `GROUNDED_AI` can become the default. If it misses some but beats A everywhere, the misses are reported and the decision is the owner's. If it is worse than A anywhere in 1 to 6, it stays off. A "0 found" in 63 scorecards still allows a true rate of up to about 5%.

### Run it

Real requests. Get approval first.

```bash
cd backend
# A
python -m scripts.evaluate_scoring --alias nvidia --held-out --max-requests 53 --output ../inference/results/scoring-a-heldout.json
# B
python -m scripts.evaluate_scoring --alias nvidia --grounded --held-out --max-requests 53 --output ../inference/results/scoring-b-heldout.json
python -m scripts.evaluate_scoring --alias nvidia --grounded --max-requests 50 --output ../inference/results/scoring-b-benchmark.json
# C
python -m scripts.evaluate_scoring --alias nvidia --grounded --held-out --model qwen/qwen4-35b-a3b --max-requests 53 --output ../inference/results/scoring-c-heldout.json
```

Leave out `--alias nvidia` for a free rehearsal with the fake model.

## Our own results so far

These need no live model. The [live results](../MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162) are separate.

| Test | Result |
|---|---|
| The new deal rules on all 21 deal replies saved from earlier live runs | Catch the two bad Phase 16 replies and one already caught in Phase 13. No good reply refused |
| 300 random negotiations of 7 rounds | Every option was valid, and the judge never paid more than its limit |
| Scores from evidence picked by hand, pitches | Strong 90.0, average 67.3, incomplete 51.7, weak 41.2 |
| Scores from evidence picked by hand, deals | Strong 46.7 to 70, middle 30, weak 16.7 to 26.7 |
| One check judged differently | Moves a total by at most about 5 points (pitch) or 3.3 (deal), so two such changes stay within target 5 |

The hand-picked scores show that the conversion can separate good from bad **if the model finds the right evidence**. In the experiment, Qwen4 mostly did and Nemotron often didn't.

## Next experiment

Phase 16.3 found out [why statements were false](./FALSE_STATEMENTS.md) and [who should be allowed to negotiate](./DEAL_ELIGIBILITY.md). The [final comparison](./FINAL_EVALUATION_RESULTS.md) of Qwen4 with the old and the new pipeline then missed two of 12 targets, so the new one stays off.

Next would be to check every citation against its check, and to fix two rules in our own code. That needs new cases again: those in `heldout_cases.py` and `heldout_cases_163.py` have been read and can't show improvement any more.

## Calibration and fine-tuning later

1. Collect simulations from people who agree to it, or write more invented ones.
2. Have at least two people mark each check, without seeing the model's answer. Measure how often they agree with each other first.
3. Use part of it to correct the points per level, and keep the rest for testing.
4. Consider fine-tuning only if a well-chosen model with corrected points still misses the targets.

Until step 3, scores are consistent opinions on a written rubric, not calibrated measurements.
