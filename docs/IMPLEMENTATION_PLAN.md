# LifeScope v2 — Implementation Plan

Builds the Human↔Machine Index, the webcam presence sensor, the screen-diff idle gate, the
calm-tech nudge engine, markdown-driven micro-copy, and premium/weekly deep analysis onto the
existing codebase. Conceptual spec: [`HUMAN_MACHINE_MODEL.md`](./HUMAN_MACHINE_MODEL.md).

**Design rules honored throughout:** lightweight (no heavy deps; OpenCV headless + numpy only),
per-monitor isolation already handled by `active_monitor_only`, fail-open (a broken sensor degrades
to lower coverage, never crashes the daemon), and every new signal is testable in isolation.

---

## Phase 0 — Foundations (schema, config, deps)

**Files:** `storage/schema.sql`, `config.py`, `pyproject.toml`, `.env.example`

- `schema.sql`: add `nudges` table (P0) and a `presence` table
  `{id, timestamp, session_id, monitor_index, present∈{0,1}, sitting_seconds, source}`. Idempotent
  `CREATE TABLE IF NOT EXISTS` like the rest. Add a `daily_metrics` cache table for computed
  HMI/sub-scores per day (recomputed incrementally).
- `config.py`: new settings (all env-overridable, validated):
  - Screen-diff: `IDLE_DIFF_THRESHOLD=0.05` (≥95% same ⇒ idle), `IDLE_SKIP_AI=true`.
  - Webcam: `WEBCAM_ENABLED=false`, `WEBCAM_INDEX=0`, `WEBCAM_POLL_SECONDS=60`,
    `SITTING_ALERT_MINUTES=30`. (Off by default; opt-in.)
  - Nudges: `NUDGES_ENABLED=true`, `NUDGE_COOLDOWN_MINUTES=20`, `NUDGE_MAX_PER_HOUR=2`,
    `NUDGE_QUIET_HOURS=23:00-07:00`.
  - Chronotype: `NIGHT_WINDOW=23:00-05:00` (cold-start; calibration overrides later).
  - Capture blocklist: `CAPTURE_BLOCKLIST=` (comma list of app-name substrings → skip snapshot).
  - Premium: `PREMIUM_API_KEY`, `PREMIUM_MODEL`, `PREMIUM_MODE∈{off,occasional,everywhere}`,
    `PREMIUM_BASE_URL` (defaults to OpenRouter).
- `pyproject.toml`: add `opencv-python-headless>=4.8`, `numpy>=1.24` as **optional** extra
  `[webcam]` so the core install stays slim; import guarded at runtime.

**Test:** schema migration idempotency; `Settings.from_env` parsing + `validate()` for every new knob.

---

## Phase 1 — Screen-diff idle gate (token saver)

**Files:** new `lifescope/framediff.py`; `capture.py`; `tracker.py`

- `framediff.py`: `def changed_fraction(prev, curr) -> float` using a downscaled grayscale absdiff
  (Pillow only if webcam extra absent; numpy if present). Pure, fast (<2 ms on a thumbnail).
- `MonitorCapturer` keeps the last frame **per `monitor_index`** (dict, so monitors never conflict).
  On capture, compute change vs the same monitor's previous frame.
- `tracker._tick`: if `changed_fraction < IDLE_DIFF_THRESHOLD` and `IDLE_SKIP_AI`, **skip the vision
  call**, store a lightweight `idle` snapshot (new `category` path or a `parse_error`-style flag —
  decision: add `is_idle` column rather than overload `break`) with `interval_minutes` still counted.
  Saves OpenRouter tokens on static screens exactly as requested.

**Test:** identical frames → idle (no AI); >5% change → AI path. Per-monitor independence.

---

## Phase 2 — Webcam presence sensor (local, never transmitted)

**Files:** new `lifescope/presence.py`; `tracker.py`; `storage/database.py`

- `presence.py`: `PresenceDetector` using OpenCV Haar cascade (`haarcascade_frontalface_default.xml`,
  ships with opencv). `sample() -> PresenceSample{present, faces, sitting_seconds}`. Grabs one frame,
  runs detection, **immediately discards the image** — only the boolean + counters persist. Tracks
  continuous-sitting duration (present across consecutive polls). Fail-open: no camera / extra not
  installed → returns `present=None` (unknown), daemon unaffected.
- Runs on its own cadence (`WEBCAM_POLL_SECONDS`, default 60 s) decoupled from the screenshot
  interval — a tiny timer thread in the tracker, or sampled at each tick. Writes to `presence` table.
- This activates Tier-B Embodiment signals (sitting bout, microbreak cadence) → they go live.

**Test:** injected fake frame grabber + fake cascade; presence transitions; sitting accumulation;
camera-absent degradation. Assert no image bytes ever leave the function.

---

## Phase 3 — The HMI engine

**Files:** new `lifescope/analytics/index.py`; `analytics/queries.py`; `storage/database.py`

- `index.py`: pure functions, mirroring `queries.py` style. `compute_hmi(snapshots, presence,
  sessions, nudges, settings, now) -> HmiResult{score, coverage, sub_scores, state_timeline,
  signals[]}`. Implements Signals 1,2,5,9,10,11 (Tier A) + 3,4,6 when presence present; weight
  renormalization over present signals; grind-factor flow protection; four-state classifier.
- New DB read methods: block detection (consecutive same-category runs with gap detection),
  presence joins, nudge-residue lookup. Reuse existing `raw_rows`/`timeline_rows` patterns.
- Wire into `build_report` as a new top-level key `hmi` (purely additive — existing report
  untouched). Cache into `daily_metrics`.

