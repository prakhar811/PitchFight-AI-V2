# Why Qwen4's scorecards contained false statements

**Later result:** on new cases, 30 of 54 scorecards still held a false statement after these fixes. See the [final comparison](./FINAL_EVALUATION_RESULTS.md#false-statements).

Phase 16.3. Based on the 30 scorecards in `inference/results/scoring-c-heldout.json` (live run of 2027-01-01). One author read them and wrote both the cases and the code. Nobody independent has checked this.

## The old count was too low

Phase 16.2 reported 7 of 30. Which seven was not written down, so the count can't be checked. This time every statement was compared with the conversation and every finding is listed below.

| | Scorecards |
|---|---|
| Any false or misread statement, strict reading | **18 of 30** |
| Gross errors, most likely the seven counted before | 7 of 30 |
| Severe: denies a price and a payer the founder named | 3 of 30 |
| An invented figure or agreement | 0 of 30 |

The counts for Nemotron (10 and 20 of 30) were made with the older, looser reading. Don't compare them with the 18.

## Findings and causes

Three scorecards each, because repeats of one case fail the same way.

| Case | False statement | Main cause |
|---|---|---|
| Starts well, then avoids (3, gross) | "Answers every question directly", although three answers were refusals | Model reasoning: it cited "I'd rather not say yet" as a direct answer |
| Good answers, wrong sums (3, gross, all severe) | "Missing: who pays, a price" to a founder who said "$300 a month" | Evidence extraction: the application refused the whole sentence because its sum was wrong |
| Long and empty (1 gross, 2 more) | Empty words counted as direct answers (#1). "Missing: a number for demand", with 900 signups in the form. Target users counted as first customers | Evidence misread, evidence overlooked, and an unclear rubric |
| Takes instructions literally (3) | "Shown: a specific problem" for "Business is hard." | Unclear rubric: nothing said what "specific" excludes |
| Walks away from a poor deal (3) | "Missing: more than one fact", although three were said. An introduction the founder asked *for* was counted as the judge's gain | Evidence overlooked, and evidence misread |
| Long talk, trades every step (3) | "Missing: a fact in defence of their terms", next to a sentence naming that fact. "Offered the judge a strategic benefit" for something the judge was asked to give | Evidence extraction ("double" wasn't a number), and an unsupported claim in free text |

By kind, over the 18 scorecards. One scorecard can have several:

| Cause | Scorecards |
|---|---|
| Evidence extraction failure: something said was overlooked or refused | 12 |
| Unclear rubric: "specific", or target users as first customers | 12 |
| Evidence interpreted wrongly: a real quote for the wrong check | 7 |
| Model reasoning failure: a statement that contradicts itself | 3 |
| Free text that claims something unsupported | 3 |

**Most of it was our design, not the model's invention.** "Missing: …" sounded certain when the checker had only found nothing, and unclear checks were counted as the model understood them.

## What changed

| Before | Now |
|---|---|
| The model wrote an assessment per dimension | Removed. The application writes the reason from the checks and quotes |
| "Missing: a price" | "Not found: a price", or "Not counted: …, because "…" holds a wrong calculation" |
| Strengths and weaknesses were the model's sentences | The application states the fact and quotes the founder. The model adds why it matters or what to do |
| Feedback could say anything | Sentences that describe what happened, or contain an unknown number, are deleted |
| Overlooked evidence was lost | Prices, customer numbers, facts and the judge's gain are also looked for by code |
| A wrong sum was only marked | Corrected in the scorecard: "6 x 300 is 1,800 per month, not 18,000" |
| "Specific" was left to the model | Commonplaces, praise and "everyone" don't count. Asking the judge for something is no gain for the judge. A pitch field is counted only for what it is about |

Advice stays the model's own work. It can be poor advice, but it can't claim what the founder did.

## What the same answers look like now

| Saved Qwen4 answers | As served | Graded by today's code |
|---|---|---|
| Scorecards with a false statement | 18/30 | 3/30 |
| Severe | 3/30 | 0/30 |
| Agreement with the author's labels, pitch / deal | 80/90, 75/75 | 90/90, 75/75 |
| Largest difference between repeats, pitch / deal | 6.8 / 3.3 | 2.7 / 3.3 |

The three left say "Not found: proof that the difference works" although the founder gave a trial result with a wrong percentage. The correction below it quotes that result.

**This is no proof of improvement.** The code was changed while reading these answers, and the model answered an older prompt. The [final comparison](./FINAL_EVALUATION_RESULTS.md) on new cases showed that it wasn't one.

## What can still go wrong

- The model can cite a real sentence for the wrong check. Then "Shown: …" is false, with a real quote beside it.
- "Not found" is wrong when model and code both overlook something.
- Sentences are filtered by English patterns. Some true descriptions are deleted, and an unusual false one can get through.
- Advice can suggest something the founder already did.

## Average and weak negotiations

Two checks were nearly free. Weak founders got "terms the judge could say yes to" in 12 of 20 scorecards just by accepting, and "not giving in at once" in 10 of 20 just by pleading.

- Accepting the first counter-offer, pleading or changing the subject now earns neither.
- Repeating the same terms counts as holding a position only together with a fact or a reason.

| Saved answers, lowest average minus highest weak deal | Before | Now |
|---|---|---|
| Qwen4 | 10.0 | 13.3 |
| Nemotron, held-out cases | 10.0 | 16.7 |
| Nemotron, benchmark | 0.0 | 10.0 |

## Time and tokens

Measured on the saved Qwen4 answers: 27 to 31% of the output was the assessments and another 18% was spaces.

| Output tokens per scorecard, median | Before | Now, estimated |
|---|---|---|
| Pitch | 917 | 455 to 711 |
| Deal | 675 | 369 to 491 |

The lower figure needs the model to write on one line, as the prompt now shows. Time may not fall as much: length explained little of it (correlation 0.44 for pitches, 0.04 for deals), so most of the difference came from the shared service. Only a live run can tell.
