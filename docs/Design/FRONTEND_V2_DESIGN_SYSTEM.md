# PitchFight AI V2 — Frontend Design System

Status: **audit/design deliverable only** (Phase 17A). No production frontend code exists yet. This document resolves the 13 layout references and 3 judge character sets in `docs/Design/` into one coherent system, reconciling inconsistencies between mockups and grounding every data-bearing element in the real backend (Phases 0–16, 404 tests passing).

Source references: `docs/Design/layout reference/01–13*.png`, `docs/Design/characters/{skeptical vc, technical judge, hackathon judge}/{01-avatar,02-standing,03-desk,04-verdict}.png`.

---

The full-size reference images are kept outside Git because of their size (41 MB). The app uses the WebP versions in `frontend/public/assets/`.

## 1. Brand principles

1. **Pressure is the product.** Every screen should feel like it's testing the founder, not entertaining them. Confidence comes from clarity, not decoration.
2. **Judges are characters, not chatbots.** The three portraits are the emotional anchor of the product — treat them as recurring cast, never as generic AI avatars.
3. **Real data or no data.** Never show a number, badge, or claim the backend can't back up (see §37-adjacent "Mockup vs. Reality" rulings baked into the screen map).
4. **Calm confidence, not noise.** Red is a weapon used sparingly — for the moment that matters (a CTA, a live indicator, a critical score) — not a wash across the UI.

## 2. Visual mood

Premium startup product × high-pressure pitch arena × professional coaching simulator. Near-black charcoal surfaces, off-white editorial typography, restrained red. Cinematic but clean — the references are sometimes dense (multiple glows, textures, banners at once); the implementation should use *one* strong focal treatment per screen, not all of them at once.

Explicitly avoided: generic SaaS, cyberpunk/neon, glassmorphism, gamified/childish UI, esports-streamer clutter, gratuitous futurism.

## 3. Color tokens

Hex values below are **approximate, extracted by eye from the reference PNGs** — treat as the working palette; fine-tune with an eyedropper against the source files before pixel-level implementation. Expressed as CSS custom properties (`--pf-*`) so Tailwind (or any styling layer) consumes one source of truth.

```css
:root {
  /* Surfaces */
  --pf-bg-canvas:      #0A0A0C;  /* app background, near-black */
  --pf-bg-surface:     #141417;  /* cards, panels */
  --pf-bg-surface-2:   #1B1B1F;  /* nested/elevated panel, hover state */
  --pf-bg-overlay:     rgba(6,6,8,0.72); /* modal/scrim backdrop */

  /* Borders */
  --pf-border-subtle:  rgba(255,255,255,0.08);
  --pf-border-default: rgba(255,255,255,0.14);
  --pf-border-strong:  rgba(255,255,255,0.24);

  /* Text */
  --pf-text-primary:   #F3F1EC;  /* warm off-white, not pure white */
  --pf-text-secondary: #A6A6AD;
  --pf-text-tertiary:  #6E6E76;
  --pf-text-inverse:   #0A0A0C;  /* on red/light surfaces */

  /* Brand red — dominant accent */
  --pf-red-500:        #E5342B;  /* primary */
  --pf-red-600:        #C6281F;  /* hover/active */
  --pf-red-400:        #F0554C;  /* on-dark emphasis text */
  --pf-red-glow:        rgba(229,52,43,0.35);

  /* Status — used ONLY for their semantic meaning, never decoratively */
  --pf-success-500:    #34D399;  /* connected / improved / positive delta */
  --pf-success-glow:   rgba(52,211,153,0.25);
  --pf-warning-500:    #F5A623;  /* needs attention / incomplete */
  --pf-warning-glow:   rgba(245,166,35,0.22);
  --pf-danger-500:     #E5342B;  /* errors reuse brand red — no separate hue */

  /* Score gradient (dimension bars only) */
  --pf-score-low:      #E5342B;  /* <50 */
  --pf-score-mid:      #F5A623;  /* 50–74 */
  --pf-score-high:     #34D399;  /* 75+ */
}
```