**Test:** golden fixtures per signal (flow marathon → ~0; eroding grind → negative; balanced day →
positive; late-night work → penalty; cheap-dopamine loop → negative). Coverage math with sensors
on/off.

---

## Phase 4 — Markdown prompt files + premium client

**Files:** new `lifescope/prompts/**`; new `lifescope/guidance.py`; `vision.py` refactor

- Ship the `prompts/` tree from the model (`_voice.md`, `_context.md`, `_examples.md`,
  `nudges/*.md`, `digests/*.md`). Packaged via `package-data`.
- Extract a small `LLMClient` base from `OpenRouterVisionClient` so vision + guidance + premium
  share key-rotation/fallback. `guidance.py`: `generate_nudge(type, context)` and
  `generate_digest(kind, report)` — load the markdown, fill `{variables}`, call the model
  (free for nudges; premium per `PREMIUM_MODE`). Short outputs, cheap.
- Premium: a second `KeyRing`/client from `PREMIUM_API_KEY`+`PREMIUM_MODEL`. `everywhere` → premium
  for all guidance; `occasional` → premium only for on-demand deep analysis (Phase 6).

**Test:** voice linter (banned words rejected, ≤12 words enforced); variable substitution; premium
routing per mode with a mocked HTTP session.

---

## Phase 5 — Nudge engine + cross-platform notifications

**Files:** new `lifescope/nudges.py`; new `lifescope/notify.py`; `tracker.py`; `storage/database.py`

- `notify.py`: `notify(title, body)` dispatching by platform — Linux `notify-send` (libnotify),
  macOS `osascript`/`terminal-notifier`, Windows `win10toast`/PowerShell toast. Fail-open to the
  rich console panel (existing `_render_alert` style) if no notifier. No new hard deps.
- `nudges.py`: `NudgeEngine.evaluate(state, hmi, presence, recent_nudges, settings, now) ->
  Nudge|None`. Encodes all suppression rules (flow-suppression, ≥20-min cooldown, ≤2/hr ceiling,
  quiet hours, fatigue down-tier from `nudges` outcomes), break-readiness triggers, and the bundling
  rule. Records every fire/snooze/decline to the `nudges` table (also feeds Signal 11).
- `tracker._tick` (and the presence timer): after analysis, call the engine; if it returns a nudge,
  render copy via `guidance.generate_nudge` and dispatch via `notify`.

**Test:** suppression matrix (mid-flow queues; cooldown blocks; ceiling caps; quiet hours);
trigger conditions; fatigue adaptation; table writes. notify dispatch mocked per platform.

---

## Phase 6 — CLI, weekly/daily deep analysis, dashboard

**Files:** `cli/__init__.py`, new `cli/coach.py`; `web/api.py`, `web/server.py`,
`web/frontend/src/*`, `analytics/report.py`

- New CLI: `lifescope coach` — on-demand deep analysis. Subcommands/flags:
  `--today | --week | --month` compile the period's snapshots+HMI into a compact text brief and send
  to the **premium** model (the "premium occasional" path you wanted), printing a rich narrative
  report. Also `lifescope hmi` for a quick terminal needle.
- `web/api.py`: add `hmi_payload` (needle + coverage + sub-scores + state timeline) and a
  `nudges_payload` (recent nudges/outcomes). New routes in `server.py`.
- Frontend: a **Human↔Machine gauge** card (`< Machine ——|—— Human >`) with coverage ring, the five
  sub-score bars, the four-state timeline ribbon, and a nudge history strip. Mirrors existing
  hand-rolled SVG chart style in `charts.ts`; rebuild `static/`.
- `analytics/report.py`: render HMI + state classifier in the terminal `overview`.

**Test:** API payload shapes (JSON-native); CLI brief assembly with mocked premium; report rendering.

---

## Phase 7 — Calibration + validation loop

**Files:** `analytics/index.py`, `storage/schema.sql`, `cli/coach.py` or dashboard

- Learn personal night-window/sleep-midpoint and per-signal percentiles over a 1–2 week window;
  store in `daily_metrics`/a small `profile` row; fall back to cold-start defaults before then.
- 1-tap daily energy/mood check (CLI prompt + dashboard widget) stored in a `checkins` table;
  surface a simple HMI-vs-energy correlation so the index is falsifiable.

**Test:** calibration with <1 week data uses defaults; percentile math; checkin storage.

---

## Cross-cutting

- **Commits:** one per phase (conventional commits, no co-author), per the repo's git conventions;
  graphify hook rebuilds the graph each commit.
- **Backwards compatible:** every addition is additive — existing `track`, `overview`, `dashboard`,
  reports, and tests keep working. New columns are nullable; new settings default off/safe.
- **Lightweight:** core install unchanged; webcam is an opt-in extra; notifications use OS-native
  tools; HMI is pure-Python over SQLite.

## Suggested changes / open decisions for review
1. **Idle snapshots:** add an `is_idle` column vs. reuse `break`+`parse_error`. Plan assumes a clean
   `is_idle` column (keeps analytics honest). Confirm.
2. **Webcam cadence:** 60 s presence poll, independent of the 5-min screenshot tick. Confirm or tie
   them together to save a thread.
3. **Eye-rest 20-20-20:** model recommends a *passive peripheral timer*, not an active popup (gaze
   can't be confirmed, 3/hr would blow the nudge ceiling). Plan follows that. OK?
4. **Premium occasional scope:** wired to `lifescope coach --today/--week/--month` (manual). Want an
   automatic weekly digest too (e.g., Sunday night), or strictly on-demand?
5. **Phase order:** 1 (token-saving idle gate) and 5 (nudges) deliver the most felt value fastest;
   3 (HMI) is the centerpiece. Happy to reorder if you want the gauge first.
