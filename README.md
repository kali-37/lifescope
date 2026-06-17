# LifeScope

**Your personal productivity operating system. Self-hosted. Private. Ruthlessly honest.**

LifeScope periodically screenshots **every connected monitor**, sends each frame to a
free **vision model** via [OpenRouter](https://openrouter.ai), and stores a structured
analysis — activity, category, focus score, dopamine load, discipline alert — in a local
SQLite database. The `lifescope overview` CLI then turns that data into honest,
terminal-native reports of how you *actually* spend your time, not how you *think* you do.

Nothing leaves your machine except the screenshot sent to OpenRouter for analysis.

---

## Headline feature: API-key rotation that multiplies your free quota

OpenRouter's free vision tier is rate-limited and credit-limited **per key**. LifeScope is
built to be fed **several** free keys at once and rotates across them on every request:

- Calls are spread **round-robin** across the whole ring of keys.
- When a key returns **HTTP 429** (rate limited) it is put on an **exponential-backoff
  cooldown** and the next key is tried immediately.
- When a key returns **HTTP 402** (out of credit) or **401/403** (bad key) it is given a
  long **1-hour cooldown** and skipped.
- A model-level error (**400/404**) does **not** penalize the key — LifeScope falls back to
  the next free vision model instead.
- If *every* key is cooling down, the daemon degrades gracefully: it picks the key that
  recovers soonest rather than crashing, and records a `parse_error` row so the gap is
  visible in reports instead of silently lost.

Because each free key has its own independent quota, **N free keys give you roughly N×
the free usage** — and the daemon rides straight through any single key getting throttled.

### `OPENROUTER_KEYS` format

Configure keys in `.env`. The parser (`lifescope.credentials.KeyRing`) accepts three forms:

```dotenv
# 1. Labelled list (recommended — labels show up in logs, masked):
OPENROUTER_KEYS=[sk-or-v1-aaa|personal, sk-or-v1-bbb|work, sk-or-v1-ccc|spare]

# 2. Plain comma-separated list:
OPENROUTER_KEYS=sk-or-v1-aaa,sk-or-v1-bbb,sk-or-v1-ccc

# 3. Single key (back-compat):
OPENROUTER_API_KEY=sk-or-v1-aaa
```

The `key|label` syntax attaches a human-friendly label to each key so log lines read
`sk-or-v1-aaaa…wxyz (work)` — the key value itself is always masked. Surrounding `[ ]`
brackets and whitespace are tolerated, and duplicate keys are collapsed.

---

## Installation

LifeScope is a proper Python package (`pip install -e .`). Requires **Python 3.10+**.

```bash
# 1. Clone the repo
git clone <your-fork-url> lifescope
cd lifescope

# 2. Create and activate a virtualenv
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Install the package (editable) — pulls in mss, Pillow, requests,
#    python-dotenv, rich, click
pip install -e .

# Optional: dev extras (pytest, ruff, mypy)
pip install -e ".[dev]"
```

This installs the `lifescope` console script (and `python -m lifescope` works too).

---

## Configuration

```bash
cp .env.example .env
```

Then edit `.env` and add your OpenRouter key(s) — get free ones at
<https://openrouter.ai/keys>:

```dotenv
OPENROUTER_KEYS=[sk-or-v1-your-first-key|account_one, sk-or-v1-your-second-key|account_two]
```

Everything else has sensible defaults in `lifescope/config.py` and can be overridden via
`.env` (env vars win over `.env`):

| Variable                   | Default                                | Meaning                                            |
|----------------------------|----------------------------------------|----------------------------------------------------|
| `VISION_MODEL`             | `google/gemini-2.0-flash-exp:free`     | Primary model; free fallbacks tried automatically  |
| `MIN_INTERVAL_MINUTES`     | `10`                                   | Minimum random gap between captures                |
| `MAX_INTERVAL_MINUTES`     | `30`                                   | Maximum random gap between captures                |
| `SCREENSHOT_QUALITY`       | `85`                                   | JPEG quality (1–100)                               |
| `MAX_IMAGE_WIDTH`          | `1280`                                 | Wider frames are downscaled before sending         |
| `SAVE_SCREENSHOTS`         | `true`                                 | If `false`, JPEGs are never written to disk        |
| `DISCIPLINE_ALERT_ENABLED` | `true`                                 | Show the red distraction alert panel               |
| `LOG_LEVEL`                | `INFO`                                 | stdlib logging level                               |
| `API_TIMEOUT_SECONDS`      | `30`                                   | Per-call HTTP timeout                              |
| `API_MAX_RETRIES`          | `1`                                    | Retry count on failure                             |
| `KEY_COOLDOWN_SECONDS`     | `60`                                   | Base cooldown for a rate-limited key (backs off)   |

Configuration is validated on load, so bad values fail fast with a clear message.

---

## Running the tracker

Start the capture daemon. It runs until you stop it with `Ctrl-C` (SIGINT) or the system
shuts down (SIGTERM), then closes the session cleanly:

```bash
lifescope track
# or, equivalently:
python -m lifescope track
```

Each cycle the daemon captures every monitor, downscales and JPEG-encodes each frame,
sends it through the rotating key ring to the vision model, stores the analysis, and prints
a live Rich summary:

```
[14:32:05] 📸  Capturing all monitors...
           Monitor 0 → 1280×720 @ 85% JPEG
           Monitor 1 → 1920×1080 @ 85% JPEG
┌─ Monitor 0 ──────────────────────────────────────────┐
│  Activity  Writing Python script                       │
│  Category  deep_work                                   │
│  App       VS Code                                     │
│  Focus     92/100  ██████████████████░░                │
│  Dopamine  LOW                                         │
└────────────────────────────────────────────────────────┘
[14:32:09] ⏳  Next capture in 17 minutes  (14:49:09)
```

The interval between captures is randomized in the configured `MIN`–`MAX` range. A
`raw`/`parse_error` row is recorded if every model/key combination is exhausted, so the
daemon never crashes on an API hiccup.

---

## Autostart on login

Register LifeScope to launch on every login (and prepare the data dir + database):

```bash
lifescope setup                  # bootstrap + install autostart for your OS
lifescope setup --no-autostart   # bootstrap only (create dirs/DB, seed .env)
lifescope setup --uninstall      # remove the autostart entry / service
```

`setup` is cross-platform — it picks the right mechanism for `sys.platform`:

| Platform  | Mechanism                                                                 |
|-----------|---------------------------------------------------------------------------|
| Linux     | **systemd user service** `lifescope.service` (supervised) — `.desktop` fallback |
| macOS     | `~/Library/LaunchAgents/com.lifescope.tracker.plist` + `launchctl`        |
| Windows   | `HKCU\…\CurrentVersion\Run` value `LifeScope` (via `winreg`)              |

The entry launches `<your-python> -m lifescope track`, using the interpreter that
ran `setup` (your virtualenv when invoked through the installed CLI).

### Linux: supervised service + sleep/wake handling

On Linux, `setup` installs a **systemd *user* service** rather than a fire-and-forget
`.desktop` entry (it falls back to `.desktop` only if `systemctl --user` is unavailable).
A user service is the right unit because the tracker screenshots your *graphical* session,
so it must run inside it — the unit is tied to `graphical-session.target`, starts at login,
and stops at logout. What you get:

- **Supervision** — `Restart=on-failure` brings the daemon back if it ever crashes.
- **Monitor sleep → auto-pause.** A built-in **activity gate** polls screen state
  (`loginctl` lock/idle hints, per-monitor DPMS via `hyprctl`/`xset`). When every display
  is in power-save or the session is locked, capture **pauses** — no wasted API quota or
  disk — and **resumes the instant the screen wakes**. The gate *fails open*: if no probe
  is available it keeps capturing rather than silently stopping.
- **System suspend → handled natively.** On full suspend the process freezes with the
  system and resumes on wake; combined with the activity gate, no cron or manual restart is
  ever needed.

Manage it like any other unit:

```bash
systemctl --user status lifescope        # is it running / paused?
journalctl --user -u lifescope -f        # live logs
systemctl --user restart lifescope       # restart after a config change
lifescope setup --uninstall              # stop + disable + remove the unit
```

You can tune the gate via `.env`: `PAUSE_WHEN_IDLE` (default `true`) and
`IDLE_POLL_SECONDS` (default `20`, how often it re-checks while paused).

---

## Web dashboard: `lifescope dashboard`

A local, framework-free web dashboard — vanilla **TypeScript + HTML/CSS**, no React, no
build-time dependencies beyond `tsc`, served entirely from the Python standard library.

```bash
lifescope dashboard                 # serve on http://127.0.0.1:8765 and open a browser
lifescope dashboard --port 9000     # custom port
lifescope dashboard --no-browser    # don't auto-open
```

It reuses the **exact same** `build_report()` that powers `lifescope overview`, so the
terminal report and the dashboard can never disagree. Features:

- **Range selector** — Today / Yesterday / 7d / This week / Last week / 30d / This month.
- **Overview cards** — tracked time, average focus, discipline score, sessions, alerts.
- **Charts (hand-rolled SVG)** — a time-breakdown donut, focus-by-hour area chart, and
  horizontal bar lists for top activities, apps/sites, and dopamine load.
- **Live daemon panel** — polls a heartbeat every 5s: running / paused (for monitor sleep) /
  stopped, last-capture time, next-capture ETA, snapshots this session.
- **Live key-rotation panel** — per-key success/failure counts and cooldown timers, so you
  can watch the OpenRouter key ring rotate in real time (keys are masked).
- **Focus streak strip** — a GitHub-style heatmap of daily focus.

The server binds to `127.0.0.1` by default (the dashboard exposes your full activity
history — it is **not** meant to face the network). Static-file serving is path-traversal
hardened. To rebuild the frontend after editing the TypeScript:

```bash
cd lifescope/web/frontend && npm install && npm run build   # → ../static/*.js
```

The compiled `static/*.js` is committed, so the dashboard runs without Node installed; you
only need Node to modify it.

---

## Reporting: `lifescope overview`

Query your productivity intelligence from the terminal. Date selectors resolve to an
inclusive `[start, end]` span (priority: `--start/--end` > `--date` > `--week` > `--month`
> default today).

```bash
# Daily
lifescope overview --date today
lifescope overview --date "2026-06-14"
lifescope overview --date "June 14"

# Weekly (Mon–Sun); offset 0 = current, 1 = last week, 2 = two weeks ago …
lifescope overview --week
lifescope overview --week 1
lifescope overview --week 2

# Monthly
lifescope overview --month                  # current month
lifescope overview --month june             # named month, current year
lifescope overview --month "2026-05"        # specific month

# Custom range
lifescope overview --start "2026-06-01" --end "2026-06-14"

# Section filter (combines with any date flag above)
lifescope overview --week --section focus
lifescope overview --week --section distraction
lifescope overview --week --section dopamine
lifescope overview --week --section health
lifescope overview --week --section deep_work
lifescope overview --week --section learning
lifescope overview --week --section apps

# Export the computed stats (pipe to a file)
lifescope overview --week --export json > this_week.json
lifescope overview --month --export csv

# Discipline streaks
lifescope overview --streaks
```

With no `--section`, the full report prints every section in order: **Overview → Time
Breakdown → Dopamine Profile → Daily Focus Scores → Discipline Alerts → Top Activities →
Health → Insights → Discipline Score**. With `--section X`, only the header plus that one
section is rendered:

| Section flag  | Shows                                          |
|---------------|------------------------------------------------|
| `focus`       | Daily focus scores + average                   |
| `distraction` | Discipline-alert breakdown + peak times        |
| `dopamine`    | Dopamine profile percentages                   |
| `health`      | Health section only                            |
| `deep_work`   | Time breakdown filtered to the deep_work bucket |
| `learning`    | Time breakdown filtered to the learning bucket  |
| `apps`        | App-usage breakdown table                      |

Time is **interval-weighted**: hours per category come from `SUM(interval_minutes)`, not
raw screenshot counts, so the randomized intervals are accounted for accurately.

---

## Package structure

A proper installable package (not the flat-script layout):

```
lifescope/
├── __init__.py            # package metadata (__version__)
├── __main__.py            # enables `python -m lifescope`
├── config.py              # typed, validated Settings loaded from .env (get_settings)
├── models.py              # domain dataclasses + Category/Dopamine enums, Analysis, Snapshot, Session
├── credentials.py         # KeyRing: cooldown-aware round-robin over OpenRouter keys
├── prompt.py              # the master vision prompt, versioned on its own
├── capture.py             # MonitorCapturer — mss screenshots → downscaled base64 JPEG frames
├── vision.py              # OpenRouterVisionClient — HTTP calls, key rotation, model fallback
├── tracker.py             # Tracker — capture → analyse → store loop + activity gate + heartbeat
├── activity.py            # ActivityGate — screen-state detection (lock/idle/DPMS) for pause/resume
├── runtime_status.py      # StatusWriter/read_status — atomic status.json heartbeat for the dashboard
├── app.py                 # composition root: build_database / build_keyring / build_tracker
├── logging_setup.py       # stdlib logging with a Rich console handler + rotating file handler
├── setup_autostart.py     # `lifescope setup`: bootstrap + systemd/.desktop/launchd/winreg autostart
├── service_linux.py       # systemd user-service install/uninstall + unit rendering
├── storage/
│   ├── __init__.py        # exports Database
│   └── database.py        # SQLite DAO: schema migration + all overview/report queries
├── analytics/
│   ├── __init__.py
│   ├── ranges.py          # RangeSpec + resolve_range — parse --date/--week/--month/--start/--end
│   └── queries.py         # higher-level analytics computed from the DAO
├── web/
│   ├── api.py             # JSON API payloads (report/status/streaks/meta) reusing build_report
│   ├── server.py          # stdlib ThreadingHTTPServer — /api/* + hardened static serving
│   ├── static/            # compiled dashboard: index.html, styles.css, *.js (committed)
│   └── frontend/          # TypeScript source (src/*.ts) + tsconfig — compiled to ../static
└── cli/
    ├── __init__.py        # Click group `main`, wires up subcommands
    ├── track.py           # `lifescope track`
    ├── overview.py        # `lifescope overview`
    └── dashboard.py       # `lifescope dashboard`

data/                      # created at runtime (gitignored)
├── screenshots/           # YYYY/MM/DD/HH-MM-SS_monitor{N}.jpg  (only if SAVE_SCREENSHOTS=true)
├── lifescope.db           # SQLite database
├── status.json            # daemon heartbeat read by the dashboard
└── lifescope.log          # rotating daemon log
```

---

## Privacy & security

- **Local-first.** All analysis lives in `data/lifescope.db` on your machine. The
  `overview` CLI reads only from that local database.
- **What leaves your machine:** only the screenshot image is sent to OpenRouter (and
  through it to the model provider, e.g. Google's Gemini API) for analysis — nothing else.
- **No-disk mode:** set `SAVE_SCREENSHOTS=false` and the JPEG is base64-encoded for the API
  call and never written to disk.
- **Secrets stay in `.env`.** API keys are read from `.env` / the environment only, never
  hardcoded, and are always **masked** in logs (`sk-or-v1-aaaa…wxyz (label)`).
- `.env` and `data/` are gitignored — keys and captures are never committed.

---

## Running tests

```bash
pip install -e ".[dev]"   # if you haven't already
pytest                     # uses the config in pyproject.toml (testpaths = tests/)
pytest -q tests/test_credentials.py   # a single file
pytest --cov=lifescope     # with coverage (pytest-cov)
```

Tooling is configured in `pyproject.toml`: **ruff** for lint/format, **mypy** for type
checking.

```bash
ruff check .
mypy lifescope
```

---

*LifeScope — See yourself clearly. Win your days.*
