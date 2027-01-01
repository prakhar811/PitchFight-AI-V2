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

## Scoring after the prompt rewrite (Phase 16)

Measured on 2027-01-01 on NVIDIA's hosted Nemotron with invented startups: 61 requests (43 scoring cases with 5 second attempts, 13 battle questions), 120,000 tokens in and 22,000 out. No request failed. Raw answers: `inference/results/scoring-nvidia-phase16.json` and `orchestrator-nvidia-phase16.json`. Our own GPU was not used.

**Deal scores now separate good from bad negotiating. Pitch scores became less repeatable, and the judge still can't handle a fair offer.**

The targets were set before the run:

| Measure | Phase 14, after its fixes* | Target | Phase 16 | |
|---|---|---|---|---|
| Usable deal scorecards | 8/8 | 17/18 | 18/18 | met |
| Better negotiation scores higher | 4/4 pairs, closest 7 points | all pairs, averages 15 apart | 26/26 pairs, closest strong and weak 40 points | met |
| Largest difference between repeats of one deal | 11.7 | 8 | 11.7 (3 of 9 deals are over 8) | **missed** |
| Deal scorecards contradicting the deal record | 2/8 | 1/18 | 0/18 by the automatic check, **4/18 by reading** | met only by the check |
| Fair offer | rejected | accepted or countered | no valid reply in two attempts | **missed** |
| Questions that match their tag | 8/10 | 12/13 | 12/13 | met |
| Pitch ranking strong > average > weak | yes | yes | yes, closest 3 points | met |

*The saved Phase 14 answers, put through today's checks. Questions: Phase 13.

| Negotiation | Phase 14, first run | After its fixes | Phase 16 |
|---|---|---|---|
| Negotiated well, agreed | 23.33, one cut off | 28.33, 40.00 | 65.83, 60.83 |
| Negotiated well, rejected | 30.83, 28.33 | 30.83, 28.33 | 53.33, 64.17 |
| Argued badly, unresolved | 12.50, 12.50 | 10.83, 10.83 | 10.00, 21.67 |
| Gave in at once, agreed | 23.33, 23.33 | 26.67, 18.33 | 6.67, 8.33 |
| One number, small step, agreed | | | 30.00, 36.67 |
| Big claims, no facts, unresolved | | | 22.50, 15.00 |
| Held out: traded terms, unresolved | | | 61.67, 62.33 |
| Held out: held firm politely, rejected | | | 33.33, 40.00 |
| Held out: took the first counter, agreed | | | 17.50, 8.33 |

| Pitch | Phase 14 | Phase 16 |
|---|---|---|
| Strong | 47.75, 45.75, 47.25 | 66.00, 62.75, 62.00 |
| Average | 35.75, 34.00, 36.25 | **38.40, 59.00, 58.50** |
| Weak | 28.00, 29.00, 31.00 | **32.75, 17.75, 23.00** |
| Claims without proof | 33.25, one cut off | 29.25, 30.00 |
| Wrong arithmetic | 46.50, 34.50 | 53.25, 47.00 |
| Incomplete answers | 29.75, 29.00 | **0.00, 20.50** |

What reading the answers showed:

- **The outcome no longer decides the deal score.** A well-argued rejection scores about 59, an immediate yes about 8.
- **Pitch scores use more of the scale but repeat worse.** The same average pitch got 38 and 59. Three cases now differ by 15 to 21 points between repeats; in Phase 14 the same three differed by at most 3. Likely cause, not tested: deal dimensions have written levels and pitch dimensions don't.
- **Some reasons are still false**, in words the checks can't test. Deals: "held $25k for 4% throughout" when the founder had moved to 5%; "held the position through the judge's counter" when they accepted at once; and both repeats of the held-out trade got the founder's moves wrong. Pitches: at least 4 of 15, for example blaming a founder for not answering follow-up questions nobody asked.
- **"Not sure", "pass" and one good answer got 0 in every dimension once.** The good answer deserved something.
- **Fair offer.** Offered 10%, the judge countered with 6% and then 7.5% for the same money, both worse for itself. The code refused both, so the player would get a 502. The second reply also invented that students pay $375.
- **Other deal replies.** Two needed correcting once (6% offered, 6% "countered"; an agreed deal reopened) and were then right. One REJECT also named new terms in its text ("Counteroffer: $250,000 for 15%"), which the text check missed. One answered the founder's question by asking it back.
- **Calculations.** Both wrong ones were caught both times, and the feedback says to fix them. No scorecard contained an unknown number.
- **Quotes.** 67 of 79 quotes in deal scorecards were the founder's own words, and 86 of 86 in pitches. The other 12, such as "ACCEPTED_JUDGE_OFFER", were removed.
- **Questions.** All ten tags seen before and all three held out were kept. One "Latency" question asks about data lost without signal. One question was an instruction without a question mark.
- **Recovery.** 4 of 5 second attempts worked, including 2 of 2 scorecards, the first time this was seen live. No scorecard got stuck (4 of 35 in Phase 14), so recovery from a stuck one is still unseen.