Rules:
- **No cyan, no gold.** V1's frontend (`frontend/styles.css`) used gold+cyan+red; V2 deliberately drops both in favor of the brief's red/green/amber-only palette. This is a resolved inconsistency, not an oversight.
- Red is the *only* decorative accent. Green and amber never appear except to mean "success" / "warning" respectively (status dots, deltas, validation) — never as a stylistic flourish.
- Every color pairing must hit WCAG AA for text (see §34).

## 4. Surface hierarchy

Three levels, consistently:
1. **Canvas** (`--pf-bg-canvas`) — the app background, always near-black.
2. **Surface** (`--pf-bg-surface`) — cards, panels, form containers. 1px `--pf-border-subtle` border, no shadow-heavy elevation (shadows read as "SaaS card," which the brief avoids) — elevation is communicated by a slightly lighter fill and border, not drop shadow.
3. **Surface-2** (`--pf-bg-surface-2`) — nested content inside a surface (e.g. a battle-log entry inside the log panel, a stat pill inside a hero card), or the hover/active state of an interactive surface.

Photographic hero regions (arena backgrounds, judge desk shots) sit *behind* surfaces with a dark gradient overlay (`linear-gradient(180deg, rgba(10,10,12,0.2) 0%, rgba(10,10,12,0.92) 100%)`) so text stays legible without flattening the photo to near-black — this is the single biggest legibility fix needed relative to the denser reference compositions.

## 5. Typography system

Two-family system, matching the references' editorial-condensed-display + clean-sans-body split:

- **Display / headline face**: a strong condensed or high-contrast serif/grotesk for hero headlines (`"Great pitches aren't born. They're forged."`, `"THE ARENA"`, `"Take another shot."`). References mix a bold condensed sans (landing H1, Arena wordmark) with an editorial serif (`"Your toughest room. Before the real one."`, footer taglines). Resolve to **one** family used at two weights/styles rather than mixing a second serif in — recommend a condensed grotesk such as **Archivo Expanded/Condensed** or **Barlow Condensed** (both free, self-hostable, similar character to the mockups) for all headings; reserve an italic/serif treatment only for the rare full-bleed pull-quote line (e.g. footer taglines), using the same family's italic if available rather than introducing a third font.
- **UI / body face**: a clean, highly-legible grotesk sans — recommend **Inter** (already the de facto standard, excellent number/tabular support for scores) or **General Sans**. All form fields, body copy, nav, table data.
- **Numeric/score face**: use the UI font's **tabular figures** (`font-variant-numeric: tabular-nums`) for all scores, timers, and round counters so digits don't jitter as they change (important for the count-up animation in §26/32).

Do not license or bundle V1's Rajdhani — it reads as sci-fi/esports, which is explicitly out of scope.

## 6. Font-role recommendations

| Role | Family | Weight(s) |
|---|---|---|
| Hero display (H1, arena wordmark) | Archivo Expanded (or Barlow Condensed) | 700–800 |
| Section headings (H2–H3) | Same as display | 600–700 |
| Body / UI / forms | Inter | 400–600 |
| Numeric (scores, timers, round counts) | Inter, tabular-nums | 600–700 |
| Eyebrow/labels (kicker text, ALL CAPS tags) | Inter | 600, letter-spacing +0.08em |

## 7. Type scale

Fluid scale (`clamp()`), 8 steps, so the same tokens serve desktop hero text and mobile body text without a separate breakpoint-by-breakpoint override table:

| Token | Size (desktop → mobile) | Use |
|---|---|---|
| `--pf-text-display` | clamp(2.5rem, 4vw, 4rem) | Landing/Arena hero H1 |
| `--pf-text-h1` | clamp(2rem, 3vw, 2.75rem) | Screen title ("Choose your opponent.") |
| `--pf-text-h2` | clamp(1.5rem, 2vw, 1.875rem) | Section heading |
| `--pf-text-h3` | 1.25rem | Card title, panel heading |
| `--pf-text-body-lg` | 1.125rem | Lede/subhead copy |
| `--pf-text-body` | 1rem | Default UI text |
| `--pf-text-sm` | 0.875rem | Secondary/meta text |
| `--pf-text-xs` | 0.75rem | Eyebrows, badges, timestamps |

