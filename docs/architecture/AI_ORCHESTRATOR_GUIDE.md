# AI Orchestrator

`AIOrchestrator` (`backend/app/ai/orchestrator.py`) runs one AI task and returns a typed, checked result. It decides nothing about the simulation.

## Who does what

| Layer | Decides or does |
|---|---|
| `SimulationWorkflowService` | Which task runs, which attack tag, rounds, phases, when a deal opens or ends |
| `SimulationService` | Saves state and conversation, checks ownership |
| **`AIOrchestrator`** | Builds the context, calls the model, checks the answer |
| `PromptBuilder` | Turns the context into system and user prompts |
| `ModelRouter` / `ModelClient` | Which provider answers, and how to talk to it |

The orchestrator only receives a `ModelRouter`. It has no database access and doesn't know which provider is active.

## One call

```
typed request -> PromptContext -> build_prompt -> build_model_request
  -> router.get_client(alias) -> client.generate -> parse JSON -> check -> typed output
```

| Task | Method | Output |
|---|---|---|
| Battle question | `generate_battle_question` | `BattleQuestionOutput` |
| Follow-up | `generate_battle_followup` | `BattleQuestionOutput` |
| Retry feedback | `generate_retry_feedback` | `RetryFeedbackOutput` |
| Deal negotiation | `generate_deal_negotiation` | `DealNegotiationOutput` |
| Pitch and deal scoring | `generate_pitch_scoring`, `generate_deal_scoring` | Used by `ScoringService` |
| Checklists (`GROUNDED_AI`) | `generate_checklist` | `ChecklistOutput`, used by `ScoringService` |
| Deal reply (`GROUNDED_AI`) | `generate_deal_reply` | `DealReplyOutput`, turned into a decision by `deal_policy` |

## What is checked

- The answer is one JSON object with no repeated keys, and matches the task's schema.
- Questions, tags, feedback and deal responses are not blank.
- A question's attack tag is in the request's `allowed_attack_tags`, if given. The workflow passes the judge's list.
- A follow-up keeps the active attack tag.
- A fresh question may come back with a different allowed tag than the one asked for. It is accepted, and the workflow counts the attempt under the tag the judge used. The planned topic stays untried and gets its turn later. The prompt says what each tag means (`app/ai/attack_tags.py`). The tag is still the model's own label: nothing checks it against the wording of the question, and in the Phase 13 live check, before tags were explained, 2 of 10 fresh questions carried the requested tag but asked about something else.
- Scoring and deal calls take a `check` function from the caller, for rules this layer doesn't know: the rubric, real quotes, and the offers on the table. See [SCORING_GUIDE.md](./SCORING_GUIDE.md).
- `is_follow_up` is set from the task that ran. The model's own value is ignored: models got it wrong in 4 of 30 recorded answers.

Extra fields are dropped, so a model that returns `"deal_status": "COMPLETED"` changes nothing.

## When it fails

| Problem | Exception | API status |
|---|---|---|
| Unusable answer | `AIOutputParseError` | 502 |
| Request rejected, or empty reply | `ModelRequestError`, `ModelResponseError` | 502 |
| Too slow | `ModelTimeoutError` | 504 |
| Provider down | `ModelUnavailableError` | 503 |
| Our own GPU is loading, the provider limits us, or all our places are in use | `ModelStartingError`, `ModelRateLimitedError`, `ModelBusyError` | 503 |
| Wrong credentials or model, no credit, or nothing configured | `ModelConfigurationError` | 503 |

Each has its own `code` in the API's answer. See [Reliability](./PHASE_16_RELIABILITY.md#when-something-fails).

An unusable or empty scoring or deal answer gets one second attempt that says what was wrong, unless the first took over 15 seconds. Nothing else is retried, and no replacement answer is made up. The workflow doesn't advance the round, so the player can send the answer again.

`AIOutputParseError` messages can reach the player, so they never quote the model. Use `exc.raw_output` when debugging.

## Logging

Each call logs one `INFO` line from `app.ai.orchestrator`: task, provider, model, latency, token counts and the provider's request ID, attempt, and a hash of the instructions. Failures log a `WARNING`. Prompt and answer text is never logged. See [Logs and metrics](./PHASE_16_RELIABILITY.md#logs-and-metrics).

## Adding a task

1. Add a `PromptTask`, a request type and an output type in `schemas.py`.
2. Add its prompt file and output format in `prompt_builder.py`.
3. Add a method here.
4. Add a fake answer in `providers/fake.py`; `test_fake_model_client.py` fails until you do.
