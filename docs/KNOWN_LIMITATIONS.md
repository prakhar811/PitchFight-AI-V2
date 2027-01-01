# Known limitations

What is known to be wrong or missing as of 2027-01-01, and the phase that should fix it. The AI findings come from the live check in [MODEL_EVALUATION.md](./MODEL_EVALUATION.md): hosted Nemotron, 40 requests.

Code for phases 14 to 17 already exists as a tested baseline. Those phases are not officially complete.

## AI behavior

| Limitation | Evidence | Phase |
|---|---|---|
| **Deal replies rarely accept, reject or counter.** | 2 of 10 took a position, one of them half-heartedly | **14, before deal scoring** |
| The judge questions a false "you already accepted" but doesn't plainly deny it | 1 of 1 | 14, same fix |
| Scorecards sometimes miss dimensions. The app rejects them, so the player gets an error | 2 of 20 pitch scorecards | 14 |
| Arithmetic mistakes get through: 48 trucks at $20 was repeated as $9,600 (it is $960) | both runs | 14 |
| Numbers and facts are sometimes misread or invented | 5 of 40 answers | 14 where they feed a score, 16 otherwise |
| A question's attack tag can hide a different topic. Nothing compares the tag with the wording | 2 of 10 fresh questions | 16 |

### Deal negotiation is not fully validated

All 10 deal replies had the right format. That only proves the app can read them. It says nothing about whether the judge negotiates.

Deal scoring rates anchoring, concessions and closing, which needs a record of what was offered and agreed. Today that exists only as free text. **Phase 14 must therefore start with an explicit decision in the deal output** (accept, reject or counter, with the amount and equity), and check it against a real model before trusting deal scores.

Any prompt change needs a new live evaluation. The current prompts are the ones that were measured.

## Backend

| Limitation | Phase |
|---|---|
| Scoring errors (`ScoringError`, such as an incomplete scorecard) return HTTP 500 instead of 502, because `app/api/errors.py` doesn't list them | 14 |
| Only the latest 20 events reach the model, so scoring a long deal misses its start | 14 |
| An unknown prompt version (`PromptVersionNotFoundError`) returns HTTP 500 | 15 |
| Answers have no length limit in the API. Text over 4,000 characters is cut before the model sees it | 15 |
| `/api/v1/scores` is an empty placeholder. Scorecards come from `/simulations/{id}/scorecards` | 15 |
| If the first question fails, the simulation exists without one | 16 |
| Logging is not configured, so successful AI calls leave no visible log | 16 |
| No automatic retry or fallback model, by design | 16 |

## Frontend

| Limitation | Phase |
|---|---|
| `types/api.ts` copies the backend schemas by hand, and nothing checks that they match | 17 |
| Browser tests are started by hand, and there is no CI | 17 |
