# PitchFight V1 — Workflow & Data Inventory

Analysis of the preserved V1 implementation under `legacy/` (plus frontend read-only inspection). This is **not** a V2 schema.

**Sources of truth for runtime behavior:** Python modules in `legacy/core/` and `legacy/app.py`. Several JSON files under `legacy/config/` exist but are **not imported** by the running app (see §16).

---

## 1. Executive Summary

V1 is a single-process Gradio/FastAPI app that runs a **pitch pressure arena** in memory.

A founder enters a startup idea (typed quick pitch, advanced form, demo sample, or spoken pitch). The app structures that idea into a **founder brief** (eight fields). The founder picks a **judge persona** and a **difficulty profile**, then fights a multi-round Q&A battle. After they end the battle, V1 produces a **six-dimension pitch scorecard**, a **judge verdict**, and optionally a **retry-weakest-question drill**. If the verdict allows it, the **same session** continues into a **deal/negotiation** phase, then a **deal scorecard** and a **combined pitch+deal readout**.

Main flow as implemented:

```text
Landing
→ Start method (text vs voice)
→ Founder briefing (Quick Pitch | Advanced Briefing | Voice Pitch)
→ Judge + difficulty selection
→ Pitch battle (rounds, attack tags)
→ Pitch scorecard + judge verdict
→ Retry weakest question (optional training drill)
→ Deal negotiation (if verdict allows)
→ Deal scorecard + combined founder readout
```

**Live state lives in a process-global Python dict** (`session_manager.SESSIONS`). Optional MongoDB is best-effort background copy only, off by default. The app does **not** require PostgreSQL, Redis, users, or object storage.

---

## 2. Complete User Flow

The V1 UI files named below as `frontend/...` are now in `frontend/legacy-v1/`.

Frontend screens (`frontend/index.html` / `frontend/script.js`): `landing` → `startMethod` → (`voicePitch` / `voiceConfirm`) → `setup` → `battle` → `scorecard` → (`deal`) → `dealScorecard`.

### 2.1 Landing

- **User:** Enters the arena.
- **Input:** None.
- **Backend:** `GET /health` (status only).
- **AI:** None.
- **State:** Frontend `state` object initialized; no session yet.

### 2.2 Start method

- **User:** Chooses text briefing vs voice pitch (`frontend/script.js` `startMode`: `"text"` | `"voice"`).
- **Input:** UI-only.
- **Backend:** None yet.

### 2.3 Founder briefing — three entry paths

#### Quick Pitch

- **User:** Types free-form pitch; clicks “Structure My Pitch”.
- **Input:** `pitch_text`.
- **Backend:** `POST /api/structure-pitch` → `handle_structure_pitch`.
- **AI:** Nemotron extracts JSON `startup_context` (8 fields). On failure, regex/heuristic `_structure_pitch_local_fallback`.
- **Derived:** `calculate_structure_confidence` (deterministic score/label/missing fields). **Not** taken from the model.
- **User then:** Reviews/edits the 8 fields in the brief preview, then starts battle.

#### Advanced Briefing

- **User:** Fills the eight startup fields directly (same names as structured brief).
- **Input:** Form fields; no structure-pitch API required.
- **AI:** None unless they also use Structure / sample / voice.

#### Voice Pitch

- **User:** Records opening pitch audio (setup or dedicated voice screen).
- **Input:** Base64 audio (`audio` / `audio_base64`, `audio_format`).
- **Backend:** `POST /api/voice-pitch` → `voice_handler.process_voice_pitch`.
- **AI:** NVIDIA Nemotron Omni (audio in) → transcript + extracted 8 fields + delivery observations.
- **State:** Frontend `pendingVoicePitch`; later copied onto session as `voice_pitch` **without audio**.
- **User then:** Confirms/edits transcript and fields, then starts battle.

#### Demo founder

- **User:** “Load Demo Founder”.
- **Backend:** `POST /api/load-sample` → hardcoded EventRadar AI from `legacy/core/samples.py` (not `sample_startups.json`).

### 2.4 Judge / difficulty selection (setup screen)

- **User:** Selects persona (`hackathon_judge` default) and difficulty (`practice` default).
- **Input:** `persona`, `difficulty_profile` (also sent as `difficulty` for compat).
- **Backend:** Still no session until start.

### 2.5 Start battle

- **User:** Starts the fight.
- **Input (`POST /api/start-session`):** `startup`, `persona`, `difficulty_profile`, `input_mode`, `mode` (`pitch_battle`), `model_mode` (`premium_nvidia`), optional `voice_pitch`.
- **Backend:** `session_manager.create_session`; stores extra keys on the session dict; `battle_flow.init_opening_state`.
- **AI:** `model_router.generate_opponent_response` for opening question. Mock opening from `OPENING_MESSAGES` if model fails.
- **Result:** `session_id`, round 1, `attack_tag`, `ai_message`, pressure labels, `answer_hint`.
- **Optional persist:** `session_repository.save_session` if Mongo enabled.

