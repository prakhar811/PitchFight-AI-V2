# Phase 17 — Complete Frontend Integration

Status of the V2 frontend as of the end of Phase 17 (17A audit, 17B
foundation, 17C setup flow, this phase's full battle/deal/report/history
integration). This is not a tutorial — it documents what exists, how it
maps to the real backend, what was deliberately deferred, and how to run
it locally.

## Architecture

Vite + React 19 + TypeScript, React Router 7 (`createBrowserRouter` data
router, route-level `React.lazy` code splitting), TanStack Query (server
state), Zustand (`authStore`, `setupWizardStore`, `toastStore` — small,
persisted where it needs to survive a refresh), Tailwind CSS v4
(`src/styles/tokens.css` + `src/index.css`'s `@theme` block is the single
source of design tokens), Framer Motion (selective — page/question/score
transitions, never a continuous animation loop). No Three.js anywhere; no
Redux.

```
frontend/src/
  app/            AppShell (sidebar + mobile bottom nav), ProtectedRoute
  components/     Button, Card, Input, Textarea, PageHeader, LoadingState,
                  ErrorState, ToastViewport, CountUpNumber, SetupStepper,
                  BattleBrief
  features/
    auth/         AuthPage, useAuth (register/login/me)
    landing/      LandingPage
    dashboard/    DashboardPage
    pitch/        PitchForm, usePitches (create/update/get)
    arena/        PitchSetupPage, JudgeSelectionPage, ReadyCheckPage,
                  ArenaPage, ThinkingState, BattleLog, PitchNotesPanel,
                  JudgeCard, DifficultyCard, useJudgePersonas,
                  useStartSimulation, useCurrentQuestion
    retry/        RetryPage
    score/        ScorePage, DimensionRow, dimensionLabels
    deal/         DealPage
    report/       ReportPage
    history/      HistoryPage, ReplayPage
    simulation/   api.ts (all simulation-workflow hooks), simulationRouting.ts
                  (phase->route map + route guard), SimulationRow,
                  conversationLabels
  lib/            apiClient, apiError, queryKeys, judgeAssets
  stores/         authStore, setupWizardStore, toastStore
  types/api.ts    Hand-mirrored backend schemas — never guessed
```

`legacy-v1/` holds the retired vanilla-JS V1 app, untouched, kept for
reference only.

## Routes implemented

| Route | Screen | Backend phase it's valid for |
|---|---|---|
| `/` | Landing | — |
| `/auth` | Sign in / register | — |
| `/dashboard` | Command Center | — |
| `/arena/new/pitch` → `/judge` → `/ready` | Setup wizard | pre-`POST /simulations` |
| `/arena/:id` | Live Battle Arena | `PITCH_BATTLE` |
| `/arena/:id/score` | Pitch Scorecard | `RETRY` (`PITCH_SCORING` as a defensive fallback) |
| `/arena/:id/retry` | Retry Coaching | `RETRY` |
| `/arena/:id/deal` | Deal Room | `RETRY` (only if `deal_status=AVAILABLE`), `DEAL`, `DEAL_SCORING` |
| `/arena/:id/report` | Final Battle Report | `COMPLETED` |
| `/history` | Pitch History | — |
| `/history/:id` | Replay | any terminal status (`ACTIVE` redirects into the live route instead) |

`features/simulation/simulationRouting.ts`'s `arenaPathForPhase` +
`ALLOWED_PHASES` is the **one** place this mapping lives —
`useSimulationRouteGuard(simulationId, screen)` is called by every
`/arena/:id*` page and renders `<Navigate>` the moment the real fetched
`current_phase` doesn't match that screen. This is what makes a direct
URL visit, a hard refresh, a stale tab, or a phase that moved on since the
page last rendered all self-correct — none of it depends on Zustand state
surviving past `POST /simulations`.

## Real backend mapping

