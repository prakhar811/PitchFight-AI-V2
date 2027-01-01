# API reference

How the PitchFight REST API behaves. Every path below starts with `/api/v1`. Field lists and types are in the interactive docs at `/docs` while the backend runs.

## Endpoints

All need an access token except those marked "no".

| Method | Path | Purpose | Token |
|---|---|---|---|
| GET | `/health` | Is the server running | no |
| GET | `/health/ready` | Can it play a simulation: databases and model configuration | no |
| POST | `/auth/register` | Create an account | no |
| POST | `/auth/login` | Get an access token | no |
| GET | `/auth/me` | The logged-in user | yes |
| GET | `/judge-personas` | The judges you can choose | no |
| POST | `/pitches` | Create a pitch | yes |
| GET | `/pitches` | Your pitches, newest first | yes |
| GET | `/pitches/{pitch_id}` | One pitch | yes |
| PATCH | `/pitches/{pitch_id}` | Change the fields sent | yes |
| POST | `/simulations` | Start a battle and get the first question | yes |
| GET | `/simulations` | Your simulations, newest first | yes |
| GET | `/simulations/{simulation_id}` | Current state | yes |
| GET | `/simulations/{simulation_id}/conversation` | Everything said so far | yes |
| POST | `/simulations/{simulation_id}/answer` | Answer the current question | yes |
| POST | `/simulations/{simulation_id}/retry` | Practise a better answer | yes |
| POST | `/simulations/{simulation_id}/deal` | Negotiate, and end the deal | yes |
| POST | `/simulations/{simulation_id}/complete` | End without a deal | yes |
| GET | `/simulations/{simulation_id}/scorecards` | This simulation's scorecards | yes |
| GET | `/scores` | Your scorecards from all simulations | yes |
| GET | `/scores/{scorecard_id}` | One scorecard in full | yes |

There is no way to delete a pitch or simulation yet.

## Logging in

1. `POST /auth/register` with `{"email": "...", "password": "..."}`. Passwords have 8 to 128 characters. A known email gives a 409.
2. `POST /auth/login` with the same body returns `access_token` and `expires_in` (seconds).
3. Send `Authorization: Bearer <access_token>` with every other request.

There is no refresh token. Log in again when it expires.

Anything that belongs to someone else is a 404, exactly as if it didn't exist.

## A simulation from start to finish

| `current_phase` | What you can do | What comes next |
|---|---|---|
| `PITCH_BATTLE` | `answer`, six rounds | After round 6 the pitch is scored and the phase becomes `RETRY` |
| `RETRY` | `retry` up to 10 times, `complete`, or `deal` if `deal_status` is `AVAILABLE` | `deal` leads to `DEAL`, `complete` to `COMPLETED` |
| `DEAL` | `deal`, up to 8 rounds | `deal` with `"finalize": true` scores the deal and leads to `COMPLETED` |
| `COMPLETED` | Read only | |

Both limits can be changed on the server (`MAX_RETRY_ATTEMPTS`, `MAX_DEAL_ROUNDS`). A deal at its limit can still be ended with `"finalize": true`.

`PITCH_SCORING` and `DEAL_SCORING` last only a moment. If a crash leaves a simulation in one of them, `complete` finishes it.

An action that doesn't fit the phase is a 409 and changes nothing.

### Starting

```http
POST /api/v1/simulations
{"pitch_id": "…", "persona_type": "skeptical_vc", "difficulty": "JUDGE"}
```

`difficulty` is `PRACTICE`, `JUDGE` or `INVESTOR`. The reply has the state (`simulation`) and the first `judge_question`. The pitch is copied into the simulation, so editing it later changes nothing here. If the first question fails, nothing is kept. Send the request again.

Send a header `Idempotency-Key` with a new random value (8 to 64 letters, digits, `-` or `_`) for every battle the user wants to start. The same request with the same key returns the same simulation, however often it is sent. The same key with other values is a 409. Keys belong to the user and never expire.

### Answering

```http
POST /api/v1/simulations/{id}/answer
{"answer": "42 of 60 trial users came back in week two.", "round": 1}
```

The reply has the next `judge_question`, or after round 6 a `pitch_scorecard` instead. A pitch score of 40 or more makes a deal available. With `GROUNDED_AI=true` the answers must also [hold something to negotiate about](../research/DEAL_ELIGIBILITY.md), and the scorecard's `coaching.deal_eligibility` says what was `needed`.

`round` is optional but recommended: send `battle_round_count` from the latest state. `input_mode` is optional too: `text` or `voice`. It is only recorded.

### Retrying

```http
POST /api/v1/simulations/{id}/retry
{"original_answer": "We have some users.", "retry_answer": "We have 60 trial users."}
```

`original_answer` must be the text of an answer given in this battle, otherwise it is a 409. The reply has `feedback`, `improved` and `remaining_gap`. A retry never changes the pitch score.

### Negotiating

```http
POST /api/v1/simulations/{id}/deal
{"message": "$25k for 4%", "round": 1}
```

`judge_response` has the judge's `response` and a `decision`:

| Decision | Meaning | `terms` |
|---|---|---|
| `ACCEPT` | The offer is agreed | The agreed amount and share |
| `COUNTER` | The judge offers something else | The judge's offer |
| `REJECT` | This offer is refused. You can make another | null |
| `DISCUSS` | No decision, for example a question | null |

`round` is optional but recommended: send `deal_round_count` + 1.

`"finalize": true` plays one last round, scores the deal and completes the simulation. The reply then also has `deal_scorecard` and `final_scorecard`. If the judge has already replied to exactly this message, no round is added and only the scoring runs.

## Sending a request again

After a 502, 503, 504 or a lost connection, send **the same text** again:

- The message is saved once, and the round continues where it stopped.
- If the round had finished and you send its `round`, you get the saved reply. The model isn't asked again.
- Another text for a finished round is a 409. Load the latest state and conversation.
- `complete` can be repeated. It returns the same scorecard with `already_completed: true`.

Once the whole battle or simulation has ended, `answer` and `deal` are a 409 even for the same text. The result is in the state and the scorecards.

Two requests at the same moment:

- Identical ones: the second waits for the first and returns its result. The model is asked once.
- Different answers or deal messages for one round: one is accepted, the other is a 409.
- If the first takes too long, the second gets a 409 with `code: "operation_in_progress"`. Nothing is wrong: send it again.

Limits of this protection:

- Without `round`, a repeat of an answer that had already worked counts as the answer to the next question.
- Two start requests without an `Idempotency-Key` create two simulations.
- The model can still be asked twice for one result: if the server crashes, or a database fails, after the model replied and before the reply was saved. The result is then made again. Only one is ever saved.

## Scorecards

| Type | Created by | Contents |
|---|---|---|
| `PITCH` | The last `answer` | Six dimensions |
| `DEAL` | `deal` with `finalize` | Deal dimensions and the record of the deal |
| `FINAL` | `complete` or `deal` with `finalize` | Calculated from the other two, without the model. `basis` says which were used |

There is at most one of each per simulation. They never change, and reading them never calls the model. [Scoring and deals](./SCORING_GUIDE.md) explains the numbers.

With `GROUNDED_AI=true` on the server, each dimension of a pitch or deal scorecard also has `level` (0 to 4), `refs` (which sentences showed what) and `missing`. Older scorecards don't have them.

Scores are text with two decimals, such as `"71.50"`. Convert them before comparing.

`GET /scores` returns short entries and can be filtered with `?scorecard_type=FINAL`.

## Lists

| List | `limit` | Next page |
|---|---|---|
| `/pitches`, `/simulations`, `/scores` | 1 to 100, normally 20 | `offset` |
| `/simulations/{id}/conversation` | 1 to 500, normally 200 | Send `next_after` as `after` until it is null |

`/simulations` can also be filtered with `?status=ACTIVE`, `COMPLETED`, `ABANDONED` or `FAILED`. `/pitches` returns a plain list, the others an object with `items` or `events`.

Lists are newest first. Conversations are oldest first, and stay readable after the simulation ends.

## Limits

| Input | Limit |
|---|---|
| Answers, retries, deal messages, pitch texts | 4,000 characters, not blank |
| Startup name | 255 characters, not blank |
| Whole request | 256 KB |

| Logins | 10 per account and address, 50 per address, 100 per account, in 15 minutes |
| Registrations | 20 per address and hour |
| Starting a simulation | 20 per user and hour |
| Everything that can ask the model | 30 per user and minute, 500 per day |

Too many requests are a 429. `Retry-After` says how many seconds to wait. The numbers are the defaults and can be changed on the server.

Nothing is shortened. Text over the limit is refused, because the judge would not see the rest. Blank optional pitch fields are saved as null.

## Errors

```json
{"detail": "Simulation not found"}
```

Failures a program may want to tell apart also have a `code`, and a `Retry-After` header when waiting helps.

| Status | Meaning | What to do |
|---|---|---|
| 401 | No valid access token | Log in |
| 404 | Doesn't exist or isn't yours | |
| 409 | Not possible in this phase or round, or the judge's version is no longer supported | Load the latest state |
| 413 | The request is over 256 KB | Shorten it |
| 422 | Invalid input | Correct the fields listed |
| 429 | Too many requests | Wait for the seconds in `Retry-After` |
| 502 | The model's reply was unusable | Send it again |
| 503 | The model or a database is unavailable | Look at `code` |
| 504 | The model took too long | Send it again |
| 500 | A bug | |

| `code` | Status | Meaning |
|---|---|---|
| `judge_starting` | 503 | The self-hosted model is loading. This takes up to five minutes |
| `judge_rate_limited` | 503 | The model provider wants fewer requests |
| `judge_busy` | 503 | This server is already making as many model calls as it allows |
| `judge_unavailable` | 503 | The model can't be reached |
| `judge_misconfigured` | 503 | Wrong credentials, model name or no credit. Waiting doesn't help |
| `judge_timeout` | 504 | No complete reply in time |
| `judge_invalid_reply` | 502 | The reply was unusable |
| `storage_unavailable` | 503 | A database can't be reached |
| `rate_limited` | 429 | Too many requests |
| `operation_in_progress` | 409 | The same action is still running. Send it again |
| `idempotency_key_reused` | 409 | This `Idempotency-Key` belongs to another request |

Every reply has an `X-Request-ID`. Name it when you report a problem: the server's log lines have it too. You can send your own (8 to 64 letters, digits, `-` or `_`).

For a 422, `detail` is a list. It never repeats the value sent:

```json
{"detail": [{"loc": ["body", "answer"], "msg": "Value error, must not be blank", "type": "value_error"}]}
```

Errors never contain prompts, model output, SQL, addresses or credentials.

## Streaming

Every reply arrives in one piece. The model clients can stream, but no endpoint uses it: questions and decisions are JSON that is checked as a whole before anything is saved or shown.

A later phase could add a separate endpoint for it, for example with server-sent events: progress first, then the same checked result that `answer` returns today. The existing endpoints would not change.

## For developers

- Routes: `backend/app/api/v1/routes/`. They contain no rules. Those are in `backend/app/services/simulation_workflow_service.py`.
- Every error and its status: `backend/app/api/errors.py`.
- `backend/tests/unit/test_api_contract.py` fails if this table of endpoints, the frontend's types or the backend schemas stop matching.