### 2.6 Pitch battle rounds

- **User:** Types or speaks an answer.
- **Voice answer:** `POST /api/voice-turn` → pending transcript → user confirms → `POST /api/chat-round` with `user_message` + `voice_turn_id`.
- **Text answer:** `POST /api/chat-round` with `user_message`.
- **Backend (deterministic):** classify answer quality; decide follow-up vs next attack tag; increment `round`.
- **AI:** Next judge question (mock follow-ups if model fails).
- **State:** User + assistant entries appended to `history`. Soft limit at `MAX_ROUNDS` (default 6); user **can continue**.
- **End:** User clicks end battle (`POST /api/end-battle`), not an automatic hard stop at 6.

### 2.7 Pitch scorecard + verdict

- **Backend:** `generate_claim_based_scorecard` then `build_judge_verdict`.
- **AI:** Primary path scores 6 dimensions from full Q&A; second call writes coaching / `score_explanation`. Local claim scoring if model fails.
- **Result:** Scorecard JSON stored as `session["latest_scorecard"]`; verdict as `session["judge_verdict"]`.
- **Voice:** Optional `voice_delivery` summary attached if voice was used.

### 2.8 Retry weakest question (optional)

- **Start:** `POST /api/retry-weakest-question/start` using `score_explanation.answer_to_retry`.
- **Submit:** `POST /api/retry-weakest-question/submit` with `retry_answer`.
- **AI:** Compare old vs new answer (or local heuristic).
- **Important:** API returns `scorecard_unchanged: true` and a **projection**. `apply_retry_to_scorecard` exists but is **never called**. Original scorecard is not overwritten on the live evaluate path. UI copy: “Training projection only”.

### 2.9 Deal negotiation (gated)

- **Gate:** `judge_verdict.can_continue_to_deal`. Hackathon persona is typically `verdict_only` (no deal) except Practice mode, which forces mentorship deal practice.
- **Start:** `POST /api/start-deal-phase` on the **same** `session_id`.
- **Rounds:** `POST /api/deal-round` (text or voice). Adaptive length: ~3–6 founder replies, not a named V2 stage machine.
- **End:** `POST /api/end-deal` → deal scorecard + combined readout.

### 2.10 Reset

- `POST /api/reset-session` deletes the in-memory session. Does **not** delete a Mongo document if one was written.

---

## 3. Founder / Pitch Data

Canonical eight-field brief (`_STARTUP_CONTEXT_FIELDS` in `api_handlers.py`; same keys in `samples.py`, voice extraction, Mongo `startup_context`):

| Field | Meaning | Source | Required? | User/AI/Derived | Used Where? |
|---|---|---|---|---|---|
| `name` | Startup name | User / AI extract / sample | Soft (empty allowed) | User or AI | Persona prompts, scoring, deal context, UI |
| `problem` | Problem statement | Same | Soft | User or AI | Battle prompts, scoring, deal |
| `target_users` | Who it is for | Same | Soft | User or AI | Prompts, scoring |
| `solution` | What the product does | Same | Soft | User or AI | Prompts, scoring |
| `why_ai` | Why AI is needed | Same | Soft | User or AI | Technical/hackathon attacks, scoring |
| `traction` | Proof / validation | Same | Soft | User or AI | Scoring, deal context, verdict |
| `competitors` | Alternatives named | Same | Soft | User or AI | Market/differentiation scoring |
| `ask` | What they want | Same | Soft | User or AI | Deal type inference, opening offer |

**Related, not extra startup columns:**

| Field | Meaning | Source | Required? | User/AI/Derived | Used Where? |
|---|---|---|---|---|---|
| `pitch_text` / `lastStructuredPitchText` | Raw typed pitch | User | For structure API | User | Structure-pitch only; not stored on session |
| `brief_summary` | One-line summary | AI or first sentences | No | AI / derived | UI after structure |
| `missing_fields` | Empty brief fields | Deterministic | No | Derived | UI hints |
| `confidence` / `confidence_score` / `confidence_reasons` | Structure completeness | `calculate_structure_confidence` | No | Derived | UI; **not** on session object |
| `voice_pitch.transcript` | Spoken opening | Omni | If voice entry | AI | Session + Mongo `voice_pitch_entry` |
| `voice_pitch.delivery_observations` | Fillers, pace, clarity, etc. | Omni + local filler count | If voice | AI / derived | Scorecard `voice_delivery` |
| `voice_pitch.extraction_confidence` | Model’s extraction confidence | Omni | If voice | AI | Session / Mongo |

**Raw vs structured:** Quick/voice paths produce structured fields from raw text/audio. Advanced path **is** the structured object. User can edit all eight fields before `start-session`. After start, `session["startup"]` is the frozen brief used by battle, scoring, and deal.

