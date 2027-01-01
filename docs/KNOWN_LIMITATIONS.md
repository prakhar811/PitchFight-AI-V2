# Known limitations

What is known to be wrong or missing as of 2027-01-02, and the phase that should fix it. The AI findings come from the live checks in [MODEL_EVALUATION.md](./MODEL_EVALUATION.md).

"Live" means tried on a real model. The AI changes of Phase 16 were checked live once: 56 cases, [two targets missed](./MODEL_EVALUATION.md#scoring-after-the-prompt-rewrite-phase-16). Code for phase 17 exists as a tested baseline; that phase is not officially complete.

## New scoring and negotiation (Phases 16.2 and 16.3)

Tried live twice and **off by default** (`GROUNDED_AI=false`), because [no configuration met all targets](./MODEL_EVALUATION.md#old-and-new-pipeline-compared-phase-162). The problems in the next section therefore stay open in the default pipeline. Phase 16.3 fixed the causes in code. **They weren't enough.** In the [final comparison](./research/FINAL_EVALUATION_RESULTS.md) on new cases, Qwen4 with the new scoring missed two of 12 targets:

- **30 of 54 scorecards held a false statement**, against 14 with the old scoring. Mostly a real quote is given for the wrong thing. None invented or denied an offer or figure, which the old scoring did twice.
- **One negotiation in nine varied by 10 points** between repeats (limit 8). With the old scoring it was up to 20 points for deals and 13 for pitches.
- **Nobody but an AI model (ChatGPT) has reviewed the labels** of these cases.

From the earlier run:

- **Weak founders with a complete pitch form got 41 to 48 points,** enough to open the deal phase. A [new rule](./research/DEAL_ELIGIBILITY.md) also looks at their answers. It decided all 27 new pitch scorecards correctly. Without `GROUNDED_AI`, 40 points are still enough, and with Qwen4 that shut out 4 of 9 average founders.
- **Scorecards contained false statements**: 18 of 30 with Qwen4 in a strict second reading. The 7 reported first were too few. The application now [states the facts itself](./research/FALSE_STATEMENTS.md), which changed the kind of error more than the number.
- **Pitch scores still differ by up to 12 points with Nemotron.** With Qwen4 it was 7.
- Qwen4 took 16 seconds per scorecard, and one in six took over 20. Now it takes 9 seconds for a pitch and 7 for a deal.
- Average and weak negotiations were close together (0 to 10 points). On new cases it is now 14.
- Scores aren't calibrated against human ratings, because there are none. One author labelled and read all test cases.
- Scores from the old and new pipeline can't be compared.

Limits of each part: [evaluation](./architecture/AI_EVALUATION_ARCHITECTURE.md#known-limits), [negotiation](./architecture/NEGOTIATION_ENGINE_GUIDE.md#known-limits).

## Scoring and deals (Phase 14)

Checked live on NVIDIA's hosted API. [MODEL_EVALUATION.md](./MODEL_EVALUATION.md#scoring-and-deal-decisions-phase-14) has the results.

| Was | In the live check |
|---|---|
| Deal replies rarely accepted, rejected or countered (2 of 10) | 10 of 10 made a valid decision |
| A false "you already accepted" was not plainly denied | Denied 2 of 2 times, and it can't change the deal |
| 2 of 20 pitch scorecards missed dimensions | None of 23 did, but 2 were cut off |
| 48 trucks at $20 was accepted as $9,600 | Caught both times |
| Scorecards quoted things the founder never said | Only real quotes are saved |

Still open:

- **The judge can't handle a fair offer.** Offered more than it needs, it counters with terms worse for itself. The code refuses that twice and the player gets a 502. In Phase 14 it rejected the same offer.
- **The same pitch can score very differently.** Repeats differed by up to 21 points (38 and 59). This got worse in Phase 16; before, those pitches differed by at most 3. The order strong, average, weak still held.
- **The same negotiation can differ by 12 points.** The gap between good and bad negotiating is now much larger than that (40 points between the closest cases), which was the main weakness before.
- **Some reasons in scorecards are false**: 4 of 18 for deals and at least 4 of 15 for pitches. Wrong quotes and unknown numbers are caught, wrong descriptions are not.
- **A judge could reject an offer and name new terms in the same reply.** Fixed in code: the saved reply that did this is now refused. Not seen live since.
- **Recovery from a stuck scorecard has not been seen live.** It happened in 4 of 35 scorecards in Phase 14 and in none of 33 in Phase 16. Second attempts for other reasons worked.
- **Scores from different scoring prompts can't be compared.** `coaching.scoring_prompt_version` tells them apart.
- **The exact JSON schema is untested on our own vLLM server.** Only the hosted API has accepted it. vLLM may skip it silently ([issue 39130](https://github.com/vllm-project/vllm/issues/39130)). Answers are checked in code either way. A [three-request test](./MODEL_EVALUATION.md#planned-check-of-json-schemas-on-our-own-vllm-server) is planned.

## Fixed in Phase 14

- Scoring errors return 502 instead of 500.
- Scoring sees the whole battle or negotiation, not just the latest 20 events.
- A crash between saving a scorecard and changing the phase no longer blocks the simulation.
- Two scoring requests at once no longer cause a 500.
- Messages starting with `$`, such as "$25k for 4%", were saved without their text. Messages lost before this fix can't be recovered.

## Fixed in Phase 15

- A failed first question no longer leaves an unplayable simulation behind.
- Sending an answer, retry or deal message again no longer saves it twice or plays two rounds.
- Completing and starting a deal at the same moment can't leave a completed simulation in the deal phase.
- Text over 4,000 characters is refused instead of being judged on its first part.
- A retry must be of an answer that was really given.
- An unsupported judge version is a 409 and an unreachable database a 503. Both were a 500.
- Simulations can be read and played while Redis is down.
- `/scores` works, and long conversations come in pages.
- A test checks that the frontend's types match the backend.

[API reference](./architecture/API_REFERENCE.md) has the details.

## Fixed in Phase 16

Tested with the real databases and scripted model answers:

- Identical requests at the same moment ask the model once. Of two different answers for one round, one is accepted.
- An answer edited after a failed request replaces the first version.
- Repeating a start with its `Idempotency-Key` gives one simulation, also after a crash. The app sends the key.
- Logins, registrations, starts and model use are limited, and so are retries (10) and deal rounds (8) per simulation.
- The API says why the judge is unavailable: loading, busy, limited, misconfigured or unreachable.
- The server starts and runs without Redis.
- A PostgreSQL server that hangs no longer blocks requests and the readiness check forever (Phase 16.1).
- Logs are structured, have request IDs and contain no content. There are metrics and a readiness check.
- A yearly total based on figures that state no period is UNCLEAR, no longer WRONG.

[Reliability, limits and logs](./architecture/PHASE_16_RELIABILITY.md) has the details.

## AI behavior

| Limitation | Since Phase 16 |
|---|---|
| Arithmetic outside the four checked kinds, or spread over several messages, depends on the model | Unchanged |
| Numbers and facts are sometimes misread or invented (5 of 40 conversation answers) | Unknown numbers and quotes in scorecards are found and asked for again. False statements in plain words, and everything in questions and feedback, are not |
| A question's attack tag can hide a different topic (2 of 10 fresh questions) | The prompt explains every tag. Live: 1 of 13 off topic. Nothing compares them while the app runs |
| Offers are read with fixed patterns. Unusual wording ("a quarter of the company") is treated as conversation, so the judge can't accept it | Unchanged |
| The check that a deal reply matches its decision knows common English phrases only | Unchanged |
| The hints for the deal scorer ("names another offer") are found by English keywords and can miss or mislead | New. They are hints, never points |

## Backend

| Limitation | Phase |
|---|---|
| If a crash or database failure comes between the model's reply and saving it, the model is asked again. Only one result is saved | by design |
| Registering shows whether an email has an account. Logging in doesn't | open: needs email confirmation |
| Limits are per user and address. No limit on the total spent by all users | open |
| Without Redis, each server process counts requests by itself | by design |
| No automatic retry after provider errors and no fallback model | by design |
| Metrics are per process and lost on restart. Nothing collects logs or sends alerts | deployment |
| Load, several server processes and a hanging database were tested on one computer with the fake model, not on a real deployment | deployment |
| If PostgreSQL hangs while an answer is being saved, sending it again can be refused until its claim runs out: about 1 to 3 minutes, depending on `MODEL_REQUEST_TIMEOUT` | by design |
| Pitches and simulations can't be deleted through the API | 17 |

## Frontend

| Limitation | Phase |
|---|---|
| The deal decision, outcome, checked calculations and missing-evidence notes are in the API but not shown | 17 |
| The app shows only the latest 50 simulations, and has no screen for `/scores` | 17 |
| Browser tests are started by hand, and there is no CI | 17 |
