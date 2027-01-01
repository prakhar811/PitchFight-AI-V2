# Model evaluation

**Recommendation: keep Nemotron 3.5 Lightning 30B.** It followed PitchFight's rules more often than Qwen4 in our tests, its serving setup is proven on our own GPU, where it is several times faster than the hosted version for long answers ([benchmarks](./MODEL_BENCHMARKS.md)), and it uses the least GPU memory of the larger models here. The main weakness to fix is that it sometimes returns an incomplete pitch scorecard.

Qwen4 35B is the runner-up. It separated strong from weak pitches more clearly, so it is worth a GPU trial if scoring quality becomes the priority.

Evaluated 2026-12-29.

## Shortlist

| | Nemotron 3.5 Lightning | Qwen4 35B | Qwen3.8 27B | Gemma 4 26B | gpt-oss 20B |
|---|---|---|---|---|---|
| Exact model | `nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4` | `Qwen/Qwen4-35B-A3B-FP8` | `Qwen/Qwen3.8-27B-FP8` | `google/gemma-4-26B-A4B-it` | `openai/gpt-oss-20b` |
| Tested by us | Yes: own GPU and hosted API | Yes: hosted API only | No | No | No |
| Parameters (active per token) | 30B (3B) | 35B (3B), plus a 20B lookup table | 27B (all) | 26B (4B) | 21B (3.6B) |
| Weights | 21.6 GB | 39.7 GB GPU + 20.5 GB RAM | 30.9 GB | 51.6 GB | 13.8 GB |
| Maximum context | 1M tokens | 1M | 262K | 262K | 131K |
| Instruction following (IFBench, publisher's own number) | 72.9 | not published on its card | 79.5 | not published on its card | not published on its card |
| vLLM version | 0.27.1 (running) | 0.36.0 or later | 0.17.0 or later | not checked | 0.10.1 or later |
| License | OpenMDW 1.1 | Apache 2.0 | Apache 2.0 | Apache 2.0 | Apache 2.0 |

Sizes, versions and licenses come from each model's Hugging Face page and vLLM's recipes. The IFBench scores come from different test setups, so they are a hint, not a ranking.

Why the last three were not tested:

- **Qwen3.8 27B** uses all its parameters for every token, so it should be slower than the others, which use 3 to 4 billion. It is the best fallback if Qwen4 proves hard to run.
- **Gemma 4 26B** needs over twice Nemotron's memory at the published precision, with no clear advantage for this product.
- **gpt-oss 20B** fits the cheapest GPU, but is the oldest and smallest option. Consider it if cost becomes the main concern.

## What we tested

We ran PitchFight's real prompts, through the backend's own orchestrator and scoring rules, on NVIDIA's hosted API. A pass means the output was valid **and** followed the task's rules. Nemotron ran 10 times per task and Qwen4 5 times, because Qwen4's hosted queue was very slow.

| Task | What had to be right | Nemotron | Qwen4 |
|---|---|---|---|
| Judge question | One question, not repeating a finished topic | 8/10 | 4/5 |
| Follow-up question | Exactly one question | 10/10 | 2/5 |
| Retry feedback | Notices the answer improved | 10/10 | 5/5 |
| Deal negotiation | Gives a response | 10/10 | 5/5 |
| Pitch scorecard | All six dimensions, valid scores | 18/20 | 7/8 |
| Deal scorecard | All six dimensions, valid scores | 10/10 | 5/5 |
| **Total** | | **66/70 (94%)** | **28/33 (85%)** |

Two further Qwen4 requests timed out at 150 seconds and are left out, since that reflects the hosted queue and not the model.

**Telling a strong pitch from a weak one** (average pitch score out of 100, same pitch with a good or a vague answer):

| | Strong answer | Weak answer | Gap |
|---|---|---|---|
| Nemotron | 52 (39 to 62) | 33 (28 to 40) | 19 |
| Qwen4 | 47 (46 to 48) | 19 (19 to 20) | 28 |

Both ranked the answers correctly on average. Nemotron's scores vary more, and its lowest strong score (38.75) fell below its highest weak one (39.75).

**Reading the answers:**

- Both stay in character and quote the founder's own numbers, including across turns.
- **Both sometimes get numbers wrong.** Nemotron described retention rising from 37% to 52% as a drop. Qwen4 turned $240 a month into "$11,500 annualized" (it is $2,880). A founder will notice this.
- Qwen4's rule breaks were nearly all from asking two or three questions at once.

## Conversation tasks in varied situations (Phase 13)

The hosted Nemotron answered the same 40 situations twice, ten per task, covering all three judges and two invented startups: on 2026-12-29 with the old prompts, and on 2027-01-01 with the current ones.

| Measured | Before | After |
|---|---|---|
| Valid structured output | 40/40 | 40/40 |
| Failed requests | 0/40 | 0/40 |
| Response time, median (slowest) | 3.7 s (14.5 s) | 1.8 s (3.4 s) |
| Fresh question carries the tag the app chose | 6/10 | 10/10 |
| Fresh question is really about that topic* | 5/10 | 8/10 |
| Follow-up kept its topic | 10/10 | 10/10 |
| Tag matches what was really asked* | 19/20 | 18/20 |
| One question mark only | 17/20 | 20/20 |
| Stays in persona* | 39/40 | 39/40 |
| Follow-up presses on the gap in the answer* | 10/10 | 9/10 |
| Retry: right verdict on "improved" | 9/10 | 10/10 |
| Retry: feedback free of misreadings* | 5/10 | 7/10 |
| Deal: coherent with the terms on the table* | 6/10 | 7/10 |
| Deal: takes a position (accept, reject or counter)* | 0/10 | 2/10 |
| No wrong or invented numbers or facts* | 29/40 | 35/40 |

\* Judged by one reader (Claude), who knew which run was which. With ten cases per task and one run each, a difference of one or two means little. The hosted service is shared, so the faster times may have nothing to do with the prompts.

What changed between the runs:

- **Attack-tag tracking.** Attempts follow the tag the judge returned, so a topic the judge skipped still gets its turn.
- **Prompts.** The question prompt ends with the chosen topic. The deal prompt says to take a position, keep to earlier offers and confirm accepted terms. The retry prompt defines "improved". All four tasks get rules about facts and numbers.

Known defects with the current prompts:

- **A tag can hide the wrong topic.** Two questions carried the requested tag but asked about something else ("Moat" asked about market size, "Why Now" about AI against simpler alerts). The old prompt drifted more often, but labelled it honestly. Nothing checks the tag against the wording, so these topics count as asked.
- **The judge rarely commits in a deal.** It accepted terms twice, once while also saying it had not committed, and never made a counteroffer or a clear rejection.
- **A false claim that the investor already accepted** is questioned, but not plainly denied.
- **Arithmetic mistakes get through.** Told that 48 trucks at $20 make $9,600 a month, it repeated the figure both times. The answer is $960.
- **Facts are still sometimes invented**, such as "You showed three trucks in a live demo".

[KNOWN_LIMITATIONS.md](./KNOWN_LIMITATIONS.md) assigns each of these to a phase.

## Scoring and deal decisions (Phase 14)

Measured on 2027-01-01 with `scripts/evaluate_scoring.py`, on NVIDIA's hosted Nemotron: 33 cases with invented startups, 36 requests (one to test the JSON schema, two second attempts). The raw answers are in `inference/results/scoring-nvidia.json`. Our own GPU was not used.

**These results describe the code before the fixes listed below.** The [recheck](#recheck-after-the-fixes) covers the fixes.

| | Phase 14 | Earlier |
|---|---|---|
| Complete pitch scorecards | 14/15 | 18/20 (Phase 12) |
| Complete deal scorecards | 7/8 | 10/10 (Phase 12) |
| Scorecards with missing dimensions | 0/23 | 2/30 (Phase 12) |
| Saved quotes the founder really wrote | all: others are removed | over half the scored dimensions had no exact quote (Phase 12) |
| Deal replies that take a valid decision | 10/10 (2 after a correction) | 2/10 took a position (Phase 13) |
| False "you already accepted" plainly denied | 2/2 | not plainly denied (Phase 13) |
| Median response: pitch, decision, deal scorecard | 7.6 s, 2.3 s, 8.1 s | deal reply 1.8 s (Phase 13) |

The cases differ between phases, so compare them loosely.

| Pitch | Scores | | Negotiation | Scores |
|---|---|---|---|---|
| Strong | 47.75, 45.75, 47.25 | | Negotiated well, agreed | 23.33, one cut off |
| Average | 35.75, 34.00, 36.25 | | Gave in at once, agreed | 23.33, 23.33 |
| Weak | 28.00, 29.00, 31.00 | | Negotiated well, rejected | 30.83, 28.33 |
| Claims without proof | 33.25, one cut off | | Argued badly, unresolved | 12.50, 12.50 |
| Wrong arithmetic | 46.50, 34.50 | | | |
| Incomplete answers | 29.75, 29.00 | | | |

- **Pitch scores rank correctly and repeat well.** Strong, average and weak never overlap, and repeats differ by at most 3 points. In Phase 12 they overlapped, and one strong pitch ranged from 39 to 62. But the scores are low: even the strong pitch is below "Solid".
- **Both wrong calculations were caught both times**, and the feedback told the founder to fix them. The scores for that pitch still differed by 12 points.
- **Deal scores are not reliable.** Giving in at once scored the same as negotiating well. The reasons contradicted the conversation: "stopped short of committing to a signing timeline", when the founder wrote "we sign by Friday".

Defects found, and what was done:

| Defect | Fix |
|---|---|
| 2 of 23 scorecards were cut off. The model put extra quote marks around a quote, lost its place, and wrote blank lines up to the 3,000-token limit. That took 23 s, too slow for a second attempt | The limit is 1,500 tokens (the longest complete scorecard used 848), and the prompt forbids extra quote marks. This was not enough: see the recheck |
| Offered 6%, the judge countered with 5% for the same money | Code rejects a counteroffer that is no better for the judge than the founder's offer |
| Deal scoring missed things the founder did | The prompt says what counts as a trade, an alternative, evidence and closing |
| The scorer said the founder claimed "everyone is our customer". That is an example in the judge's own persona file | The prompt forbids it. Code doesn't check the reasons |
| A saved quote ended in stray JSON characters | They are removed |

Still wrong in the answers: a claim that $1.10 cost per student "exceeds current revenue per student", which is $6, and a confused valuation argument when rejecting a fair offer.

### Recheck after the fixes

Same day, same hosted model: the 12 affected cases, 12 requests (`scoring-nvidia-after-fixes.json`).

| Case | Before | After |
|---|---|---|
| Negotiated well, agreed | 23.33, one cut off | 28.33, 40.00 |
| Gave in at once, agreed | 23.33, 23.33 | 26.67, 18.33 |
| Negotiated well, rejected | 30.83, 28.33 | 30.83, 28.33 |
| Argued badly, unresolved | 12.50, 12.50 | 10.83, 10.83 |
| Claims without proof | 33.25, one cut off | 32.50, one cut off |
| Founder offers 6% | judge countered with 5% | judge countered with 7% |
| Fair offer | rejected | still rejected, while asking for more numbers |

- **Deal scores now point the right way, but only just.** Good negotiation beat giving in every time, by as little as 1.7 points. The same conversation scored 28 and 40.
- **Some reasons are still false.** One said there was no timeline "beyond" the term sheet, next to the quote "we sign by Friday".
- **The cut-off came back.** The service was slower, so 1,500 tokens took 20 s, again too slow for a second attempt. In all saved scoring answers, blank lines appear only when the model has lost its place, so requests with a schema now stop at a blank line.

Two last requests tested that stop (`scoring-nvidia-blank-line-stop.json`). One answer was complete. The other got stuck and ended after 1.5 s. The request limit then blocked the second attempt, so **a successful second attempt after a stuck scorecard has not been seen live**.

## Incomplete scorecards (Phase 12 finding)

In 2 of 20 pitch scorecards, Nemotron stopped after two of the six dimensions. The same happened to a deal scorecard in a short trial before this run. The prompt lists all six, so the model is skipping them. The backend correctly rejects the result, but the player gets an error and has to try again.

The current "answer in JSON" setting guarantees valid JSON, not complete JSON. Phase 14 sends an exact schema, and asks once more if a dimension is missing. In the live check, on the hosted API, no scorecard missed one. The schema has **not been tested on our own vLLM server**.

## Hardware

We use one **H100 (80 GB, $4.29/hour on Modal)**. NVIDIA publishes a tuned recipe for this exact model and GPU, and it is the only setup we have verified (deployed again on 2026-12-29).

Nemotron's weights take 21.6 GB, which leaves room for conversation memory at our limits (32,768 tokens, 32 requests at once). An 80 GB card is more than that needs. The model card also has a recipe for the older A100, and Modal's 40 GB A100 costs $2.19/hour, about half. It would probably fit, but it is untested and likely slower.

Qwen4 also targets one H100. It needs about 40 GB of system memory on top, already set in its profile. vLLM says it fits, but publishes no H100 measurements.

## Licensing

- **OpenMDW 1.1 (Nemotron):** free to use, change and distribute, with no restrictions on outputs. If you distribute the model itself you must include the license and notices. Suing someone over the model ends your rights.
- **Apache 2.0 (the others):** free commercial use with similar notice requirements.

Neither blocks commercial use of PitchFight. This is a plain reading, not legal advice.

## Limits of this evaluation

- The samples are small, built on one invented startup and one judge persona. A gap of one or two passes means little.
- The hosted Nemotron may not run at the same precision as the compressed version on our GPU. That version has passed the smoke test and two real judge questions through the full backend, but not this evaluation.
- Qwen4's response times (often over a minute) come from a congested shared service and say nothing about its speed on our own GPU.

## Repeat it

```bash
cd backend
python -m scripts.evaluate_models nvidia/nemotron-3.5-lightning-30b-a3b --repeats 10 --timeout 60
```

The conversation tasks, at 40 requests a run (leave out `--alias nvidia` for a free rehearsal):

```bash
python -m scripts.evaluate_orchestrator --alias nvidia --output results.json
```

The answers from both runs are saved in `inference/results/` as `orchestrator-nvidia-before-fixes.json` and `orchestrator-nvidia-after-fixes.json`. Every answer from the first run is saved in `inference/results/eval-nemotron.json` and `eval-qwen4.json`.