Every request/response shape in `types/api.ts` mirrors
`backend/app/schemas/*.py` exactly. One additive backend change was made
this phase (see `backend/app/schemas/simulation.py`'s `SimulationStateRead`):
`pitch_id`, `persona_type`, and `pitch_snapshot` were added to
`GET /simulations/{id}`'s response. Without them, a hard refresh on any
`/arena/*` route had no way to know which judge to render or what the
founder's pitch said — no new query, no DB/Alembic change, same derivation
`list_simulations` already did inline. Covered by
`test_simulation_state_exposes_persona_and_pitch_snapshot_for_hard_refresh`
in `backend/tests/integration/test_simulation_api.py`.

Everything else was read, not guessed — confirmed against the real
`simulation_workflow_service.py` phase graph and verified end-to-end via
`backend/scripts/run_e2e_backend.py` (see **Local E2E** below) before any
frontend code assumed a shape.

## Deferred / not built (per the strict product rule)

XP, levels, rank, streaks, achievements, leaderboard, training missions,
Google/GitHub OAuth, voice/microphone, pitch-deck upload, a structured
deal calculator (amount/equity/valuation/Accept-Counter-Walk-away), export
report, video replay, fake analytics, fabricated recommendations, fake
score deltas, Three.js. The Deal Room is the real conversational
`{message, finalize}` contract, not the mockup's term-sheet UI. Retry
Coaching shows the real 3-field `{feedback, improved, remaining_gap}`
payload, not a fabricated 4-part breakdown.

## Responsive strategy

Desktop: fixed 260px sidebar, Arena's ~70/30 main/rail split via
`lg:grid-cols-[2fr_1fr]`. Mobile (`<768px`, Tailwind's `md`): sidebar
hidden, a fixed bottom tab bar takes over (44px+ hit targets); every
setup/battle/deal/score two-column layout collapses to a single column by
simply relying on normal DOM order (no `order-*` juggling) so content
always reads top-to-bottom sensibly on narrow screens. `AppShell`'s
`<main>` gets extra bottom padding on mobile so content never sits behind
the fixed tab bar.

## Motion strategy

Framer Motion: judge-card/difficulty-card selection, setup-stepper
progress line, question swap (`AnimatePresence mode="wait"`), Battle Log /
Deal message insertion, dimension-bar reveal, toast enter/exit, score-page
section reveal with a short stagger. `CountUpNumber` is a small isolated
`requestAnimationFrame` loop (torn down on unmount) for the two overall-
score hero numbers — not a general-purpose animation primitive. CSS
`transition-colors` handles hover/focus/press everywhere else.
`prefers-reduced-motion` is respected by `CountUpNumber` (renders the
final value immediately, no rAF loop at all) and by the `ThinkingState`
dot pulse (`motion-safe:animate-pulse`).

## Known limitations

- The default `"fake"` model alias (`app/ai/providers/fake.py`) answers every
  task, so a whole battle can be played by hand with it. The Playwright specs
  use `backend/scripts/run_e2e_backend.py` instead (see below), because they
  rely on that script's exact wording and scores.
- `PITCH_SCORING` and `DEAL_SCORING` are treated as fallback/defensive
  phases in the frontend's route guard — the backend normally never
  leaves a session sitting in either (both resolve synchronously within
  one API call; see `PHASE_16_RELIABILITY.md`). They're handled so a
  crash-stranded session still renders something sane instead of a blank
  page, not because they're expected in normal operation.
- History's status filter and the Dashboard/History row links are
  client-side over whatever page of results was already fetched
  (`limit=50` on History) — not a global server-side search, and the UI
  says so.

## Running locally

**Normal dev** (real Nemotron or whatever `MODEL_DEFAULT_ALIAS` your
`.env` sets):
```
docker compose up -d                 # Postgres/Mongo/Redis
cd backend && uvicorn app.main:app --reload
cd frontend && npm run dev
```
Requires `CORS_ALLOWED_ORIGINS=http://localhost:5173` in the repository root's `.env`.

**Deterministic local E2E** (no Modal, no real model calls):
```
cd backend && python -m scripts.run_e2e_backend
cd frontend && npm run dev
```
This starts the real FastAPI app with a task-aware scripted AI client
(`_E2EScriptedClient` in that script) standing in for the model — every
task (battle question, pitch scoring, retry feedback, deal negotiation,
deal scoring) gets a real, schema-correct canned response, so the entire
battle → score → retry → deal → finalize → report flow runs deterministically.
It uses the local Postgres/Mongo/Redis servers but its own data: databases
named `pitchfight_e2e` and Redis index 13, created on first use. Development
data is never touched.

## Running tests

```
cd frontend
npm run typecheck && npm run lint && npm run test && npm run build
npm run test:e2e        # Playwright — requires both servers above running
cd ../backend
python -m pytest -q
```

Frontend: 70 unit/component tests across 19 files. Playwright: one full
deterministic walkthrough (`e2e/full-flow.spec.ts`) — register → dashboard
→ full setup wizard → 6 battle rounds → score → retry → deal → finalize →
report → history → replay — run against `run_e2e_backend.py`. It is not
wired into an automated CI `webServer` block (both servers need
Postgres/Mongo/Redis already up, which is outside a test runner's
business to orchestrate) — run it manually per the steps above.

## Optional real-Nemotron smoke

`backend/scripts/test_live_end_to_end.py` (existing, from Phase 16) —
register → start simulation → one real answer, against the configured
provider. With `MODEL_DEFAULT_ALIAS=nemotron` (plus real
`MODAL_KEY`/`MODAL_SECRET`) that is the Modal-hosted Nemotron endpoint, which
makes real billed calls; with `fake` it is a free rehearsal. Manual only,
never runs in CI or in the Playwright suite. Run it as
`python -m scripts.test_live_end_to_end`; see its docstring.
