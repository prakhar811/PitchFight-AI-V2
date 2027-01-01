# PitchFight AI V2 — Frontend Screen Map

Status: **audit/design deliverable only** (Phase 17A). Every endpoint/payload below is read directly from the real backend (`backend/app/api/v1/routes/*.py`, `backend/app/schemas/*.py`) — nothing is guessed. Where a mockup shows a feature the backend cannot support, that is called out explicitly rather than silently implemented.

Canonical personas (fixed, exactly three): `skeptical_vc` → "The Skeptical VC", `technical_judge` → "The Technical Judge", `hackathon_judge` → "The Hackathon Judge". Canonical difficulty labels resolved from the mockups' inconsistent naming, mapped 1:1 to the real `Difficulty` enum: `PRACTICE` → **"Warm-Up"**, `JUDGE` → **"Challenger"**, `INVESTOR` → **"Boardroom"**.

Legend: **IMPLEMENT NOW** = build against real backend data. **DEFER** = mockup feature with no backend support; omit or replace per the note.

---

## 1. Landing

- **Purpose**: Marketing/entry page; convert a visitor into a registered founder.
- **Route**: `/`
- **User goal**: Understand the product in one glance, click through to auth.
- **Primary CTA**: "Start your pitch" → `/auth?mode=register`
- **Secondary CTA**: "Watch a demo" (DEFER — no demo video asset exists; omit or link to a static explainer section instead of a real video, until one is produced)
- **Backend dependencies**: None (fully static/marketing).
- **Required UI data**: None — all copy is static marketing content.
- **Major components**: `AppShell` (marketing variant, no sidebar), hero section, "how it works" 3-step section, judge-preview strip (use `01-avatar.png` × 3, static, no interactivity), footer.
- **Loading/error/empty state**: N/A (static page).
- **Reference image(s)**: `01-landing.png`.
- **Judge asset usage**: `01-avatar.png` for the 3-judge teaser row only.
- **Desktop layout**: Full-bleed hero photo (right) + headline/CTA (left), as in the reference.
- **Mobile adaptation**: Stack — headline/CTA first, hero photo becomes a shorter banner above the fold, 3-step section becomes single column.
- **IMPLEMENT NOW** (static shell) — the "Sample Scorecard: 82/100" widget in the hero is presentational marketing content with no live backend tie; keep it static/illustrative and label it clearly (not a real user's score).

## 2. Authentication

- **Purpose**: Register or sign in.
- **Route**: `/auth` (tab state for sign-in vs. create-account, not two routes)
- **User goal**: Get a valid session as fast as possible.
- **Primary CTA**: "Create account" / "Sign in"
- **Secondary CTA**: Toggle to the other tab; "Forgot password?" (DEFER — no password-reset endpoint exists in `auth.py`)
- **Backend dependencies**:
  - `POST /api/v1/auth/register` — body `{email, password}` (`UserCreate`; password min length 8) → `UserRead {id, email, created_at, updated_at}`, 201, or 409 if email taken, 422 if password too short.
  - `POST /api/v1/auth/login` — body `{email, password}` (`LoginRequest`) → `TokenResponse {access_token, token_type, expires_in}`, 200, or 401 on bad credentials.
- **Request payload(s)**: as above — email/password only.
- **Response data required**: JWT `access_token`; store it (see API-client section of the final report) and immediately call `GET /api/v1/auth/me` to hydrate the session user.
- **Local UI state**: active tab, form field values, client-side password-match validation (mirrors 06's "Passwords don't match" state).
- **Loading state**: button spinner + disabled form during the request.
- **Empty state**: N/A.
- **Error state**: 409 → "That email is already registered — sign in instead" (link to sign-in tab); 401 → "Incorrect email or password"; 422 → inline field error ("Password must be at least 8 characters").
- **Retry behavior**: user re-submits manually; no auto-retry.
- **Reference image(s)**: `06-auth.png`.
- **Judge asset usage**: None.
- **Desktop layout**: Split screen — photo/brand left, form right, as in the reference.
- **Mobile adaptation**: Photo becomes a short top banner (or is dropped entirely below ~400px height) with the form taking the full viewport.
- **DEFER**: "Continue with Google" / "Continue with GitHub" — no OAuth provider exists in `auth.py` (email/password JWT only). Do not render these buttons; do not fake a working OAuth flow.

## 3. Command Center

- **Purpose**: Authenticated home/dashboard.
- **Route**: `/dashboard`
- **User goal**: Decide what to do next (start a new simulation or resume history).
- **Primary CTA**: "Enter Arena" → Pitch Setup
- **Secondary CTA**: "View all" (history) → Pitch History
- **Backend dependencies**: `GET /api/v1/simulations` (paginated history, `limit`/`offset`) for "Recent battles"; `GET /api/v1/auth/me` for the greeting name.
- **Request payload(s)**: none beyond query params.
- **Response data required**: `SimulationHistoryResponse {items: SimulationHistoryItem[], limit, offset}` — each item has `id, pitch_id, startup_name, persona_type, difficulty, status, current_phase, final_score, started_at, completed_at`.
- **Local UI state**: none beyond pagination cursor for "recent battles" (show first 3–5).
- **Loading state**: skeleton rows for the recent-battles table (fixed row height, matches real row layout).
- **Empty state**: no history yet → "You haven't entered the arena yet" + primary CTA, not a table with fabricated rows.
- **Error state**: history fetch fails → inline "Couldn't load your recent battles" with a retry button; the rest of the dashboard (CTA, greeting) still renders.
- **Reference image(s)**: `02-command-center.png`.
- **Judge asset usage**: None directly (judges appear later in the flow).
- **Desktop/mobile**: Sidebar → bottom tab bar per Design System §33; stat cards reflow to 2-column then 1-column.
- **DEFER** (mockup-only, no backend support — see full ruling table below): XP bar, "Rank: Challenger", streak counter, "Personal best", "Daily challenge" with XP reward, "Continue training" session counter, "Next unlock: Level 8 required". **All omitted from V2's Command Center.** Replace with real, honest content: a welcome line, the real "recent battles" list, and the primary CTA. "Quick spar / Full pitch battle / Targeted practice" mode picker is also DEFER as three distinct *backend* modes (only one simulation flow exists) — but keep it conceptually as **B. presentational-only-if-safe**: it's fine to offer these as different *default framings* of the same real flow (e.g. "Quick spar" pre-selects Warm-Up difficulty) as long as they all route to the one real `POST /simulations` flow and never claim a duration/XP the backend doesn't track.

## 4. Pitch Setup

- **Purpose**: Create/select the pitch that will be battled.
- **Route**: `/arena/new/pitch`
- **User goal**: Provide enough structured pitch content to start a simulation.
- **Primary CTA**: "Continue to opponent selection" → step 2 (Judge Selection)
- **Secondary CTA**: "Use sample pitch" (fills the form with placeholder content — safe, presentational, no backend call)
- **Backend dependencies**: **Gap** — `backend/app/api/v1/routes/pitches.py` is currently an empty stub (`# TODO: Implement pitch create, read, and update endpoints`). The schemas already exist (`PitchCreate`, `PitchUpdate`, `PitchRead` in `app/schemas/pitch.py`) and the repository already exists (`PitchRepository`), but **no route exposes them yet.** This is a real, necessary gap for Phase 17B/C, not something to fabricate around: the frontend needs `POST /api/v1/pitches`, `GET /api/v1/pitches`, and ideally `GET/PATCH /api/v1/pitches/{id}` before this screen can persist anything.
- **Request payload(s) (once built)**: `PitchCreate {startup_name, problem, target_users, solution, why_ai?, traction?, competitors?, ask?}` — exactly the 8 fields, matching the mockup's form fields field-for-field (a strong existing alignment).
- **Response data required**: `PitchRead` with the new `id`, used as `pitch_id` in the next step's `POST /simulations`.
- **Local UI state**: form values, per-field character counts (backend has no max-length constraint on these `Text` columns, so client-side counters in the mockup are a UX choice, not a hard backend limit — keep them as soft guidance, not blocking validation), "Pitch readiness" checklist (derived client-side from which fields are non-empty — real, not fabricated, since it's just reflecting the same form state).
- **Loading state**: "Continue" button shows a saving spinner while the create/update call is in flight.
- **Empty state**: N/A (this screen *is* the empty-state entry point).
- **Error state**: 422 → inline field errors; 503/network → "Couldn't save your pitch — check your connection and try again."
- **Retry behavior**: safe to retry — creating a pitch is not part of the simulation state machine, no partial-state risk.
- **Reference image(s)**: `07-pitch-setup.png`.
- **Judge asset usage**: None (judge selection is the next screen).
- **Desktop layout**: 2-column form + right-side "Battle Brief" readiness panel.
- **Mobile adaptation**: 1-column form, readiness panel moves below the form (collapsible).
- **DEFER**: "Add your pitch deck" PDF upload — no backend endpoint or storage exists for pitch-deck files. Omit the control entirely for V2 rather than showing a non-functional upload button (a disabled/"coming soon" affordance is acceptable per **B** if product wants to signal roadmap, but it must not accept a file and pretend to do something with it).
- **Status**: **DEFER the screen's persistence until the Pitch API gap is closed**; the form/UI itself can and should be built once the gap is closed in an early Phase 17 slice (recommend folding a minimal pitch-CRUD route into Phase 17B "foundation" alongside the frontend auth wiring, since it blocks this screen entirely).

## 5. Judge + Difficulty Selection

- **Purpose**: Choose opponent persona and difficulty before starting.
- **Route**: `/arena/new/judge` (step 2 of the same wizard as Pitch Setup)
- **User goal**: Pick a judge and a pressure level.
- **Primary CTA**: "Enter the arena" / "Continue to ready check" → Ready Check
- **Secondary CTA**: "Back to pitch" (wizard back-nav)
- **Backend dependencies**: None to *list* personas — there is no `GET /judge-personas` endpoint today (**small, clearly-justified gap**: `JudgePersonaRead` schema and `JudgePersonaRepository` already exist; only a thin read route is missing). Given there are exactly 3 fixed, rarely-changing personas, V2 may safely **hardcode** the 3 persona cards' display copy client-side (name, description, focus tags) rather than block on a new endpoint — but the `persona_type` string sent to the backend must exactly match the seeded values (`skeptical_vc`, `technical_judge`, `hackathon_judge`). Recommend adding the trivial `GET /api/v1/judge-personas` route in Phase 17B anyway, so persona copy/active-status is server-driven rather than duplicated — low effort, removes a hardcoding smell.
- **Request payload(s)**: None on this screen (the actual `persona_type`/`difficulty` choice is submitted as part of `POST /simulations` on the *next* screen's confirmation, or held in local wizard state until then).
- **Response data required**: N/A here.
- **Local UI state**: selected `persona_type`, selected `Difficulty` enum value — held in the setup-wizard store until `POST /simulations` fires.
- **Loading/empty/error state**: N/A (static choices).
- **Reference image(s)**: `03-judge-selection.png`.
- **Judge asset usage**: `02-standing.png` per persona for the 3 selection cards.
- **Desktop layout**: 3-up card row + difficulty tile row + input-mode row + right "Battle Brief" summary, per reference.
- **Mobile adaptation**: Cards stack 1-up (swipeable carousel optional), difficulty tiles stack 1-up, Battle Brief moves to a bottom sheet or below the form.
- **DEFER**: "Input mode: Voice pitch / Text pitch" toggle — voice is out of scope for the current backend (text-only). Show **Text only**, no toggle at all (do not show a disabled "Voice" option that implies a feature exists — omit it cleanly per the brief's mockup-vs-reality rule).

## 6. Ready Check

- **Purpose**: Final review before committing to `POST /simulations`.
- **Route**: `/arena/new/ready`
- **User goal**: Confirm setup, then start.
- **Primary CTA**: "Start battle" → calls `POST /simulations`, then routes to the Live Arena.
- **Secondary CTA**: "Edit pitch" / "Change judge" (wizard back-nav)
- **Backend dependencies**: `POST /api/v1/simulations` — body `StartSimulationRequest {pitch_id, persona_type, difficulty}` → 201 `StartSimulationResponse {simulation: SimulationStateRead, judge_question: JudgeQuestionRead}`. Errors: 404 (pitch not found / not yours / unknown persona_type — all indistinguishable, by design, see the security note in the final report), 422 (invalid difficulty), 503/504 (model unavailable/timeout on the first AI call).
- **Request payload(s)**: as above, assembled from the wizard's accumulated local state.
- **Response data required**: `simulation.id` (route to `/arena/{id}`), `judge_question` (first question, to render immediately on arrival — no extra fetch needed after start).
- **Local UI state**: wizard summary (pitch fields, persona, difficulty) — pure echo of prior steps' local state, not a new fetch.
- **Loading state**: "Start battle" button shows "Entering the arena…" (product-native copy, not a generic spinner) while the call — which includes a real, potentially slow first AI call — is in flight.
- **Empty state**: N/A.
- **Error state**: 503/504 → "The judge is entering the arena… this is taking longer than usual. Your setup is saved — try again." (never a raw status code); 404 → "That pitch or judge couldn't be found — go back and check your setup."
- **Retry behavior**: safe to retry — `start_simulation` either fully succeeds (session created, first question generated) or the whole call fails before any simulation is usable; there's no partial state for the *user* to worry about (the one edge case — first-question AI failure leaving a session with no visible question — is a documented backend rough edge in `PHASE_16_RELIABILITY.md`; frontend should treat a 503/504 here as "nothing happened yet, try again" and not surface a simulation id).
- **Reference image(s)**: `08-ready-check.png`.
- **Judge asset usage**: `02-standing.png` (matches Judge Selection's card for continuity).
- **Desktop layout**: Judge portrait + brief (left/center) + pitch summary (right), per reference.
- **Mobile adaptation**: Stack — judge summary, then pitch summary, "Start battle" pinned as a sticky bottom bar.
- **DEFER**: "Battle rounds: 4 rounds" / "Estimated duration: 10–12 min" — the real constant is `MAX_BATTLE_ROUNDS = 6` (`simulation_workflow_service.py`); show the real number, and either compute a duration estimate honestly (e.g. "~15–20 min" based on 6 rounds) or omit the duration estimate rather than inventing precision the backend can't back up.

## 7. Live Battle Arena — text mode

- **Purpose**: The core pitch-battle loop.
- **Route**: `/arena/{simulationId}`
- **User goal**: Answer the judge's questions until the battle ends.
- **Primary CTA**: "Submit answer"
- **Secondary CTA**: "Pause" (client-side only — no backend "pause" concept, simply stop interacting; the simulation has no timeout that a pause needs to defend against), "End session" (DEFER as a distinct backend action — there's no "abandon" endpoint exposed via the API layer today, only `SimulationService.mark_abandoned` at the service layer with no route. Until that route exists, "End session" should just navigate away — the simulation remains ACTIVE/resumable server-side, which is honest behavior, not a regression).
- **Backend dependencies**: `GET /api/v1/simulations/{id}` (initial state on load/refresh), `GET /api/v1/simulations/{id}/conversation` (battle log), `POST /api/v1/simulations/{id}/answer` — body `AnswerActionRequest {answer, input_mode?}` → `AnswerActionResponse {simulation, judge_question?, pitch_scorecard?}`. When `pitch_scorecard` is present instead of `judge_question`, the battle just ended — route to Pitch Scorecard.
- **Request payload(s)**: `{answer: string}` (never send `input_mode` — text-only, per §5's DEFER).
- **Response data required**: updated `SimulationStateRead` (phase, round count, `active_attack_tag`, `attack_attempts`, `completed_attack_tags`), plus either the next `JudgeQuestionRead` or the `pitch_scorecard`.
- **Local UI state**: response textarea content, word count, submit-in-flight flag.
- **Loading state**: "Judge is thinking" state (Design System §26) while `POST /answer` is in flight — this is the dominant loading state of the whole product.
- **Empty state**: N/A (always has at least the opening question).
- **Error state**: 409 (wrong phase/completed) → should not normally be reachable from this screen's own actions, but if it happens (e.g. stale tab after completing in another tab), redirect to the simulation's current real state; 502/503/504 → product-native copy ("The judge is having trouble responding — your answer is saved, try again"), matching the documented reliability contract that the founder's answer already persisted durably before the failing AI call.
- **Retry behavior**: **safe** — resubmitting the same or a refined answer after a failure is explicitly supported by the backend's design (`PHASE_16_RELIABILITY.md`); the UI should re-enable the composer with the answer text still present (don't clear the textarea on failure).
- **Reference image(s)**: `09-arena-text.png` (primary functional reference, per instructions), `04-arena-voice-reference.png` (composition-only — do not implement voice/mic UI from it).
- **Judge asset usage**: `03-desk.png`.
- **Desktop layout**: 2-column (stage 70% / rail 30%) per Design System §23.
- **Mobile adaptation**: Single column — stage, then response composer, then a collapsible Battle Log/Pitch Notes accordion below (per §33).
- **IMPLEMENT NOW** in full — this is the best-covered screen in the whole reference set relative to the real API.

## 8. Judge Thinking / loading state

- **Purpose**: Communicate "an AI call is in flight" everywhere one can occur (not a standalone route — a state, not a screen).
- **Route**: N/A — overlays/replaces the relevant panel within Arena, Retry, Deal Room, or the Ready Check "Start battle" button.
- **User goal**: Understand the product hasn't frozen.
- **Backend dependencies**: none directly — this state is driven by the *pending* status of whichever call is in flight (`POST /answer`, `/retry`, `/deal`, or `/simulations`).
- **Required UI data**: judge name/portrait (already known from simulation state), a short task-specific line ("analyzing your answer" / "preparing a follow-up" / "reviewing your pitch" / "considering your terms").
- **Local UI state**: elapsed-time-aware copy is optional (e.g. swap to "Still working — the judge is thinking it through" past ~8s) to reassure on a slow/cold-start call, matching the reliability doc's cold-start note.
- **Loading state**: this *is* the loading state (see Design System §26).
- **Error state**: transitions directly to the calling screen's error state (§7/9/11) on failure/timeout.
- **Reference image(s)**: `10-arena-thinking.png`.
- **Judge asset usage**: `03-desk.png` (same as Arena, since it's the same panel mid-state).
- **IMPLEMENT NOW.**

## 9. Retry Coaching

- **Purpose**: Optional coaching pass on one answer after the battle ends, before scoring settles into history.
- **Route**: `/arena/{simulationId}/retry`
- **User goal**: Improve one answer with AI feedback, or skip.
- **Primary CTA**: "Submit improved answer"
- **Secondary CTA**: "Skip retry" → Pitch Scorecard (or Deal Room if already unlocked)
- **Backend dependencies**: `POST /api/v1/simulations/{id}/retry` — body `RetryActionRequest {original_answer, retry_answer}` → `RetryActionResponse {simulation, feedback: RetryFeedbackRead}`. Only valid while `current_phase == RETRY`; 409 otherwise.
- **Request payload(s)**: the founder must supply which prior answer they're retrying (`original_answer`) — the frontend sources this from the already-fetched conversation log (let the user pick a battle answer to retry, e.g. the one the UI locally identifies as shortest/weakest, or let them choose from a small list — this is a client-side convenience choice, not backend-driven).
- **Response data required**: `RetryFeedbackRead {feedback, improved, remaining_gap}`.
- **Local UI state**: selected original answer, retry answer textarea.
- **Loading state**: Judge Thinking (§8) variant, "reviewing your retry".
- **Empty state**: N/A.
- **Error state**: 409 → shouldn't be reachable from normal navigation (phase already moved on); redirect to current state. 502/503/504 → standard product-native copy.
- **Retry behavior**: resubmitting is safe — retry never advances phase or round count, it's purely additive coaching (see Design System §27).
- **Reference image(s)**: `11-retry-coaching.png` — **simplify per Design System §27**, do not build the 4-bar sub-score breakdown or 4-part structured coach card shown; the real payload is `feedback` (string) + `improved` (bool) + `remaining_gap` (string|null) only.
- **Judge asset usage**: `01-avatar.png` (small, inline with the question being retried).
- **Desktop/mobile**: single-column card, no complex layout needed given the simplified data model.
- **IMPLEMENT NOW**, simplified.

## 10. Pitch Scorecard

- **Purpose**: Show the deterministic PITCH scorecard once the battle ends.
- **Route**: `/arena/{simulationId}/score` (or rendered inline as the Arena's terminal state — either is fine; a distinct route is cleaner for back/forward nav and sharing)
- **User goal**: Understand how they did, decide whether to negotiate a deal.
- **Primary CTA**: "Enter negotiation" (if `deal_status === "AVAILABLE"`) or "Finish" → `POST /complete` directly (pitch-only path)
- **Secondary CTA**: "Retry a weak answer" (→ Retry Coaching, if still in `RETRY` phase and not yet used)
- **Backend dependencies**: `GET /api/v1/simulations/{id}/scorecards` → `ScorecardListResponse {pitch, deal, final}` (only `pitch` populated at this point); `GET /api/v1/simulations/{id}` for `deal_status`/`current_phase` to decide which CTA to show.
- **Request payload(s)**: none (read-only screen); the "Finish"/"Enter negotiation" buttons trigger the *next* screen's mutations, not this one's.
- **Response data required**: `ScorecardRead {overall_score, overall_label, rubric_version, dimensions: {clarity, problem_understanding, market_awareness, differentiation, business_model, objection_handling}, strengths, weaknesses, feedback}` — this is the **best-aligned screen in the entire reference set**; every dimension row in `13-pitch-scorecard.png` maps 1:1 to a real `CriterionResult`.
- **Local UI state**: none beyond animation-trigger flags (count-up, bar fill).
- **Loading state**: skeleton hero number + 6 skeleton dimension rows, sized to match the real layout (no jank on data arrival).
- **Empty state**: if scorecards fetch returns `pitch: null` (shouldn't happen once this screen is reachable, but defensively), show a "Scoring in progress" state rather than a blank/broken layout.
- **Error state**: fetch failure → "Couldn't load your scorecard" + retry.
- **Reference image(s)**: `13-pitch-scorecard.png`.
- **Judge asset usage**: `04-verdict.png` in the "Judge verdict" panel.
- **Desktop layout**: hero score + dimension list (left/main) + judge-verdict panel (right), per reference.
- **Mobile adaptation**: hero score full-width, dimension rows stack (label+score row, full-width bar below), judge-verdict panel moves below dimensions.
- **DEFER**: "Your next 2 moves" as a numbered structured mission list — replace with the real `feedback`/`weaknesses` text (Design System §30). "Deal Room Unlocked" banner is **IMPLEMENT NOW** — it maps exactly to `deal_status === "AVAILABLE"`, computed server-side by the workflow service's real ≥40-point threshold.

## 11. Deal Room

- **Purpose**: Optional negotiation phase.
- **Route**: `/arena/{simulationId}/deal`
- **User goal**: Negotiate terms in free-text with the judge, then finalize.
- **Primary CTA**: "Send" (negotiate) and a separate, clearly distinct "Finalize negotiation" action.
- **Secondary CTA**: none required (there's no backend "walk away" distinct from simply finalizing or navigating away).
- **Backend dependencies**: `POST /api/v1/simulations/{id}/deal` — body `DealActionRequest {message, finalize}` → `DealActionResponse {simulation, judge_response?, deal_scorecard?, final_scorecard?}`. First call while `current_phase == RETRY` (requires `deal_status == AVAILABLE`) transitions into `DEAL`; subsequent calls continue it; `finalize: true` on any call scores the deal and completes the simulation in one round trip.
- **Request payload(s)**: `{message: string, finalize: boolean}`.
- **Response data required**: updated `simulation` (phase/status), `judge_response {response, negotiation_tag?}` for each turn, and — only on the finalizing call — `deal_scorecard`/`final_scorecard`, at which point route to the Final Battle Report.
- **Local UI state**: message composer, local transcript (mirrors the real conversation-event stream but can render optimistically before the next `GET /conversation` refetch).
- **Loading state**: Judge Thinking (§8) variant, "considering your terms".
- **Empty state**: on first entry, show the judge's implicit opening context (there's no separate "opening offer" event — the first `judge_response` comes back from the founder's first message) — do not fabricate a pre-populated "opening offer" card before any message has been sent.
- **Error state**: 409 (deal not available / wrong phase) → shouldn't be reachable via normal nav; 502/503/504 during finalize is the highest-stakes failure case in the whole product — must clearly communicate "your negotiation message was saved; finalizing failed, try again" (per the reordering fix in Phase 16: a failed finalize leaves the simulation safely back in `DEAL`, never stranded).
- **Retry behavior**: safe, per the Phase 16 reliability fix — re-attempting "Finalize" after a scoring failure is explicitly supported.
- **Reference image(s)**: `12-deal-room.png` — **reinterpreted, not copied**, per Design System §28: no funding-amount/equity-%/valuation-calculator UI, no Accept/Counter/Walk-away structured buttons. Build a conversational negotiation UI instead.
- **Judge asset usage**: `03-desk.png` (consistent with Arena).
- **Desktop layout**: transcript (main) + composer (bottom or side panel).
- **Mobile adaptation**: full-width transcript, sticky-bottom composer.
- **DEFER**: the entire structured term-sheet model (funding amount, equity %, implied valuation, Accept/Counter/Walk-away) — no backend field represents any of this today; scoring is dimension-based (anchoring/evidence/concession-control/alternatives/value-articulation/closing) from the free-text transcript, not from parsed numeric terms.

## 12. Final Battle Report

- **Purpose**: Terminal summary once `COMPLETED`.
- **Route**: `/arena/{simulationId}/report` (or the same route as Pitch Scorecard, keyed by `current_phase === COMPLETED`)
- **User goal**: See the final outcome, decide to rematch or return home.
- **Primary CTA**: "Rematch" → Pitch Setup (pre-filled with the same pitch, new simulation)
- **Secondary CTA**: "Back to dashboard" → Command Center
- **Backend dependencies**: `GET /api/v1/simulations/{id}` (status/phase confirmation), `GET /api/v1/simulations/{id}/scorecards` (`final` populated, plus `pitch`/`deal` if applicable).
- **Request payload(s)**: none (read-only).
- **Response data required**: `ScorecardRead` for `final` — `overall_score`, `overall_label`, `basis` (`"PITCH_ONLY"` or `"PITCH_AND_DEAL"`), `dimensions` (for FINAL, this is the pitch/deal weighted-contribution breakdown, e.g. `{"pitch": {score, weight: 60}, "deal": {score, weight: 40}}` — a different shape than PITCH/DEAL's founder-dimension breakdown; render it as "Pitch contributed X at 60% weight, Deal contributed Y at 40% weight" when `basis == PITCH_AND_DEAL`, or simply the pitch score alone when `PITCH_ONLY`).
- **Local UI state**: none beyond animation triggers.
- **Loading state**: skeleton hero + skeleton breakdown card.
- **Empty state**: N/A (only reachable once `COMPLETED`).
- **Error state**: fetch failure → retry affordance.
- **Reference image(s)**: `05-final-battle-report.png`.
- **Judge asset usage**: none required (could reuse `04-verdict.png` of the primary judge for continuity, optional).
- **Desktop layout**: hero score/headline (left) + achievement/level panel (right) → **achievement/level panel is DEFER**, replace with the real `basis` breakdown described above; "Where you stand" dimension bars reuse the Pitch Scorecard's real PITCH dimensions (§10) for continuity, plus the deal dimensions if `basis == PITCH_AND_DEAL`; "Judge's take" reuses `04-verdict.png` + real `feedback`/strengths/weaknesses text.
- **Mobile adaptation**: fully stacked, same reflow pattern as Pitch Scorecard.
- **DEFER**: "Achievement Unlocked: Objection Breaker +180 XP", "Level 07 • Challenger, 2,630/3,000 XP", "Your next mission" 5-minute-drill card, "Review key moments" video-style timestamp scrubber (no video/audio recording exists in the backend at all — text only), "Export report" button (no export endpoint exists — omit or mark "coming soon", never generate a fake PDF client-side and call it official).

## 13. Pitch History

- **Purpose**: List all of a user's past/active simulations.
- **Route**: `/history`
- **User goal**: Find and reopen a past simulation.
- **Primary CTA**: click a row → Simulation detail (state/report + replay)
- **Secondary CTA**: "Enter Arena" (start a new one) as an empty-state or persistent header action.
- **Backend dependencies**: `GET /api/v1/simulations?limit=&offset=` → `SimulationHistoryResponse`.
- **Request payload(s)**: query params only.
- **Response data required**: `SimulationHistoryItem[]` — see §3 for fields.
- **Local UI state**: pagination (`limit`/`offset`), optional client-side filter by status/persona (no backend filter params exist beyond pagination — filtering is client-side over the fetched page, or simply not offered until a backend filter is added).
- **Loading state**: skeleton table rows.
- **Empty state**: "No pitches yet — start your first battle" + CTA.
- **Error state**: "Couldn't load your history" + retry.
- **Reference image(s)**: derived from `02-command-center.png`'s "Recent battles" table pattern (no dedicated history-screen mockup was provided; reuse that component at full-page scale).
- **Judge asset usage**: `01-avatar.png` per row (small, identifying the opponent).
- **Desktop layout**: table (Date, Startup, Judge, Difficulty, Status, Final score).
- **Mobile adaptation**: table becomes a stacked card list, one card per simulation.
- **IMPLEMENT NOW.**

## 14. Battle Replay / Conversation Replay

- **Purpose**: Read-only replay of a past (or currently active, for resuming) simulation's full conversation.
- **Route**: `/history/{simulationId}` (or `/arena/{simulationId}` if still `ACTIVE`, redirecting into the live Arena instead of a replay view)
- **User goal**: Review what was said, in order.
- **Primary CTA**: none required beyond navigation back to History/Dashboard.
- **Secondary CTA**: "Rematch" if `COMPLETED` (same as Final Battle Report).
- **Backend dependencies**: `GET /api/v1/simulations/{id}` (state/summary header), `GET /api/v1/simulations/{id}/conversation` → `ConversationReplayResponse {simulation_id, events: ConversationEventRead[]}`, `GET /api/v1/simulations/{id}/scorecards` (to show final results alongside the replay).
- **Request payload(s)**: none (read-only).
- **Response data required**: `ConversationEventRead {sequence, phase, event_type, role, content, round, input_mode, metadata, created_at}` — ordered by `sequence`; never expose a raw Mongo ObjectId (the API never returns one — `event_id` is a plain UUID string internally and isn't even part of the response schema).
- **Local UI state**: none (fully server-driven), except perhaps a collapse/expand toggle per log section (Pitch / Follow-ups / Negotiation).
- **Loading state**: skeleton timeline (a handful of placeholder log entries).
- **Empty state**: shouldn't occur (every simulation has at least an opening question event) — if it does, show "No conversation recorded" rather than a blank panel.
- **Error state**: fetch failure → retry.
- **Reference image(s)**: derived from the Battle Log component seen in `09-arena-text.png`/`10-arena-thinking.png`, rendered full-page and fully static (no "LIVE" states, no composer).
- **Judge asset usage**: `01-avatar.png` inline per judge turn.
- **Desktop layout**: single-column timeline, optionally with the final scorecard summary pinned in a side panel.
- **Mobile adaptation**: single-column timeline (already mobile-friendly by nature).
- **IMPLEMENT NOW.**

---

## Mockup-only feature classification (summary table)

| Feature (source mockup) | Classification | Disposition |
|---|---|---|
| XP, levels, "Rank", streaks | C. DEFER | No backend concept exists; omit entirely from V2 nav/dashboard/report. |
| Achievements ("Objection Breaker" unlock) | C. DEFER | No backend concept; omit. |
| Leaderboard | C. DEFER | No backend concept; omit nav item entirely. |
| "Training missions" / drills | C. DEFER | No backend concept; omit. |
| Google / GitHub OAuth | C. DEFER | Only email/password JWT auth exists; do not render the buttons. |
| Voice mode / microphone / "judge is analyzing your voice" | C. DEFER | Backend is text-only; use `09-arena-text.png` as the functional reference, ignore `04`'s mic UI per explicit instruction. |
| Pitch-deck PDF upload | C. DEFER | No storage/endpoint exists; omit or clearly mark "coming soon" without accepting files. |
| Structured deal terms (amount/equity/valuation calculator, Accept/Counter/Walk-away) | C. DEFER | Backend negotiation is free-text only; reinterpret Deal Room as a conversational UI. |
| Retry's 4-bar sub-score coaching card | C. DEFER | `RetryFeedbackOutput` has no per-dimension scores; show the real 3-field payload only. |
| "Export report" | C. DEFER | No export endpoint; omit or mark "coming soon". |
| "Review key moments" video scrubber | C. DEFER | No audio/video is ever recorded; text transcript only (Conversation Replay screen covers this need honestly). |
| "Your next 2 moves" numbered mission list | C. DEFER | Replace with real `feedback`/`weaknesses` text, framed generically. |
| Fixed "4 rounds" / "Round X of 4" | Resolved inconsistency, not a defer | Use the real `MAX_BATTLE_ROUNDS = 6` everywhere. |
| "Deal Room Unlocked" gate | **A. IMPLEMENT NOW** | Maps exactly to real `deal_status === "AVAILABLE"`. |
| 6-dimension pitch scorecard breakdown | **A. IMPLEMENT NOW** | Matches `PITCH_DIMENSION_WEIGHTS` keys exactly — the strongest mockup/backend alignment found. |
| "Judge is thinking" animated state | **A. IMPLEMENT NOW** | Pure loading-state UX, no fabricated data. |
| "Quick spar / Full battle / Targeted practice" mode picker | B. PRESENTATIONAL ONLY IF SAFE | Fine as different entry framings of the one real flow, never as distinct backend modes with fake durations/XP. |
| "Use sample pitch" | B. PRESENTATIONAL ONLY IF SAFE | Client-side form-fill convenience, no backend call, no fabricated persistence. |