## 8. Spacing scale

4px base unit, standard geometric scale: `4, 8, 12, 16, 24, 32, 48, 64, 96` (`--pf-space-1` … `--pf-space-9`). Component padding defaults to `--pf-space-4`/`--pf-space-6` (16/24px); page-level section gaps use `--pf-space-8`/`--pf-space-9` (48/96px), matching the generous whitespace in the references.

## 9. Layout grid

- Max content width: **1440px** (`--pf-max-width`), centered, with a min 24px side gutter (`--pf-space-6`) down to mobile.
- App-shell screens (Command Center, Arena, etc.): fixed-width sidebar (**260px**) + fluid main content area, matching every authenticated mockup (02, 03, 08, 09, 10, 11, 12, 13 all share this frame).
- Marketing/auth screens (Landing 01, Auth 06): full-bleed, no sidebar, 12-column fluid grid.
- Content columns inside a screen: 12-column CSS grid, `gap: var(--pf-space-6)`. Two-column form layouts (Pitch Setup) collapse to 1 column under 960px.

## 10. Max-width rules

- Reading-width text blocks (feedback paragraphs, judge quotes): cap at `65ch` for legibility even inside a wide panel.
- Hero headline blocks: cap at `640px` so display type doesn't stretch full-bleed on ultra-wide monitors.

## 11. Border rules

Thin borders only — **1px**, `--pf-border-subtle` at rest, `--pf-border-default` on hover, `--pf-red-500` on selected/active/focus. No double borders, no heavy 2–3px borders except the intentional 2px red "selected" ring on judge/difficulty cards (matches reference 03/07/08). Radius per §12.

## 12. Radius rules

| Token | Value | Use |
|---|---|---|
| `--pf-radius-sm` | 6px | Inputs, small buttons, badges |
| `--pf-radius-md` | 10px | Cards, panels |
| `--pf-radius-lg` | 16px | Hero panels, modals |
| `--pf-radius-full` | 999px | Pills, avatar chips, status dots |

No fully-square corners (reads as V1/legacy), no heavy rounding above 16px (reads as childish/gaming).

## 13. Shadow/glow rules

