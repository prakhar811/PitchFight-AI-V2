# Phase 16 — Reliability / E2E Validation

Status of the backend's reliability posture as of Phase 16, and what's
intentionally deferred. This is not an exhaustive audit — it documents what
Phase 16 actually checked, fixed, and chose not to do.

## What was fixed this phase

**Scoring-before-transition ordering.** `SimulationWorkflowService._finish_battle`
and the deal-finalize path in `submit_deal_action` used to commit a phase
transition (`PITCH_BATTLE -> PITCH_SCORING`, `DEAL -> DEAL_SCORING`) *before*
calling the AI to score. Both `PITCH_SCORING` and `DEAL_SCORING` only have one
legal way out (`RETRY`/`DEAL`/`COMPLETED`, and `COMPLETED`, respectively —
never back to the phase that led there). If the scoring AI call failed after
that transition committed, the simulation was stranded: no scorecard, and no
phase left that could produce one, or return to a phase where the user could
retry. Both call sites now score first and only transition once scoring
succeeds, so a failure leaves `current_phase` exactly where it was
(`PITCH_BATTLE` / `DEAL`) — fully retryable through the normal API.

**Idempotent-FINAL-retry in `complete_simulation`.** If `ScoringService.finalize_score`
succeeded but the following `SimulationService.mark_completed` call failed
(both are local Postgres commits with nothing failure-prone in between, so
this window is narrow), a retry of `/complete` would hit `DuplicateScorecardError`
forever, since a FINAL scorecard already existed but `status` never reached
`COMPLETED`. `complete_simulation` now catches that specific case, reuses the
existing FINAL row, and proceeds to mark the simulation complete instead of
erroring indefinitely.

Both fixes are narrow reorderings/catch clauses, not architecture changes —
no phase, schema, or state field was added or renamed.

## What was verified (not fixed — already correct)

- A **founder answer during battle** is persisted to MongoDB before the
  following AI call runs; a transient provider failure there never loses the
  answer and never advances `battle_round_count`, so retrying with another
  `/answer` call is safe (see
  `test_model_error_mid_battle_does_not_advance_round_and_answer_is_safely_retryable`
  in `tests/integration/test_simulation_api.py`).
- Duplicate/malformed/out-of-range AI JSON output for every task (including
  duplicate JSON keys and missing scoring dimensions) is rejected before it
  ever reaches a scorecard or workflow state — this was already thoroughly
  covered by Phase 13/14 unit tests; Phase 16 did not duplicate it.
- Redis recovery (Postgres+Mongo rebuild a deleted live-state cache; a
  terminal simulation is never revived as active) was already covered at the
  `SimulationService` level (Phase 9). Phase 16 added one test that exercises
  the same guarantee through the real API/`SimulationWorkflowService` path
  with actual battle state (`active_attack_tag`/`attack_attempts`), since
  that's the path the frontend will actually hit.
- Ownership checks existed for start/fetch (Phase 15); Phase 16 added the
  missing coverage for conversation, scorecards, retry, deal, and complete —
  all confirmed to return 404 for a non-owner, consistent with the existing
  security design (see below).

## Known, accepted limitations

- **Ownership is reported as 404, not 403.** `SimulationNotFoundError` (and
  `PitchNotFoundError`) deliberately return the same 404 whether a resource
  doesn't exist or exists but belongs to someone else, so a response can
  never leak which is true. This was a deliberate Phase 9 design choice,
  preserved rather than "corrected" to match a 403/404 split.
- **Cold starts on Modal.** After an idle period the GPU takes about five
  minutes to start (measured in Phase 12). Until it is ready, Modal answers
  every request at once with a 503, which the API passes on as HTTP 503
  (`ModelUnavailableError`). It doesn't hold requests, so a longer
  `MODEL_REQUEST_TIMEOUT` doesn't help. This is expected provider behavior;
  warm the server up before a demo.
- **Retry/backoff is intentionally minimal.** No automatic retry exists
  anywhere in the model/provider layer. (Since Phase 14 the orchestrator asks
  once more when a scoring or deal *answer* is unusable, see
  `SCORING_GUIDE.md`.) A failed AI call always surfaces as
  an error to the caller (mapped per `app/api/errors.py`), who can choose to
  retry the same request. This phase deliberately did not add a retry
  framework, per its own scope.
- **No secondary/fallback model provider.** `ModelRouter` supports
  registering multiple aliases, but nothing automatically falls back from
  `nemotron` to another model on failure. Out of scope for this phase.
- **`start_simulation`'s first-question failure is a minor rough edge.** If
  the very first battle-question AI call fails right after a simulation is
  created, the `SimulationSession` row exists with no question ever shown.
  It is *not* corrupted or stuck — the founder can submit an answer directly
  and the workflow proceeds normally (falling back to a default attack tag)
  — but the UX is a little odd (an answer with no visible preceding
  question). Not fixed this phase since it isn't a state-corruption or
  stuck-state issue, just a rough edge; a future phase could special-case it
  with a "regenerate first question" affordance if it matters in practice.
- **Scoring depends on structured model compliance, mitigated by strict
  schema validation.** The model is asked for exact JSON with an exact
  dimension key set; anything else (malformed JSON, wrong/missing/extra
  dimensions, out-of-range scores, duplicate keys) is rejected before it can
  reach a scorecard (`AIOutputParseError` / `MissingDimensionError` /
  `UnexpectedDimensionError`, all schema/engine-level, not best-effort
  parsing). There is no way for a non-compliant model response to silently
  produce a wrong or partial scorecard.
- **Voice is not part of this phase** (or any phase so far) — the API
  surface is text-only.
- **Advanced observability (tracing, metrics dashboards, structured log
  aggregation) is deferred.** Errors are mapped to clear HTTP statuses and
  domain exception messages; there is no tracing/metrics stack yet.

## Deliberately not done

Per this phase's own scope: no Celery/queue, no circuit breaker, no
distributed tracing stack, no monitoring platform, no heavy retry/backoff
framework, no fallback LLM provider. None of Phase 16's findings needed any
of these — the fixes above were narrow ordering/idempotency corrections
within the existing architecture.
