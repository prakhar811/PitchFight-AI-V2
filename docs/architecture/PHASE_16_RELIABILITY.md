# Reliability, limits and logs

What happens when requests overlap, a part fails, someone sends too many requests, or you need to find out what went wrong. How clients should react is in the [API reference](./API_REFERENCE.md).

## Requests at the same time

One simulation does one slow thing at a time. A request that will ask the model first **claims** the simulation: an `UPDATE` in PostgreSQL that only works if nobody else holds a valid claim (`app/services/operation_claims.py`).

| Situation | Result |
|---|---|
| The same request again while the first runs | It waits, then returns the first one's result. The model is asked once |
| A different answer or deal message for the same round | One is accepted, the other is a 409 |
| The server dies while holding a claim | The claim expires (80 s with the default settings) and the next request continues |
| A very late model reply, after its claim expired | It can't be saved over newer state |
| Start repeated with the same `Idempotency-Key` | The same simulation |
| Start interrupted before the first question | The same key continues it. Without the key, the user's next start closes it after 10 minutes |

No database transaction or lock is open while the model works. Redis isn't involved.

**This is not "exactly once".** The model is asked again if a crash, or a database failure, comes after its reply and before the reply is saved. One result is saved at most, which the unique indexes and the atomic append to the conversation enforce.

## When something fails

| Part | Effect | Recovery |
|---|---|---|
| PostgreSQL or MongoDB | 503 `storage_unavailable` within about 5 s. The model isn't asked | Send the same request again |
| Redis | Everything works. State comes from the databases, and each server process counts requests by itself | By itself. After a failed connection Redis is left alone for 5 s, so one request doesn't wait for several timeouts |
| Model too slow, unreachable, limiting us, or answering nonsense | 502, 503 or 504 with a `code`. The player's message is kept and the round stays open | Send the same request again |
| Wrong credentials, model name or no credit | 503 `judge_misconfigured`, logged as an error | An operator has to fix it |
| Client gives up or the server is cancelled | The claim and the model place are freed at once | Send the same request again |
| Server restarts | Nothing important is only in memory | |

Time and attempts per step:

| Step | Limit |
|---|---|
| One model call, including a slow body | 30 s (`MODEL_REQUEST_TIMEOUT`) |
| Waiting for a free model place | 10 s (`MODEL_QUEUE_SECONDS`), 8 places per process (`MODEL_MAX_CONCURRENT`) |
| Unusable or empty scorecard or deal reply | One more attempt, if the first took at most 15 s |
| Provider errors | Never repeated by the server |
| Other model provider | Never used automatically. Scores from two models can't be compared, and it could cost money nobody approved |

### Cold start of our own GPU

Measured once in Phase 12: 4 min 51 s from asleep to the first answer. Until then Modal answers 503, which the API reports as `judge_starting` with `Retry-After: 60`. A longer timeout doesn't help, because Modal doesn't hold the request. Before a demo, wake it with the health check in the [inference README](../../inference/README.md); this starts a paid GPU.

`judge_starting` means "our own endpoint answered 503". Modal uses the same status when it has no GPU to give, so if it lasts longer than about six minutes, look at the Modal dashboard.

### Health

- `GET /health`: the process runs. Use it to decide whether to restart.
- `GET /health/ready`: PostgreSQL and MongoDB answer and a model is configured. Use it to decide whether to send traffic. Without Redis it says `degraded` and stays 200. It never calls the model, so it can't tell whether the GPU is awake.

## Abuse protection