| Median (slowest) in seconds, second attempts included | Phase 14, first run | Phase 16 |
|---|---|---|
| Pitch scorecard | 7.6 (22.6) | 7.5 (14.5) |
| Deal scorecard | 8.1 (23.3) | 9.3 (27.3) |
| Deal reply | 2.3 (4.2) | 1.9 (15.8) |
| Battle question | 1.8 (2.2), Phase 13 | 1.8 (5.0) |

Two or three repeats show large problems, not small ones. Who negotiated well was decided by the author of the cases.

Why deal scores were weak, from reading the saved prompts and answers:

1. **The scorer played the judge.** It got the persona, the difficulty and "challenge unsupported claims", and marked founders down for not proving things in a chat.
2. **It had to work out the negotiation by itself**, and got it wrong: who moved, by how much, whether a condition was attached.
3. **The scale had no levels**, so most scores fell between 10 and 45 whatever happened.
4. **The score came before the reason**, which then defended a number already written.
5. **The old cases couldn't show improvement**: four conversations, twice each.

The evaluation has 9 negotiations (3 held out: never used while writing these prompts; now that they have been read, a later prompt needs new ones), 10 decisions and 15 pitch scorecards, plus 3 held-out battle questions. Every saved answer carries its case ID, prompt version, model and settings. Code measures order, spread, real quotes and contradictions. Whether a reason is *fair* still has to be read by a person.

Attack tags: today's word check on the saved Phase 13 questions finds 4 of 10 on topic before those fixes and 8 of 10 after, the same as reading them.

### Old and new pipeline compared (Phase 16.2)

Measured on 2027-01-01 on NVIDIA's hosted API with invented startups: 198 of 200 approved requests, no quota or billing errors. Raw answers: `inference/results/scoring-a-heldout.json`, `scoring-a-missing-case.json`, `scoring-b-heldout.json`, `scoring-b-benchmark.json` and `scoring-c-heldout.json`.

**The best configuration is Qwen4 with the new pipeline, and it still misses two targets. `GROUNDED_AI` stays off.** With Nemotron, the new pipeline repeats deal scores better and never fails to answer, but it makes more false statements than the old one.

| | A: Nemotron, old | B: Nemotron, new | C: Qwen4, new |
|---|---|---|---|
| Requests (46 cases each) | 54 | 50 | 47 |
| Usable scorecards | 30/30 | 30/30 | 30/30 |
| Needed a second attempt, deal scorecards | 5/15 | 0/15 | 0/15 |
| Largest pitch difference between repeats | 10.0 | 11.0 | **6.8** |
| Largest deal difference between repeats | 15.8 | 6.7 | **3.3** |
| Strong above weak | every pair | every pair | every pair |
| Lowest strong minus highest weak, pitch / deal | 65 / 37 | 68 / 29 | 50 / 47 |
| Scorecards with a false statement, by reading | 10/30 | **20/30** | 7/30 |
| Agreement with the author's labels, pitch / deal | can't be measured | 79/90, 63/75 | 80/90, 75/75 |
| Deal replies usable | 15/16 | 16/16 | 16/16 |
| Deal replies, read blind, 0 to 2 | 0.62 | 0.81 | **1.81** |
| Weak founder above 40 points | 0 of 2 | 0 of 2 | **1 of 2** |
| Median seconds, pitch / deal / reply | 8.9 / 12.8 / 2.3 | 10.7 / 7.1 / 1.4 | 16.5 / 15.9 / 3.4 |
| Tokens, pitch / deal scorecard | 2,197 / 4,205 | 2,691 / 2,870 | 2,860 / 2,959 |

A stopped at its own limit of 53 requests, one case early. That case was sent separately.