**What later logic actually uses:** The eight fields (especially `ask`, `traction`, `name`, `problem`, `solution`, `why_ai`) plus battle `history`. Raw `pitch_text` is **not** kept on the session. There is no separate `market` or `moat` founder field; those appear as **attack tags** / scoring dimensions, not pitch columns.

**Claims:** Not stored as a founder document. `claim_extractor.extract_concrete_signals(session)` scans `history` (and optionally startup text) at score time and produces lists (`numbers`, `competitors`, `revenue_signals`, …). Ephemeral unless copied into `scorecard.concrete_signals_summary`.

---

## 4. Judge Persona System

**Persona and difficulty are separate.** Persona = who attacks and which attack-tag list. Difficulty = language, coaching tone, and scoring calibration.

### Personas (runtime IDs)

Hardcoded in `attack_tags.py`, `persona_builder.py`, `api_handlers.OPENING_MESSAGES`. `legacy/config/personas.json` has richer character cards (**Morgan Vale / Dr. Priya Nair / Jordan Keane**) but **is not loaded**. Runtime display names are generic (`"Skeptical VC"`, etc.).

| ID | Runtime label | Attack focus (code) | Opening mock tag |
|---|---|---|---|
| `skeptical_vc` | Skeptical VC | Market, moat, retention, revenue, first 100, why now, competition, defensibility | Market Size |
| `technical_judge` | Technical Judge | AI justification, architecture, scale, latency, data, failure, simpler alt, feasibility | AI Justification |
| `hackathon_judge` | Hackathon Judge | Novelty, demo, MVP, user pain, AI load-bearing, backyard fit, impact, memorability | User Pain |

### Difficulty profiles (`legacy/config/judge_settings.json`, **is** loaded)

| ID | UI label | What it changes |
|---|---|---|
| `practice` | Practice Mode | Plain language, jargon banned, gentler floors, practice score nudge, deal usually allowed as mentorship |
| `judge` | Judge Mode | Hackathon-like questions; mid calibration |
| `investor` | Investor Mode | Allows jargon; harder floors; VC-style instruction |

Aliases (`easy`→practice, `high`→judge, `vc`→investor, …) in `judge_settings.normalize_difficulty`.

| Concept | Values | What it changes |
|---|---|---|
| `persona` | `skeptical_vc`, `technical_judge`, `hackathon_judge` | Attack tags, opening question, system prompt focus, deal-type default, verdict deal eligibility |
| `difficulty_profile` | `practice`, `judge`, `investor` | Question wording, pressure **display** labels, scoring calibration, practice nudge, deal unlock in practice |
| `model_mode` | typically `premium_nvidia` (frontend hardcoded) | Router/provider; not a product mode |
| Battle phase (derived) | `explore` / `pressure` / `close` | Display pressure label only (rounds 1–3 / 4–6 / 7+) |
| Round pressure (derived) | Medium / High / Extreme | UI label from round number, **not** difficulty JSON |

Inference: NVIDIA Nemotron via `nvidia_client` / `model_router`. MiniCPM / vision / whisper are stubs (`not_configured`).

---

## 5. Pitch Battle Session

Live object is a **mutable dict** in `SESSIONS[session_id]`.

| Item | Classification | Notes |
|---|---|---|
| `session_id` | PERMANENT (candidate) | UUID |
| `startup` | PERMANENT (candidate) | 8-field brief |
| `persona` | PERMANENT (candidate) | Judge id |
| `difficulty` / `difficulty_profile` / `difficulty_label` | PERMANENT (candidate) | Profile + display label |
| `input_mode` | PERMANENT (candidate) | `text` \| `voice` |
| `mode` | PERMANENT (candidate) | `pitch_battle` |
| `model_mode` | TEMPORARY / config-ish | Inference routing |
| `round` | TEMPORARY | Integer counter (starts 1; incremented on each chat-round) |
| `history` | PERMANENT (candidate) | Q&A list (see §7) |
| `battle_state` | TEMPORARY | `tag_attempts`, `tag_outcomes`, `completed_tags`, last quality/action |
| `voice_pitch` | PERMANENT (candidate) if used | Transcript + delivery; **no audio** |
| `pending_voice_turns` | TEMPORARY | Unconfirmed voice answers |
| `confirmed_voice_turns` | TEMPORARY / optional history | Confirmed voice metadata |
| `latest_scorecard` | PERMANENT (candidate) | After end-battle |
| `judge_verdict` | PERMANENT (candidate) | After end-battle |
| `retry_drills` | PERMANENT (candidate) if used | Dict keyed by `retry_id` |
| `deal_phase_active` | TEMPORARY | Flag |
| `deal_phase_id` | PERMANENT (candidate) | UUID when deal starts |
| `deal_type` | PERMANENT (candidate) | From verdict |
| `deal_context` | DERIVED then stored | Ask, opening offer, pitch overall, etc. |
| `deal_round` | TEMPORARY | Counter |
| `deal_history` | PERMANENT (candidate) | Negotiation log |
| `deal_scorecard` | PERMANENT (candidate) | After end-deal |
| `combined_scorecard` | DERIVED then stored | 60/40 mix |