- **No drop shadows for elevation** (see §4) — use fill + border instead.
- **Glow is reserved for exactly three meanings**: (1) the primary red CTA on hover, (2) a "live"/active state (recording indicator, active stepper node, live battle-log entry), (3) the selected judge/difficulty card border. Implement as a soft `box-shadow: 0 0 24px var(--pf-red-glow)` — never animate glow continuously (performance + the brief's "restrained" direction); glow appears on state change, not as an idle pulse, with the single exception of a slow (≥2.5s cycle), low-amplitude opacity pulse on the "recording"/"live" dot, which must respect `prefers-reduced-motion`.

## 14. Button variants

| Variant | Use | Style |
|---|---|---|
| Primary | Main CTA per screen (one per screen, max two) | Solid `--pf-red-500` fill, `--pf-text-inverse` text, red-glow on hover, scale(0.98) on press |
| Secondary | Alternate action ("Back to dashboard", "Skip retry") | Transparent fill, `--pf-border-default` border, `--pf-text-primary` text |
| Ghost | Low-emphasis inline action ("Edit pitch", nav items) | No border/fill, text-only, underline or bg-surface-2 on hover |
| Destructive | "Walk away" style negotiation actions, delete | Transparent fill, `--pf-danger-500` border+text, solid fill on hover |
| Icon button | Compact nav/utility (settings gear, expand) | 36×36px hit target minimum, ghost styling |

All buttons: `--pf-radius-sm`, min-height 44px (touch target), disabled state = 40% opacity + `cursor: not-allowed`, no color change on disabled (never rely on color alone — see §34).

## 15. Input / textarea / select variants

- Default: `--pf-bg-surface` fill, `--pf-border-subtle` border, `--pf-radius-sm`.
- Focus: `--pf-border-strong` → animates to `--pf-red-500` border + 2px red outline-offset ring (keyboard-visible).
- Valid: thin `--pf-success-500` border + trailing checkmark icon (matches 06-auth email field).
- Invalid: `--pf-danger-500` border + helper text below in danger color, **plus** an inline icon (never color-only, per accessibility rule).
- Character counters (`13/80` style, seen in 07-pitch-setup): `--pf-text-xs`, `--pf-text-tertiary`, right-aligned above field, turns `--pf-warning-500` past 90% and `--pf-danger-500` at limit.
- Textareas: min 3 lines visible, resizable vertically only, same border-state rules as inputs.
- Select/segmented control (difficulty/input-mode toggles): rendered as a button-group of cards, not a native `<select>`, to match 03/07's tile-based pickers — see Judge/Difficulty card spec (§21).

## 16. Status colors

Exactly three semantic colors, used only for their meaning:
- **Green** (`--pf-success-500`): connected/live-session indicator, "improved" delta, validation success, positive score delta (▲).
- **Amber** (`--pf-warning-500`): incomplete/needs-attention state (unfinished pitch field, "needs work" dimension label), never an error.
- **Red** (`--pf-danger-500`, same hue as brand red): errors, failed states, "walk away"/destructive actions. Distinguished from decorative red by *context and an icon*, not a separate hue — this is a deliberate simplification per the brief ("green only for success, amber only for warning" implies red covers both brand-accent and error/danger duty).

Status is never conveyed by color alone: pair with an icon (✓/⚠/✕) and/or text label in every instance (§34).

## 17. Badges / tags

Small pill (`--pf-radius-full`), `--pf-text-xs`, uppercase, `letter-spacing: 0.06em`. Two visual weights:
- **Outline tag** (attack-tag chips like "DEFENSIBILITY", "MARKET"): 1px border in the tag's semantic color (neutral gray by default, red when it's the *active* attack tag), transparent fill.
- **Solid badge** (status like "LIVE", "COMPLETED", "DEMO SESSION"): solid fill at 16% opacity of the semantic color + full-opacity text/dot of that color.

## 18. Navigation / sidebar

Fixed left sidebar, 260px, `--pf-bg-canvas` (same as page, not a separate panel color — matches every authenticated mockup where the sidebar visually recedes rather than competing). Contents top-to-bottom: wordmark/logo, primary nav list (icon + label, active item = red left-border + `--pf-bg-surface` fill), spacer, user identity chip (avatar initials, name, plan/role) pinned to the bottom.

**Real nav items only** (see §"mockup vs reality" resolution in the screen map): Command Center (Home), Enter Arena, Pitch History. **Training, Achievements, Leaderboard are omitted from V2 nav** — they depend on backend concepts (XP, achievements, leaderboard) that don't exist; see screen map deferrals.

## 19. Page header

Consistent pattern across every authenticated screen: breadcrumb (`Enter Arena / Build Your Pitch`) in `--pf-text-tertiary`, then H1 in display type, then a one-line subhead in `--pf-text-secondary`. Optional right-aligned utility (e.g. "Use sample pitch" ghost button). This pattern is the strongest, most consistent element across all 13 references — keep it exactly as-is.

## 20. Stepper / progress system

Two variants, both driven by **real backend phase state**, never a fake progress percentage:

- **Setup stepper** (Pitch Setup → Judge Selection → Ready Check): 3 numbered nodes + connecting line. States: done (✓, `--pf-success-500`), active (red ring + filled), upcoming (gray outline). This is a *client-side wizard* — no backend state exists until `POST /simulations` is called, so steps 1–3 are pure local UI state.
- **Battle stepper** (Pitch → Follow-ups → Negotiation → Scorecard): 4 nodes, mapped directly to real `SimulationPhase` values: `PITCH_BATTLE`→"Pitch"+"Follow-ups" (battle itself covers both the opening pitch context and follow-up rounds — there's no separate backend phase for "the opening pitch" since that's supplied at pitch-setup time, not battled over), `PITCH_SCORING`/`RETRY`→"Follow-ups" done, `DEAL`/`DEAL_SCORING`→"Negotiation", `COMPLETED`→"Scorecard". Document this mapping in code as a single lookup table, not scattered conditionals.

