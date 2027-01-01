# Known limitations

What is known to be wrong or missing as of 2027-01-01, and the phase that should fix it. The AI findings come from the live checks in [MODEL_EVALUATION.md](./MODEL_EVALUATION.md).

Code for phases 16 and 17 already exists as a tested baseline. Those phases are not officially complete.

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

- **Deal scores are weak.** After a prompt change, negotiating well beats giving in, but by as little as 1.7 points, and the same conversation scored 28 and 40.
- **Scorecards sometimes get stuck** (4 of 35 live). They now stop within seconds and are asked for again. The stop worked live once; a successful second attempt has only been tested with scripted answers.
- **The judge rejected a fair offer both times** instead of making a counteroffer.
- **Pitch scores are low.** A strong pitch got about 47 out of 100. Use them to compare pitches, not as grades.
- **The exact JSON schema is untested on our own vLLM server.** Only the hosted API has accepted it. vLLM may skip it silently ([issue 39130](https://github.com/vllm-project/vllm/issues/39130)). Answers are checked in code either way.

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

## AI behavior

| Limitation | Phase |
|---|---|
| Arithmetic outside the four checked kinds, or spread over several messages, depends on the model | 16 |
| Numbers and facts are sometimes misread or invented (5 of 40 conversation answers). Quotes are checked; reasons and feedback are not, and the live check found false statements in them | 16 |
| A question's attack tag can hide a different topic (2 of 10 fresh questions). Nothing compares the tag with the wording | 16 |
| Offers are read with fixed patterns. Unusual wording ("a quarter of the company") is treated as conversation, so the judge can't accept it | 16 |
| The check that a deal reply matches its decision knows common English phrases only | 16 |

## Backend

| Limitation | Phase |
|---|---|
| Two identical requests at once can both call the model, though only one result is saved | 16 |
| Two different messages for the same round at the same moment are both saved. The judge replies once, and scoring sees both | 16 |
| An answer edited after a failed request is saved next to the first version. Scoring sees both | 16 |
| Two start requests create two simulations | 16 |
| If the server itself stops while starting a simulation, one without a question can remain. It can't be played or removed | 16 |
| No limit on login attempts, or on the number of retries and deal rounds. Each of those rounds calls the model | 16 |
| Pitches and simulations can't be deleted through the API | 17 |
| Logging is not configured, so successful AI calls leave no visible log | 16 |
| No automatic retry after provider errors and no fallback model, by design | 16 |

## Frontend

| Limitation | Phase |
|---|---|
| The deal decision, outcome, checked calculations and missing-evidence notes are in the API but not shown | 17 |
| The app shows only the latest 50 simulations, and has no screen for `/scores` | 17 |
| Browser tests are started by hand, and there is no CI | 17 |