**Not in backend session:** combo meter, frontend `conversationLog` / `battleLog` (UI copies), `battleConfidencePct`, briefing confidence. Frontend `state.sessionId` is the handle.

**Pressure / focus:** `attack_tag` on last assistant message + `battle_state`. `confidence` as a battle meter is UI-only (`battleConfidencePct`).

---

## 6. Battle Rounds / Stage Logic

- **How many rounds?** Soft cap `MAX_ROUNDS` env, default **6**. User may continue past 6 (`soft_round_limit_reached`); battle ends when they call `end-battle`.
- **Next attack:** Rule-based (`battle_flow.decide_next_judge_action`), **not** a free-form LLM planner.
  - Answer `strong` → mark tag resolved, pick unused tag.
  - Weak/partial/non_answer → same tag up to `MAX_ATTEMPTS_PER_ATTACK_TAG = 2`.
  - Then `move_after_limit`, mark unresolved.
- **Attack categories:** Persona-specific strings (e.g. User Pain, Novelty, MVP Strength, AI Load-Bearing). V1 does **not** use a tag named `Model` or `Objections`. “Objections” in the product sense maps to scoring dimension `objection_handling`. “Model” in UI language maps roughly to **AI Justification / AI Load-Bearing**.
- **Judge adaptation:** Yes, but **Socratic tag pacing + last 6 history turns in the prompt**, not a learned policy. Answer quality is **regex/heuristic**, no extra model call.
- **Carried between rounds:** Full `history`, `battle_state`, startup, persona, difficulty.
- **Round complete:** One user message processed + new assistant question appended (until user ends).
- **Battle end:** Explicit `end-battle`.

**V1 does not use V2-style stage names** `ANALYSIS` / `FOLLOW_UP` / `CHALLENGE`. Closest labels:

- `battle_phase`: `explore` | `pressure` | `close` from **round number only**.
- `judge_action`: `opening_question` | `follow_up_same_tag` | `move_next_tag` | `move_after_limit`.

---

## 7. Conversation / Battle Log

**Pitch battle (`history`)** — in-memory list of dicts:

```text
{ "role": "assistant", "content": "<question>", "attack_tag": "<tag>" }
{ "role": "user", "content": "<answer>" }
```

- No `timestamp`, no `round` on each message, no `answer_quality` on history entries (quality lives in `battle_state` / API response).
- Round number is inferred by counting user turns or using `session["round"]`.
- Model context uses last 6 history items; **full list** is kept for scoring.

**Deal log (`deal_history`)** — richer:

```text
{
  "round": 1,
  "role": "judge" | "user",
  "message": "...",
  "negotiation_tag": "Anchoring" | ...,
  "answer_quality": "strong" | "partial" | "weak" | "non_answer" | "",
  "action": "opening" | "acknowledge_and_counter" | ...,
  "input_mode": "text" | "voice" | "",
  "voice_turn_id": "",
  "timestamp": ISO-8601 UTC
}
```

**Storage model:** One session object containing **lists**, not a message table. Optional Mongo stores a flattened `rounds[]` copy and `deal_phase.deal_history[]`. Frontend also keeps UI arrays (`conversationLog`, `battleLog`) that **do not persist**.

Retry/rematch is **not** appended to `history`; it lives under `retry_drills`.

---

## 8. Pitch Scoring

Six dimensions (`scoring_engine._REQUIRED_DIMS`). `legacy/config/pitch_rubric.json` lists **weights that sum to 100** (`clarity` 15, `problem_understanding` 20, …) but **runtime overall is the unweighted mean of the six scores** (plus a small practice-mode nudge). Rubric JSON is unused.

Each dimension object: `score` (0–100), `label`, `reason`, `quote`, `signals_used`.

| Dimension | Range | Weight in code | Source | AI vs deterministic |
|---|---|---|---|---|
| `clarity` | 0–100 | equal 1/6 | Nemotron full or local `_score_clarity` | AI primary / regex fallback |
| `problem_understanding` | 0–100 | 1/6 | Same | Same |
| `market_awareness` | 0–100 | 1/6 | Same | Same |
| `differentiation` | 0–100 | 1/6 | Same | Same |
| `business_model` | 0–100 | 1/6 | Same | Same |
| `objection_handling` | 0–100 | 1/6 | Same | Same |

Labels (`json_utils._score_label`): Not addressed ≤30, Developing ≤50, Solid ≤70, Strong ≤85, Excellent ≤100.

**Also on scorecard:**