## 21. Judge cards

Two card treatments, both using the **02-standing.png** character crop:

- **Selection card** (Judge Selection screen): portrait fills top ~65% of card (object-position: top, so the face is never cropped awkwardly), gradient overlay bottom for text legibility, name + one-line focus description + 3 focus-area outline tags below. Selected state: 2px red border + subtle red glow, matching reference 03 exactly.
- **Compact list/summary card** (Ready Check "selected opponent" panel, history rows): 01-avatar.png crop, 56–72px square, `--pf-radius-md`, used as a leading visual next to the judge's name.

## 22. Judge portrait treatments

| Asset | Aspect use | Screens |
|---|---|---|
| `01-avatar.png` | 1:1, cropped to face/shoulders | Sidebar user-context echo (n/a — that's the founder), compact judge chip, history list, nav breadcrumbs |
| `02-standing.png` | 4:5 portrait | Judge Selection card, Ready Check "selected opponent" hero |
| `03-desk.png` | 16:9 / wide | Arena hero (live battle), Deal Room hero |
| `04-verdict.png` | 4:5 or 1:1, tighter crop | Pitch Scorecard "Judge verdict" panel, Final Battle Report |

Always render behind a bottom-anchored gradient scrim (`--pf-bg-canvas` at 0%→90% opacity, bottom 40% of the image) so overlaid text/labels stay legible without needing a separate text-background chip — this single treatment replaces the mockups' occasional heavier vignette/frame combinations.

## 23. Arena layout

Two-column: main stage (portrait + question + response input) ~70% width, right rail (Battle Log + Pitch Notes) ~30%, matching 09/10 exactly. Top bar: wordmark, connection status dot + label, round counter (`Round {battle_round_count} of {MAX_BATTLE_ROUNDS}` — real numbers, not the mockups' inconsistent "4"), Pause/End session actions.

## 24. Battle log

Vertical timeline, one entry per Mongo conversation event (`GET /{id}/conversation`), newest at bottom (chronological, matching `sequence` order — never reverse-chronological, since the mockups' "LIVE" entry sits at the current position in a top-to-bottom timeline). Entry states: done (green check), live/current (red filled dot + glow, per §13), upcoming (hollow gray dot, "Up next" placeholder — client-side inference, not real future data, since the backend doesn't know future rounds in advance beyond "there are N more slots before MAX_BATTLE_ROUNDS"). Each entry: small label (event type, humanized), timestamp (`created_at`), one-line content preview truncated to ~90 chars.

## 25. Pitch notes

Small reference panel sourcing directly from the simulation's immutable `pitch_snapshot` (Problem / Target users / Why AI / Ask — pick 3–4 of the 8 fields most useful as in-battle reminders, not all 8, to match the reference's compact 3–4 row treatment). Read-only, no live editing (the snapshot is immutable by design — Phase 9).

## 26. Loading / thinking state

"{Judge name} is analyzing your answer…" + one contextual sub-line + a 3-segment progress bar animated with Framer Motion (opacity/width loop, ≤3 concurrent segments, respects reduced-motion by swapping to a static "Thinking…" label with an ARIA-live announcement instead of animating). This state covers **every** in-flight AI call (battle question/follow-up, pitch scoring, retry feedback, deal negotiation, deal scoring) with task-specific copy — never a bare spinner. On timeout/error, transition to the product-native error copy defined in the Screen Map / API-client section, never a raw HTTP message.

## 27. Retry coaching UI

**Simplified relative to reference 11**, because the backend's `RetryFeedbackOutput` is intentionally minimal (`feedback: str`, `improved: bool`, `remaining_gap: str | None` — no per-dimension "Clarity/Evidence/Confidence" scores, no "What worked / What was weak / Missing evidence / Suggested angle" structured breakdown). Real layout:
1. The original question + attack tag (from the conversation event / request context).
2. The founder's original answer (echoed back, read-only).
3. One feedback panel: the `feedback` paragraph, an "Improved ✓ / Not yet" badge driven by `improved`, and — only if present — a "Still missing" line from `remaining_gap`.
4. A single textarea for the retry answer, "Submit improved answer" / "Skip retry" actions.
Do not fabricate the four-bar sub-score breakdown or the four-part structured coach card shown in the mockup — that is presentational content the backend cannot currently produce.

## 28. Deal-room UI

**Reinterpreted as a conversational negotiation, not the mockup's structured term-sheet form.** The backend's deal endpoint (`POST /{id}/deal`) takes a single free-text `message` and returns a free-text judge `response` + optional `negotiation_tag` — there is no `funding_amount`/`equity_%`/valuation-calculator state anywhere in the API. Real layout: a chat-style transcript (judge messages left-aligned with `03-desk.png` avatar, founder messages right-aligned), a message composer textarea, and a distinct "Finalize negotiation" action (maps to `finalize: true` on the last message) that is clearly separated from "send" so founders understand it ends the negotiation and triggers scoring. Negotiation history renders from the same conversation-event stream as the Arena's Battle Log, filtered to `DEAL` events, for consistency (see §24). The "current offer" numeric card row from the mockup is dropped entirely — nothing in the backend produces structured offer terms to populate it with.

## 29. Score visualization

Dimension rows (Clarity, Problem Understanding, Market Awareness, Differentiation, Business Model, Objection Handling for PITCH; Anchoring, Evidence, Concession Control, Alternatives, Value Articulation, Closing for DEAL) — this is the **strongest mockup-to-backend match** in the whole reference set (13-pitch-scorecard.png's six dimensions are exactly `PITCH_DIMENSION_WEIGHTS`'s keys). Each row: label, numeric score (`score/100`, tabular-nums), horizontal bar animated width on mount (Framer Motion, `initial={{width:0}}`), bar color per §3's score gradient (not a flat red bar as in the mockup — using the gradient makes weak dimensions legible without needing to read the number), and the `reason`+first `evidence` quote as supporting copy underneath (real `CriterionResult` fields — no fabrication needed here, the data model already matches).

## 30. Scorecard patterns

Hero row: big `overall_score/100` numeric (count-up animation on mount, §32), `overall_label` (Excellent/Strong/Solid/Developing/Not addressed for pitch; Strong/Solid/Developing/Weak for deal/final), and a one-line delta only when a prior attempt genuinely exists (Pitch History has a comparable prior score) — never a fabricated "vs previous attempt" if there isn't one. Judge-verdict side panel: `04-verdict.png` portrait + the single strongest and single weakest dimension (client-computed min/max over the real `dimensions` map) — do **not** fabricate a "your next 2 moves" structured recommendation field; if shown, source it from the real `feedback`/`weaknesses` array fields as free text, labeled generically ("Feedback" / "Watch out for"), not as a numbered "mission" system.

## 31. History / replay patterns

History table/cards (`GET /simulations`): one row per `SimulationHistoryItem` — startup name (from `pitch_snapshot`), persona (labeled per §"canonical personas"), difficulty, status/phase badge, `final_score` (may be null — render as "In progress" / "—", never as 0), started/completed timestamps. Row click → Simulation detail (state + conversation + scorecards). Replay view reuses the Battle Log component (§24) in a fully-read-only, non-live mode (no "LIVE"/pulsing states, no response composer) rendering the complete ordered event list from `GET /{id}/conversation`.

## 32. Motion system

Hierarchy, strictly in this order of preference:
1. **CSS transitions/transform/opacity** for all hover/focus/press micro-interactions (buttons, cards, inputs) — cheapest, no JS, no layout thrash.
2. **Framer Motion** for anything that is a meaningful state, page, or list change:
   - Route/page transitions: fade + 8px slide, ~200ms.
   - Staggered card entrances (judge cards, dimension rows, history rows): `staggerChildren` ~40–60ms.
   - Judge-card selection: border/glow transition + slight scale(1.02) on select.
   - Stepper node transitions: line-fill animates width, node icon cross-fades.
   - Question transition (new battle question arriving): outgoing question fades+slides up 12px while incoming fades+slides in — never a hard cut, never a full-page reflow.
   - Battle-log event insertion: new entry slides in from top of its slot + brief highlight fade, existing entries shift with `layout` animation (Framer's `layoutId`/`AnimatePresence`), not a re-render jump.
   - "Judge thinking" state: see §26.
   - Score count-up (§30): animate the numeric value itself via a small custom hook (`requestAnimationFrame` easing) rather than Framer's `animate()` on text (cheaper, avoids re-render-per-frame of surrounding layout) — dimension bars animate via Framer `animate` on `width`/`scaleX` (transform-based, compositor-friendly).
   - Deal-room panel transitions, modal/toast enter-exit: standard Framer `AnimatePresence` fade+scale(0.98→1).
3. **Three.js: not recommended for any current screen.** Explicit evaluation per the brief's requirement:
   - *Screen considered*: Landing hero (01) — the reference shows a static cinematic photo with light red rim-glow, not an interactive 3D scene.
   - *Effect that might tempt WebGL*: a parallax "pitch podium" or particle-fall effect echoing V1's old canvas confetti/particle system (`frontend/script.js`'s `pfFallCanvas`).
   - *Why CSS/Framer Motion suffice*: the desired effect is a slow parallax of 2–3 static image/gradient layers plus a subtle animated spotlight beam — fully achievable with `transform: translate3d` scroll-linked animation (Framer's `useScroll`/`useTransform`) and CSS radial-gradient masks, at a fraction of the bundle size, GPU cost, and battery/thermal impact of a WebGL canvas.
   - *Performance cost if used anyway*: a continuous WebGL canvas keeps the GPU active even when idle, adds ~150–600KB (three.js core + any loaders), and risks jank on mid-tier laptops/mobile — unacceptable against this project's explicit "no heavy continuous canvases" performance rule. **Verdict: do not add Three.js in Phase 17.**

All motion respects `prefers-reduced-motion: reduce` — reduce to opacity-only cross-fades (no slide/scale/parallax) and disable the reduced-motion-sensitive pulse in §13.

## 33. Responsive rules

The references are desktop-heavy; V2 adapts per breakpoint rather than shrinking:

| Breakpoint | Sidebar | Arena | Score dimensions | Deal room | Forms |
|---|---|---|---|---|---|
| ≥1280px (desktop) | Expanded, labeled icons | 2-column (stage + rail) | Horizontal bars | 2-column (transcript + composer aside) | 2-column |
| 960–1279px (laptop) | Expanded | 2-column, rail narrows | Horizontal bars | 2-column, narrower | 2-column |
| 600–959px (tablet) | **Collapses to icon-only rail or a top bar with a drawer** | Stage full-width; **Battle Log moves below the stage**, collapsible | Horizontal bars, labels wrap | Transcript full-width; composer becomes a sticky bottom bar | 1-column |
| <600px (mobile) | Bottom tab bar (Home/Arena/History) replaces sidebar entirely | Stage full-width; Log becomes a bottom sheet/accordion; **judge portrait crop shifts to a tighter head-and-shoulders crop** (object-position tuned per asset) to preserve face size at small width | **Stacked** (label+score on one line, bar below, full width) | Fully stacked: judge message → composer → history, in one scroll | 1-column, sticky submit button |

General rule: never merely scale desktop layout down — reflow (stack, drawer, tab bar) at each breakpoint per the table above.

## 34. Accessibility

- Contrast: `--pf-text-primary` on `--pf-bg-canvas`/`--pf-bg-surface` exceeds AA for body text; verify `--pf-text-secondary`/`tertiary` stay ≥4.5:1 on their actual surface before shipping (adjust luminance if a specific pairing falls short).
- Semantic headings: one `<h1>` per screen (the page-header H1), nested `<h2>`/`<h3>` for sections — never skip levels for visual sizing (use the type-scale tokens, not heading level, to control size).
- Keyboard navigation: every interactive element (cards, stepper nodes that are clickable, badges that act as filters) is a real `<button>`/`<a>`, not a `<div onClick>`; visible focus ring uses `--pf-red-500` outline, never `outline: none` without a replacement.
- Form labels: every input has a real associated `<label>` (not just a placeholder — placeholders disappear on input and fail screen readers).
- Status never color-only: pair every status color with an icon and/or text (§16).
- Reduced motion: `prefers-reduced-motion` respected globally (§32).
- Button/loading states: disabled buttons get `aria-disabled` + `disabled`; async actions (submit answer, finalize deal) show a loading label ("Submitting…") not just a spinner, and use `aria-live="polite"` regions for the "judge is thinking" / "answer submitted" announcements so screen-reader users get the same feedback sighted users do.

## 35. Image strategy

- **Layout reference PNGs stay documentation-only** — never shipped to the frontend bundle or `public/`.
- **Judge character images** are the only reference assets intended for runtime use. Plan (not executed in this phase): process each of the 12 source PNGs into responsive WebP (with PNG/JPEG fallback only if a target browser genuinely needs it — current baseline browsers all support WebP) at 2–3 sizes each (avatar: 96/192px; standing/desk/verdict: ~480/960/1440px wide), and copy into a runtime path such as `frontend/public/assets/judges/{persona}/{avatar,standing,desk,verdict}.webp`. Do this in Phase 17B (foundation), not this audit phase.
- **Backgrounds**: no dedicated arena/stage background image assets exist yet distinct from the judge desk shots. Recommendation: for the Arena/Ready-Check/Deal-Room hero strips (the red-lit banner areas above the main content in 07/08/09/12), use **CSS gradients + the existing judge desk photography** rather than commissioning new background photography — a `radial-gradient`/`linear-gradient` red-glow-on-charcoal treatment (per §13) reproduces the mockups' "arena banner" mood without another asset to source, license, or optimize. Only commission dedicated background photography later if user testing shows the gradient treatment reads as flat.
- Lazy-load every judge portrait below the fold (history rows, replay) via native `loading="lazy"`; the Arena/Ready-Check hero portrait (above the fold) preloads via `<link rel="preload">` for its critical size.

## 36. Performance rules

- Route-level code splitting: every top-level screen is a separate lazy-loaded chunk (React.lazy + Suspense) — Arena and Deal Room (the heaviest, most animated screens) must never be in the initial bundle for Landing/Auth.
- Animate only `transform`/`opacity` wherever possible (§32) — no animating `width`/`top`/`left`/`box-shadow` blur radius on a loop.
- No continuous canvases (rules out V1's particle-fall canvas being ported forward as-is; if a subtle ambient effect is wanted later, prefer a static/looping short video or a CSS-only effect over a persistent `requestAnimationFrame` canvas loop).
- Skeletons for every data-dependent panel (score hero, battle log, history table) sized to match the real content's dimensions (no layout shift when data arrives) — see the Screen Map's "loading state" column per screen.
- Avoid unnecessary re-renders: keep the "judge thinking" timer/animation state local to its own component (not lifted into a page-level store that re-renders the whole screen every tick).
- Preserve input responsiveness: the battle-answer textarea must never be disabled/read-only while the *previous* AI call is in flight if the user is still composing their *next* thought — only lock submission (the button), not typing, until the code decides a resubmission is unsafe (matches the reliability contract documented in `docs/architecture/PHASE_16_RELIABILITY.md`: a founder's answer is safe to persist even if the following AI call fails).
- Bundle budget: keep the initial (Landing+Auth) JS under ~150KB gzipped; Arena chunk under ~250KB gzipped including Framer Motion. Recheck once real dependencies are chosen in Phase 17B.