The limits and defaults are in the [API reference](./API_REFERENCE.md#limits) and `.env.example`.

- Logins are limited in three ways: per account and address, per address, and per account. The last is high on purpose: whoever uses it up also locks the owner out until the window ends.
- A login takes the same time and gives the same answer whether or not the account exists. **Registering still shows it**: a known email is a 409. Hiding that needs email confirmation, which doesn't exist yet.
- Passwords are hashed four at a time, so a flood of logins can't use all memory.
- Windows are fixed, so up to twice the limit is possible around the end of a window.
- Failed requests count too.

**Behind a proxy**, set `TRUSTED_PROXIES` to its address or network. Otherwise all players share one address and one limit. `X-Forwarded-For` from anyone else is ignored. Uvicorn has its own handling of that header, which trusts `127.0.0.1`. Start it with `--no-proxy-headers` so that only this setting decides.

There is no spending limit in money. Requests per user, retries, deal rounds, tokens per call and calls at once are limited. The total over all users is not.

## Logs and metrics

`LOG_FORMAT=json` writes one JSON object per line: `timestamp`, `level`, `logger`, `event`, `request_id`, `simulation_id` and the event's own fields.

| Event | Fields |
|---|---|
| `http_request` | method, route template, status, duration |
| `AI call` | task, attempt, provider, model, latency, tokens, finish reason, the provider's request ID, a hash of the instructions |
| `AI call failed`, `AI answer rejected` | task, attempt, error class or our own reason |
| `simulation_started`, `pitch_scored`, `simulation_completed` | deal status |
| `request_failed`, `storage_unavailable`, `rate_limited`, `readiness_failed` | code, limit or dependency |

Never logged: passwords, tokens, keys, connection strings, pitches, conversations, prompts and model output. Error messages can contain those, so an exception is logged as its class and code locations, **without its message** (`app/core/logging.py`). When you add a log line, use `log_event` with IDs, counts and categories.

`GET /metrics` (under `/api/v1`) exists if `METRICS_TOKEN` is set, and needs it as a Bearer token. It counts requests, model calls and their duration, tokens, rejected answers, limits reached and simulations, in Prometheus's text format. Labels come from fixed lists. Each process counts for itself, from its start.

For production: send the JSON lines to a log service, let a Prometheus-compatible scraper read `/metrics` from every process, and alert on `judge_misconfigured`, on `storage_unavailable`, and on the share of failed `ai_calls_total`. None of this is set up.

## Upgrading

This version needs a migration, which only adds columns. Run `alembic upgrade head` in `backend/` before starting the server.

## Design choices that stay

- Someone else's simulation is a 404, not a 403, so nobody learns that it exists.
- Scoring runs before the phase changes. If it fails, the phase is still the one where the player can try again.
- No message queue, no circuit breaker, no second model provider and no monitoring stack. None was needed for the problems found.

## Tests

| What | Where (`backend/tests/`) |
|---|---|
| Overlapping requests, crashes, expired claims | `integration/test_concurrency.py` |
| Outages, model failures, cancellation, readiness | `integration/test_failure_recovery.py` |
| Limits | `integration/test_rate_limits.py`, `unit/test_rate_limit.py` |
| Logs and metrics | `unit/test_logging.py` |
| A frozen PostgreSQL connection | `integration/test_postgres_connection.py` |

Outages are simulated with connections to a closed port or through a proxy that stops answering. The containers were not stopped.

### Several processes, load and hanging databases

`scripts/check_reliability.py` starts real servers with the fake model and its own databases, and removes them afterwards. Run it in `backend/`, one check at a time:

```bash
python -m scripts.check_reliability processes
python -m scripts.check_reliability load
python -m scripts.check_reliability hang                   # short time limits
python -m scripts.check_reliability hang --real-timeouts   # the default ones
```

Results on 2027-01-01, on one development computer:

| Check | Result |
|---|---|
| Two servers, the same answer at once | One model call, and both get the same result |
| Two servers, different answers at once | One is accepted, the other is a 409 |
| A server is killed during an answer | The other one takes over when the claim runs out |
| 40 players, whole simulations | All finished in 28 s, without errors. Median 2.2 to 4.8 s per step |
| 240 starts at once | 64 got a 503 first. All succeeded after retrying, within 17 s |
| PostgreSQL or MongoDB hangs | 503 after 5 to 19 s. `/health/ready` is a 503 after 2 s. Answers are saved once |
| Redis hangs | Requests succeed after 1 to 3 s |

The fake model answers quickly, so the load figures describe the backend, not a real model.

The hang check found a defect, now fixed: after a time limit, the PostgreSQL driver waited without limit for the frozen server to confirm the cancellation. `app/database/postgres.py` now drops such a connection.