- `overall`, `overall_label`
- `best_answer` / `weakest_answer` (+ round hints)
- `why_weak`, `improved_answer`, `improved_pitch`, `top_3_questions`
- `concrete_signals_summary`
- `score_explanation.why_you_scored_this`
- `score_explanation.what_stopped_80`
- `score_explanation.answer_to_retry` (dimension, attack_tag, round, original_answer, why_it_hurt, sample_stronger_answer, retry_advice)
- `score_explanation.estimated_score_if_fixed`
- `scorecard_source` (`nemotron_full`, `hybrid_claims_*`, `session_fallback`, …)
- `difficulty_profile` / `difficulty_label`
- optional `voice_delivery`, `judge_verdict` nested after verdict build
- `retry_applied` only if dead-code apply path were used (currently not)

Strongest/weakest **dimension** are computed in verdict/retry from `scores`, not always stored as first-class fields.

Calibration floors/ranges come from `judge_settings.json` `scoring_calibration` for the **local** path.

---

## 9. Retry / Rematch Drill

Needs a completed `latest_scorecard` with `answer_to_retry`.

**Drill record (`retry_drills[retry_id]`):**

- `retry_id`, `created_at`, `source` (`scorecard_path_to_80`)
- `dimension`, `attack_tag`
- `original_question`, `retry_question`
- `original_answer`, `why_it_hurt`, `sample_stronger_answer`
- `retry_answer`, `input_mode`, optional `voice_turn_id`
- `dimension_score_before`, `original_overall_score`, `original_dimension_scores` (snapshot)
- `result.comparison` (verdicts: `improved` | `slightly_improved` | `needs_more_work`)

**Original score vs retry:** Evaluate path returns **`scorecard_unchanged: true`** plus `projection` (`projected_overall_score`, `original_scorecard_unchanged: true`). Frontend treats it as a training overlay. `apply_retry_to_scorecard` would mutate the stored scorecard but **is unused**.

**Historical vs UI:** Drill dict is the only backend artifact worth keeping as history. Projection numbers are derived. Pending voice turn is temporary.

---

## 10. Deal / Negotiation Phase

- **Begins** after pitch scorecard + verdict, via `start_deal_phase`, **same session**.
- **Blocked** without scorecard/verdict, or if `can_continue_to_deal` is false.
- **Judge:** Same `persona`.
- **Deal type:** `equity` | `mentorship` | `pilot` | `sponsorship` | `verdict_only` | `none` (from persona + `ask` regex; practice/hackathon special cases).
- **Opening:** `deal_context` copies founder `ask`, verdict `deal_opening_offer`, pitch overall, traction.
- **Tags (fixed list):** Anchoring → Evidence Quality → Concession Control → Alternatives → Value Articulation → Closing Move.
- **Rounds:** Founder replies counted; recommend end ~4; hard max 6 founder replies (`HARD_MAX_FOUNDER_REPLIES`).
- **Judge actions:** `acknowledge_and_counter`, `press_harder`, `escalate_stakes`, `partial_concession`, `move_to_close`.
- **Answer quality:** Deal-specific classifier using `deal_claim_extractor` signals.

| Field | Class |
|---|---|
| `deal_phase_id` | PERMANENT |
| `deal_type` | PERMANENT |
| `deal_context` | DERIVED stored |
| `deal_history` | PERMANENT |
| `deal_round` | TEMPORARY |
| `deal_phase_active` | TEMPORARY |
| `deal_scorecard` | PERMANENT |
| `combined_scorecard` | DERIVED stored |
| Negotiation tags / readiness | CONFIG / DERIVED |

No separate deal session id besides `deal_phase_id` on the pitch session.

---

## 11. Deal Scoring

Dimensions (`DEAL_DIMS`), 0–100, labels Strong/Solid/Developing/Weak (different bands than pitch: ≥80/60/40):

| Key | UI name | Notes |
|---|---|---|
| `anchoring` | Anchoring | Counteroffers / stated terms |
| `evidence` | Evidence | Numbers / proof in negotiation |
| `concession_control` | Concession Control | Tradeoffs vs weak giveaways |
| `alternatives` | Alternatives | BATNA-like signals |
| `value_articulation` | Value Articulation | Why the ask is worth it |
| `closing` | Closing | Concrete next step |

Each: `score`, `label`, `reason`, `quote`. Overall = mean of six. **No pitch_rubric-style weights.**

**Outcomes:** `strong_win` | `favorable_partial` | `balanced` | `weak_concession` | `no_deal`.

**Also:** `deal_outcome_summary`, `best_move`, `weakest_move`, `improved_response`, `top_3_prep_points`, `concrete_signals_summary`, `scorecard_source`.

---

## 12. Combined Founder Readout

`build_combined_scorecard`:

- `combined_overall = round(pitch_overall * 0.6 + deal_overall * 0.4)`
- `combined_label`: Strong ≥80, Solid ≥60, Developing ≥40, else Weak
- `founder_profile` string from pitch vs deal thresholds (e.g. “Strong pitcher, developing negotiator”)
- `summary`, `next_best_action` (AI coaching or local fallback)
- Stores `pitch_overall`, `deal_overall`

**Stored** on `session["combined_scorecard"]` after end-deal (recomputable from the two overalls + coaching text). Pitch/deal scorecards remain separate objects. Highlights = coaching fields on each scorecard, not a third scoring system.

---

## 13. Voice / Transcription

Supported: opening pitch, battle answers, retry answers, deal answers (`voice.js` + `voice_handler`).

- **Provider:** NVIDIA Nemotron Omni (`nvidia_client`), not faster-whisper (stub only).
- **Pipeline:** Browser records → base64 to API → ffmpeg temp WAV if needed → Omni JSON → **temp dir deleted**.
- **Retained:** transcript + delivery cues. Pending then confirmed voice turns in memory.
- **Not retained:** audio bytes, files, object URLs (Mongo sanitizer strips `audio`, `audio_base64`, …).

**V1 does not require permanent audio storage.** Text + small delivery metadata are enough. V2 can stay without object storage if it keeps that policy.

---

## 14. Session Management

**ID:** `uuid4` string.

**Store:** `legacy/core/session_manager.py` module dict `SESSIONS`. CRUD: create, get, append history, increment round, reset (delete), voice helpers.

**Survives restart?** **No** (in-memory). Mongo optional clone if `MONGODB_ENABLED=true` and `MONGODB_URI` set (`legacy/core/db.py` → `pitchfight_db.sessions`). Live game **never reads Mongo** to continue a battle; `get_session` in the repository is unused by handlers.

**Battle vs deal:** One session; deal fields added in place. Reset removes memory only.

**Closest real V1 session shape:**

```python
session = {
    "session_id": "uuid",
    "startup": {
        "name": "", "problem": "", "target_users": "", "solution": "",
        "why_ai": "", "traction": "", "competitors": "", "ask": "",
    },
    "persona": "hackathon_judge",
    "difficulty": "practice",
    "difficulty_profile": "practice",
    "difficulty_label": "Practice Mode",
    "input_mode": "text",          # or "voice"
    "mode": "pitch_battle",
    "model_mode": "premium_nvidia",
    "round": 1,
    "history": [
        {"role": "assistant", "content": "...", "attack_tag": "User Pain"},
        {"role": "user", "content": "..."},
    ],
    "battle_state": {
        "tag_attempts": {"User Pain": 1},
        "tag_outcomes": {},
        "last_answer_quality": {},
        "last_judge_action": {},
        "completed_tags": [],
    },
    "voice_pitch": None,           # or {transcript, delivery_observations, extraction_confidence}
    "pending_voice_turns": {},
    "confirmed_voice_turns": [],
    "latest_scorecard": {},        # after end-battle
    "judge_verdict": {},           # after end-battle
    "retry_drills": {},            # {retry_id: drill}
    "deal_phase_active": False,
    "deal_phase_id": "",
    "deal_type": "",
    "deal_context": {},
    "deal_round": 0,
    "deal_history": [],
    "deal_scorecard": {},
    "combined_scorecard": {},
}
```

Mongo document (if enabled) is a **reshaped** copy: `meta`, `config`, `startup_context`, `voice_pitch_entry`, `rounds`, `battle_summary`, `scorecard`, `retry_drills`, `judge_verdict`, `deal_phase`. It is not the live object.

**Expiry:** None. Sessions leak in memory until reset or process exit.

---

## 15. Current V1 Persistence

| Data | Current Storage | Persistent Across Restart? |
|---|---|---|
| Live battle/deal session | In-memory `SESSIONS` dict | No |
| Optional session snapshot | MongoDB `sessions` (opt-in) | Yes, if enabled and write succeeded |
| Judge settings | `legacy/config/judge_settings.json` | Yes (static file) |
| Attack tags / sample startup / persona prompts | Python constants | Yes (code) |
| Unused JSON (personas, rubric, attack_tags, sample_startups) | Files on disk | Yes, but unused at runtime |
| Frontend logs / screens | JS heap | No |
| localStorage / sessionStorage | **Not used** | — |
| SQLite / Postgres / Redis | **Not used by V1** | — |
| Audio | Temp files only | No |
| Gradio queue state | Same process as FastAPI `Server` | No |
| `.env` | Local file (keys, `MAX_ROUNDS`) | Config only |

Default install: **everything gameplay-related is ephemeral.**

---

## 16. Static Configuration