Against the [targets set before the run](./research/AI_EVALUATION_RESEARCH.md#targets-set-before-the-run):

| # | Target | B | C |
|---|---|---|---|
| 1 | Calculations right | passed | passed |
| 2 | No invalid or invented agreement | **failed**: one deal was closed with the words "I'm not ready to accept yet" | passed |
| 3 | No false statements | **failed**, 20/30 | **failed**, 7/30 |
| 4 | 95% usable scorecards | passed, 63/63 | passed, 30/30 |
| 5 | Repeats within 8 points | **failed** for pitches (11.0), passed for deals (6.7) | passed |
| 6 | Strong above weak | passed | passed |
| 7 | 85% agreement with labels | **failed** for deals (84%), passed for pitches (88%) | passed (89%, 100%) |
| 8 | Deal replies sensible, fair offer accepted | **failed** by the reply above. The fair offer was accepted | passed on the held-out cases. The original fair offer was not tested |
| 9 | At most 10% written by the application | passed, 0 | passed, 0 |
| 10 | Worse than A in at most 25% of cases | **failed**, 3 of 8 | passed, 0 of 8 |
| 11 | Time | passed | **failed** for pitches (16.5 s, target 15) |
| 12 | Tokens at most 1.5 times Phase 16 | passed, 1.3 | passed, 1.4 |

The Phase 16 benchmark with Nemotron:

| | Phase 16 | B |
|---|---|---|
| Largest pitch / deal difference between repeats | 20.6 / 11.7 | 9.5 / 0.0 |
| Negotiations in the right order | 26/26 pairs | 24/26, two ties |
| Strong, middle, weak negotiations on average | 61, 35, 14 | 47, 27, 19 |
| Fair offer | no valid reply | accepted |
| "Claims without proof", "incomplete answers" | 30, 10 | **48, 44** |

What caused the failures:

- **The application said things that weren't true.** Nemotron often cites nothing for a check, and the application then wrote "Missing: a specific fact", although it had seen the figure itself. That explains 9 of B's 20. Most of the others are the same mistake with other checks.
- **Nemotron overlooks evidence,** and not the same evidence each time. That causes its pitch differences: 12 of 120 checks changed between repeats, against 3 of 120 for Qwen4.
- **Qwen4 is too generous.** It counted "I'd rather not say yet" as a direct answer.
- **The pitch form lifts weak founders.** A founder who answers nothing useful, but filled in the form well, gets 41 to 48 points. Without the points that rest on the form alone it would be about 19.

**Fixed after the run,** in code and with new tests: acceptances that refuse, figures the application knows but called missing, refusals counted as answers, prices ignored because of a wrong sum, and model sentences that contradict the level. The same saved answers, graded by the fixed code:

| | B | C |
|---|---|---|
| Agreement with labels, pitch / deal | 81/90, 64/75 | 87/90, 75/75 |
| Largest difference between repeats, pitch / deal | **11.7** / 3.3 | 3.8 / 3.3 |
| Negotiations in the right order, benchmark | 26/26 | not run |
| Weak founder above 40 points | benchmark cases still 48 and 44 | still 41 to 45 |

**This shows that the fixes work on known failures, not that quality improved.** The code was changed after reading these cases, so a fair test needs new ones.

**Correction (2027-01-02):** the 7 of 30 false scorecards of Qwen4 came from a loose reading and weren't listed. A strict second reading found 18 of 30. None held an invented figure or agreement. [Every finding, its cause and the fix](./research/FALSE_STATEMENTS.md).

What this comparison can't say:

- **Whether Qwen4 needs the new pipeline.** It was not tried with the old one here. The [final comparison](./research/FINAL_EVALUATION_RESULTS.md) did that later: the new pipeline is steadier, faster and fairer about who may negotiate, but makes more false statements (30 of 54 scorecards against 14).
- **Whether people agree.** The labels and all readings are by one author, who also built the pipeline. No independent person has reviewed them. Only the deal replies were read blind.
- **Much about rare errors.** There are 10 conversations and 8 deal situations.

### Planned check of JSON schemas on our own vLLM server

Needs its own approval, because it starts the paid GPU. One start, three requests, thinking off as in the app:

1. Ask for a short poem, with a schema that only allows `{"colour": "red" | "blue"}`. JSON means the schema is enforced. A poem means it is skipped.
2. The same without a schema. It must be a poem, otherwise the first request proves nothing.
3. One real pitch scorecard with its schema, to see that the full schema is accepted and how long compiling it takes.

If the schema is skipped, nothing breaks: the code checks still apply. The fix to try then is the server's reasoning-parser setting ([issue 39130](https://github.com/vllm-project/vllm/issues/39130)).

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