| Asset | Loaded? | Contents | Consumed by |
|---|---|---|---|
| `judge_settings.json` | **Yes** | Profiles practice/judge/investor: question/coaching style, pressure labels, scoring calibration | `judge_settings.py` |
| `attack_tags.json` | **No** | Same tag lists as Python | Duplicate of `attack_tags.py` |
| `personas.json` | **No** | Named characters, tone, focus_areas | Not wired; Python has shorter prompts |
| `pitch_rubric.json` | **No** | Dimension weights totaling 100 | Scoring ignores weights |
| `sample_startups.json` | **No** | EventRadar sample | `samples.py` hardcoded instead |
| `ANSWER_CHECKLISTS` | In code | One-line “try to include…” hints | Battle UI `answer_hint` |
| `NEGOTIATION_TAGS` | In code | Six deal tags | Deal phase |
| Env `MAX_ROUNDS` | Yes | Soft battle length | `api_handlers` |
| `feedback_generator.py` | **Unused** | Old mock improved pitch/answer | Not imported |

---

## 17. AI-Generated vs Deterministic Data

### AI-generated

- Structured brief fields (when Structure Pitch / Omni extraction succeeds)
- Voice transcript and delivery observations
- Judge questions (opening + follow-ups)
- Deal judge messages
- Pitch dimension scores (primary path) and coaching (`improved_answer`, `top_3_questions`, `score_explanation` text)
- Judge verdict prose (`judge_reaction`, `deal_opening_offer` text)
- Retry comparison prose and estimated after-scores
- Deal dimension scores (primary path) and coaching (`combined_summary`, `next_best_action`)

### Deterministic / backend-computed

- Session ids, round counters, soft limits
- Answer quality classification (battle and deal)
- Next attack tag / judge_action
- Structure `confidence_score` / missing fields
- Local claim/deal signal extraction
- Local fallback scores and mock questions
- Interest level, deal type, `can_continue_to_deal`
- Combined overall **0.6 / 0.4**
- Battle phase / pressure labels from round number
- Practice score nudge
- Mongo sanitize/truncate

---

## 18. V1 Data Inventory — Master Table

| Data Concept | Example Fields | Produced By | Lifetime | Used By | V2 Importance |
|---|---|---|---|---|---|
| Founder brief | 8 startup fields | User / AI / sample | PERMANENT_CANDIDATE | Battle, scoring, deal | HIGH |
| Raw pitch text | `pitch_text` | User | SESSION_TEMP | Structure API only | LOW |
| Voice transcript + delivery | `voice_pitch` | Omni | PERMANENT_CANDIDATE | Scoring note, replay | MEDIUM |
| Audio blobs | base64 / temp wav | Browser | SESSION_TEMP | Transcription only | LOW |
| Judge persona | `persona` | User | PERMANENT_CANDIDATE | Tags, prompts, deal type | HIGH |
| Difficulty | `difficulty_profile` | User | PERMANENT_CANDIDATE | Prompts, calibration, verdict | HIGH |
| Battle Q&A | `history` | User + AI | PERMANENT_CANDIDATE | Follow-ups, scorecard | HIGH |
| Attack tag state | `battle_state` | Rules | SESSION_TEMP | Next question | MEDIUM |
| Pitch scorecard | 6 dims + coaching | AI + local | PERMANENT_CANDIDATE | UI, verdict, retry, combined | HIGH |
| Judge verdict | interest, deal_type, offer | Rules + AI text | PERMANENT_CANDIDATE | Deal gate | HIGH |
| Retry drill | `retry_drills` | Scorecard + AI compare | PERMANENT_CANDIDATE | Training UI | MEDIUM |
| Deal context/history | `deal_*` | Same session | PERMANENT_CANDIDATE | Deal scoring | HIGH |
| Deal scorecard | 6 dims + outcome | AI + local | PERMANENT_CANDIDATE | Combined readout | HIGH |
| Combined readout | 60/40 + profile | Formula + coaching | DERIVED | Final screen | HIGH |
| Extracted claims | signal lists | Regex | DERIVED | Scoring prompts | MEDIUM |
| Structure confidence | score/label | Formula | DERIVED | Briefing UI | LOW |
| Judge settings | profiles JSON | Config | STATIC_CONFIG | Prompts, floors | HIGH |
| Attack tag lists | persona → tags | Config (code) | STATIC_CONFIG | Battle | HIGH |
| Rubric weights JSON | unused 15/20/… | File | STATIC_CONFIG | Unused | LOW |
| Mongo session doc | reshaped snapshot | Optional writer | PERMANENT_CANDIDATE | Unused by live loop | MEDIUM |
| Users / auth | — | Absent | — | — | HIGH (gap) |
| Model routing flags | `model_mode` | Client | SESSION_TEMP | Inference | LOW |

---

## 19. What V1 Does NOT Have

Confirmed absent:

- User accounts, auth, JWT, multi-tenant ownership
- Durable pitch library independent of a live process (unless optional Mongo is on)
- Relational schema / foreign keys / migrations
- Message table; only lists on one session dict
- Redis / Postgres / SQLAlchemy usage
- Browser `localStorage` history
- Session expiry, listing, or resume-from-DB in the live API
- Analytics events
- First-class retry history API beyond in-memory `retry_drills`
- Permanent audio / deck file storage
- Implemented deck critique (`handle_deck_critique_placeholder`)
- MiniCPM / local whisper as working providers
- Named V2 battle stages (`ANALYSIS` / `FOLLOW_UP` / `CHALLENGE`)
- Runtime load of `personas.json` character names or `pitch_rubric.json` weights

---

## 20. Candidate V2 Persistence Requirements

Evidence only — **not** a schema.

### PostgreSQL candidates

- User / identity (new; V1 has none)
- Pitch / founder brief (the eight fields, maybe `input_mode`)
- Simulation/session header: persona, difficulty, status, timestamps
- Scorecard headers / dimension rows (pitch and deal)
- Verdict fields that gate deal
- Retry drill as a child entity if historically kept
- Deal phase header (`deal_type`, opening offer, outcome)

### MongoDB candidates

- Full battle `history` and `deal_history` (variable-length dialogue)
- Scorecard coaching blobs (`score_explanation`, improved pitch, top questions)
- Voice delivery JSON
- Optional raw structured-pitch debug payload
- Matches V1’s optional `sessions` document shape if a document store is desired

### Redis candidates

- Live `SESSIONS`-like working set: current round, pending voice turns, battle_state
- Short-lived locks / “session still active” for a running fight
- Not used in V1; would replace process memory, not Mongo archives

### Probably should NOT be persisted

- Raw audio / base64
- `pending_voice_turns`
- Model `reasoning_content`, API keys
- Frontend-only logs and confidence meters
- Duplicate unused JSON configs
- Per-token model_mode unless productized
- `apply_retry_to_scorecard` mutation (live product treats retry as projection)

---

## 21. Open Design Questions

1. **Retry:** Keep as ephemeral training overlay (V1 live path) or historical entities that can rewrite the official scorecard (`apply_retry_to_scorecard` exists but is unused)?
2. **Deal vs pitch:** V1 uses one session. Split simulation vs keep a single `simulation_id` with a deal phase?
3. **Scorecards:** One scorecard document with pitch+deal sections, or two scorecards plus a derived combined row (V1: two objects + derived combined)?
4. **Difficulty:** Immutable on the session (V1 stores it at start) or overridable mid-fight?
5. **Structured pitch:** Eight columns vs JSON blob vs both (`startup` is a nested dict today)?
6. **Persona catalog:** Adopt unused `personas.json` names/bios or keep code IDs only?
7. **Rubric weights:** Honor `pitch_rubric.json` or keep equal-weight mean (actual V1 scoring)?
8. **Mongo vs memory:** V1 live path never reloads Mongo. Is Mongo archive-only, or source of truth for resume?
9. **Hackathon + deal:** Practice forces mentorship deals; Judge/Investor + hackathon persona is `verdict_only`. Preserve that product rule?
10. **Battle length:** Soft 6 vs hard cap vs adaptive like deal (`enough_to_score`)?
11. **Timestamps:** Add them on pitch `history` (deal already has them)?
12. **Audio:** Confirm V2 stores transcripts only (V1 policy).
13. **Conversation model:** Nested arrays (V1) vs event/message collection for analytics?

---

## 22. Final V1 Workflow Diagram

```mermaid
flowchart TD
  landing[Landing] --> startMethod[Start method: text or voice]
  startMethod --> voicePitch[Voice pitch + confirm transcript]
  startMethod --> setup[Founder briefing]
  voicePitch --> setup
  setup --> quick[Quick Pitch: structure-pitch AI]
  setup --> advanced[Advanced: edit 8 fields]
  setup --> sample[Load demo founder]
  quick --> brief[Editable founder brief]
  advanced --> brief
  sample --> brief
  voicePitch --> brief
  brief --> select[Select persona + difficulty]
  select --> startSess[POST start-session]
  startSess --> battle[Pitch battle rounds]
  battle --> chatRound[chat-round: quality + attack tag + AI question]
  chatRound --> battle
  battle --> endBattle[POST end-battle]
  endBattle --> scorecard[Pitch scorecard]
  scorecard --> verdict[Judge verdict]
  verdict --> retry[Retry weakest question optional]
  retry --> scorecard
  verdict -->|can_continue_to_deal| dealStart[start-deal-phase]
  verdict -->|blocked| doneNoDeal[Stop or retry / rematch]
  dealStart --> deal[Deal rounds]
  deal --> endDeal[end-deal]
  endDeal --> dealSC[Deal scorecard]
  dealSC --> combined[Combined 60/40 readout]
```

Only these branches exist in V1: continue battling past the soft round limit; skip retry; skip deal when the verdict forbids it; reset session (memory delete).
