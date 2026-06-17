# LifeScope — AI Productivity Intelligence System


> Your personal productivity operating system. Self-hosted. Private. Ruthlessly honest.
> 
> It monitors both your monitors. Sends screenshots to a free AI vision model. Builds a complete intelligence profile of how you *actually* spend your time — not how you *think* you spend it.

---

## What It Does

- Takes random-interval screenshots (10–30 min) of **every connected monitor**
- Sends each screenshot to a **free vision model** via OpenRouter
- AI returns structured JSON: activity, category, focus score, dopamine level, discipline alert
- Stores everything in a local SQLite database — nothing leaves your machine except the screenshot to OpenRouter
- Auto-starts when your laptop opens, gracefully shuts down when it closes
- `overview.py` gives you a rich terminal report: daily, weekly, monthly, or any date range

---

## Project Structure

```
lifescope/
├── tracker.py              # Main daemon — screenshots + AI analysis loop
├── overview.py             # Analytics CLI — all your reports
├── config.py               # Central configuration
├── setup.py                # One-time installation & autostart setup
├── requirements.txt        # Python dependencies
├── .env.example            # API key template
├── README.md               # This file
└── data/
    ├── screenshots/        # Organized: YYYY/MM/DD/HH-MM-SS_monitor{N}.jpg
    └── lifescope.db        # SQLite database (auto-created by setup.py)
```
NOTE: This must be coded at FAANG level , forget the project structure , and free to refurbuis it , remember FAANG level 

---

## File Specifications

---

### `config.py`

Central configuration. All tunable values live here. No magic numbers scattered across files.

```python
import os
from dotenv import load_dotenv

load_dotenv()

# ── OpenRouter ──────────────────────────────────────────────────────────────
OPENROUTER_API_KEY     = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL    = "https://openrouter.ai/api/v1/chat/completions"
VISION_MODEL           = "google/gemini-2.0-flash-exp:free"

# ── Screenshot Settings ──────────────────────────────────────────────────────
MIN_INTERVAL_MINUTES   = 10          # Minimum random interval
MAX_INTERVAL_MINUTES   = 30          # Maximum random interval
SCREENSHOT_QUALITY     = 85          # JPEG quality 1–100
MAX_IMAGE_WIDTH        = 1280        # Resize wider screenshots before sending
SAVE_SCREENSHOTS       = True        # Set False to delete after analysis

# ── Paths ────────────────────────────────────────────────────────────────────
SCREENSHOT_DIR         = "data/screenshots"
DB_PATH                = "data/lifescope.db"

# ── Behavior ─────────────────────────────────────────────────────────────────
DISCIPLINE_ALERT_ENABLED = True      # Print colored warning on distraction
LOG_LEVEL                = "INFO"
API_TIMEOUT_SECONDS      = 30        # Per API call timeout
API_MAX_RETRIES          = 1         # Retry count on failure
```

---

### `tracker.py` — The Daemon

**Purpose:** Runs silently in the background forever (until the system shuts down or SIGINT/SIGTERM is received). Captures screenshots, sends to AI, stores results.

#### Core Loop Logic

```
START
  ├── Initialize DB connection
  ├── Create new session_id (uuid4)
  ├── Register session in `sessions` table
  └── LOOP:
        ├── Capture screenshot of each monitor (mss library)
        ├── For each monitor screenshot:
        │     ├── Compress/resize to max 1280px width (PIL)
        │     ├── Convert to base64 JPEG
        │     ├── Send to OpenRouter with master prompt
        │     ├── Parse JSON response
        │     └── INSERT row into `snapshots` table
        ├── Print summary to console (colored, rich formatting)
        ├── Calculate next_interval = random.randint(MIN, MAX) * 60
        ├── Print "Next capture in X minutes"
        └── time.sleep(next_interval)
```

#### Screenshot Capture

Use the `mss` library. It captures each monitor as a separate screenshot.

```python
import mss
import mss.tools

with mss.mss() as sct:
    monitors = sct.monitors[1:]   # Index 0 is the "all monitors" virtual screen
    for i, monitor in enumerate(monitors):
        screenshot = sct.grab(monitor)
        # Convert to PIL Image, then compress
```

#### Image Preprocessing Before Sending to API

1. Convert `mss` screenshot to PIL Image via `Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")`
2. If width > MAX_IMAGE_WIDTH: resize proportionally
3. Save to `BytesIO` buffer as JPEG at SCREENSHOT_QUALITY
4. Base64-encode the buffer: `base64.b64encode(buffer.getvalue()).decode("utf-8")`
5. If SAVE_SCREENSHOTS is True: also save to disk at path `SCREENSHOT_DIR/YYYY/MM/DD/HH-MM-SS_monitor{i}.jpg`

#### OpenRouter API Call

```python
import requests, base64, json

def analyze_screenshot(image_b64: str) -> dict:
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://lifescope.local",
        "X-Title": "LifeScope Productivity Tracker"
    }
    payload = {
        "model": VISION_MODEL,
        "max_tokens": 400,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_b64}"
                        }
                    },
                    {
                        "type": "text",
                        "text": MASTER_PROMPT   # see below
                    }
                ]
            }
        ]
    }
    response = requests.post(
        OPENROUTER_BASE_URL,
        headers=headers,
        json=payload,
        timeout=API_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    raw_text = response.json()["choices"][0]["message"]["content"]
    # Strip any markdown fences before parsing
    clean = raw_text.strip().strip("```json").strip("```").strip()
    return json.loads(clean)
```

Wrap in try/except. On failure: log error, set `parse_error=True`, store `raw_response`, continue — never crash the daemon.

#### Console Output Format

Use `rich` library for colored terminal output.

```
[14:32:05] 📸  Capturing all monitors...
           Monitor 0 → 1280×720 @ 85% JPEG
           Monitor 1 → 1920×1080 @ 85% JPEG

[14:32:09] 🧠  Analysis complete
           ┌─ Monitor 0 ──────────────────────────────────────────┐
           │  Activity    : Writing Python script                  │
           │  Category    : deep_work                             │
           │  App         : VS Code                               │
           │  Focus Score : 92/100 ████████████████████           │
           │  Dopamine    : LOW ✓                                  │
           └──────────────────────────────────────────────────────┘
           ┌─ Monitor 1 ──────────────────────────────────────────┐
           │  Activity    : Reading Python docs                    │
           │  Category    : learning                              │
           │  App         : Chrome                                │
           │  Focus Score : 85/100 █████████████████              │
           │  Dopamine    : MEDIUM                                 │
           └──────────────────────────────────────────────────────┘

[14:32:09] ⏳  Next capture in 17 minutes  (15:49:09)
```

#### Discipline Alert Format (red, bold)

```
[14:45:22] ⚠️  DISCIPLINE ALERT ─────────────────────────────────
           Monitor 1: YouTube Shorts detected
           Focus: 12/100  |  Dopamine: HIGH  |  App: Chrome
           You've triggered 4 alerts today.
           ────────────────────────────────────────────────────────
```

#### Graceful Shutdown

```python
import signal, sys

def shutdown_handler(signum, frame):
    print("\n[LifeScope] Shutting down gracefully...")
    # Update session ended_at in DB
    db_update_session_end(session_id)
    conn.close()
    sys.exit(0)

signal.signal(signal.SIGINT,  shutdown_handler)
signal.signal(signal.SIGTERM, shutdown_handler)
```

On Windows, also handle `CTRL_CLOSE_EVENT` via `ctypes`.

---

### `overview.py` — The Analytics CLI

**Purpose:** Query and display productivity intelligence from the terminal.

#### Dependencies for output

Use `rich` library: `rich.table`, `rich.console`, `rich.panel`, `rich.progress`, `rich.text`. Use `click` for CLI argument parsing.

#### CLI Interface

```bash
# Daily
python overview.py --date today
python overview.py --date "2026-06-14"
python overview.py --date "June 14"

# Weekly
python overview.py --week                   # Current Mon–Sun
python overview.py --week 1                 # Last week
python overview.py --week 2                 # 2 weeks ago

# Monthly
python overview.py --month                  # Current month
python overview.py --month june             # Named month (current year)
python overview.py --month "2026-05"        # Specific month

# Custom range
python overview.py --start "2026-06-01" --end "2026-06-14"

# Section filter (combines with any date flag above)
python overview.py --week --section focus
python overview.py --week --section distraction
python overview.py --week --section dopamine
python overview.py --week --section health
python overview.py --week --section deep_work
python overview.py --week --section learning
python overview.py --week --section apps

# Export
python overview.py --week --export json
python overview.py --month --export csv

# Streaks
python overview.py --streaks
```

#### Click Decorator Structure

```python
import click

@click.command()
@click.option("--date",    default=None, help="Date: 'today', 'June 14', or 'YYYY-MM-DD'")
@click.option("--week",    default=None, is_flag=False, flag_value=0, type=int, help="Week offset (0=current)")
@click.option("--month",   default=None, help="Month name or YYYY-MM")
@click.option("--start",   default=None, help="Range start YYYY-MM-DD")
@click.option("--end",     default=None, help="Range end YYYY-MM-DD")
@click.option("--section", default=None, help="Section filter")
@click.option("--export",  default=None, type=click.Choice(["json","csv"]), help="Export format")
@click.option("--streaks", is_flag=True, help="Show discipline streaks")
def main(date, week, month, start, end, section, export, streaks):
    ...
```

#### Date Resolution Logic

```python
from datetime import datetime, timedelta, date
import re

def resolve_date_range(date_arg, week_arg, month_arg, start_arg, end_arg):
    today = date.today()
    
    if date_arg:
        if date_arg.lower() == "today":
            d = today
        elif re.match(r"\d{4}-\d{2}-\d{2}", date_arg):
            d = datetime.strptime(date_arg, "%Y-%m-%d").date()
        else:  # "June 14" style
            d = datetime.strptime(f"{date_arg} {today.year}", "%B %d %Y").date()
        return d, d
    
    if week_arg is not None:
        offset = week_arg  # 0 = current, 1 = last week, etc.
        week_start = today - timedelta(days=today.weekday()) - timedelta(weeks=offset)
        week_end   = week_start + timedelta(days=6)
        return week_start, week_end
    
    if month_arg:
        if month_arg.lower() in ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"] \
           or month_arg.lower() in ["january","february","march","april","may","june","july",
                                     "august","september","october","november","december"]:
            month_arg = f"{today.year}-{datetime.strptime(month_arg, '%B').month:02d}" \
                        if len(month_arg) > 3 else \
                        f"{today.year}-{datetime.strptime(month_arg, '%b').month:02d}"
        year, month = map(int, month_arg.split("-"))
        from calendar import monthrange
        last_day = monthrange(year, month)[1]
        return date(year, month, 1), date(year, month, last_day)
    
    if start_arg and end_arg:
        return datetime.strptime(start_arg, "%Y-%m-%d").date(), \
               datetime.strptime(end_arg,   "%Y-%m-%d").date()
    
    return today, today  # default: today
```

#### Full Report Output Structure

When no `--section` flag is given, print all sections in order:

```
╔══════════════════════════════════════════════════════════════════════╗
║            LifeScope  ·  Week of Jun 9 – Jun 14, 2026               ║
╚══════════════════════════════════════════════════════════════════════╝

📊  OVERVIEW
    Total tracked time : 47h 23m
    Screenshots taken  : 284
    Monitors analyzed  : 2
    Avg focus score    : 67/100

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🎯  TIME BREAKDOWN
    deep_work      ████████████████████░░░░  22h 10m   46.7%
    learning       ███████░░░░░░░░░░░░░░░░░   9h 05m   19.1%
    communication  ██████░░░░░░░░░░░░░░░░░░   7h 40m   16.2%
    distraction    ████░░░░░░░░░░░░░░░░░░░░   6h 20m   13.3%
    break          ██░░░░░░░░░░░░░░░░░░░░░░   2h 08m    4.5%

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🧠  DOPAMINE PROFILE
    Low    (deep work · builds focus)     54%  ████████████████░░░░
    Medium (learning · moderate drain)    24%  ███████░░░░░░░░░░░░░
    High   (distraction · ruins focus)    22%  ██████░░░░░░░░░░░░░░

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📈  DAILY FOCUS SCORES
    Mon Jun 9   ████████████████████  83  ✓
    Tue Jun 10  ████████████████░░░░  71  ✓
    Wed Jun 11  ██████████░░░░░░░░░░  48  ⚠  (distraction spike 2–4 PM)
    Thu Jun 12  █████████████████░░░  76  ✓
    Fri Jun 13  ███████████████████░  81  ✓
    Sat Jun 14  ████████░░░░░░░░░░░░  39  ⚠  (weekend mode)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

⚠️  DISCIPLINE ALERTS
    Total this period : 23
    ─────────────────────────────────────────────
    YouTube (entertainment)   11 alerts   47.8%
    Twitter / X                7 alerts   30.4%
    Reddit                     5 alerts   21.7%
    ─────────────────────────────────────────────
    Peak distraction window : 2:00 PM – 4:00 PM

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🔥  TOP ACTIVITIES
    #1  Python development       14h 20m   ████████████████
    #2  Documentation reading     6h 15m   ███████
    #3  Email & communication     5h 40m   ██████
    #4  YouTube (educational)     3h 10m   ████
    #5  YouTube (distraction)     2h 50m   ███  ⚠

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🏥  HEALTH SECTION
    Sessions/day              :  3.2 avg
    Avg session length        :  2h 47m
    Late-night sessions       :  2  (after 11 PM)
    Break frequency           :  Every 94 min avg  (rec: every 60 min)
    Longest stretch no break  :  3h 40m  ⚠  (Tuesday)
    Recommendation            :  Set a 60-min break reminder.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💡  INSIGHTS & PATTERNS
    • Peak focus hours     : 7 AM – 12 PM  (avg score 84)
    • Worst hours          : 2 PM – 4 PM   (avg score 41)
    • Morning vs afternoon : 34% more focused in mornings
    • Distraction pattern  : Spikes after 90+ min of continuous deep work
    • Wednesday weakness   : Consistent distraction pattern mid-week

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

🏆  DISCIPLINE SCORE: 73/100
    You maintained deep work discipline 73% of tracked time.
    Last week: 68  (+5)  ↑ improving
    All-time best: 81
```

#### Section Filter Behavior

When `--section X` is passed, print only the header + that one section. Everything is still queried from DB; just the output is filtered.

| Section flag     | Shows                                         |
|------------------|-----------------------------------------------|
| `focus`          | Daily focus scores + avg                      |
| `distraction`    | Discipline alerts breakdown + peak times       |
| `dopamine`       | Dopamine profile percentages                  |
| `health`         | Health section only                           |
| `deep_work`      | Time breakdown filtered to deep_work category |
| `learning`       | Time breakdown filtered to learning category  |
| `apps`           | App usage breakdown table                     |

---

### Database Schema (`lifescope.db`)

Auto-created by `setup.py`. Use `sqlite3` stdlib only — no ORM.

```sql
CREATE TABLE IF NOT EXISTS snapshots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp        DATETIME  NOT NULL,
    date             DATE      NOT NULL,
    hour             INTEGER   NOT NULL,          -- 0..23
    monitor_index    INTEGER   NOT NULL,          -- 0, 1, 2…
    screenshot_path  TEXT,                        -- NULL if SAVE_SCREENSHOTS=False
    activity         TEXT,
    category         TEXT      NOT NULL,
    dopamine_level   TEXT      NOT NULL,
    focus_score      INTEGER   NOT NULL,
    app_name         TEXT,
    details          TEXT,
    discipline_alert INTEGER   DEFAULT 0,         -- 0/1 (SQLite has no BOOL)
    tags             TEXT,                        -- JSON array string
    interval_minutes INTEGER,
    parse_error      INTEGER   DEFAULT 0,
    raw_response     TEXT,
    session_id       TEXT      NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER  PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT     UNIQUE NOT NULL,
    started_at  DATETIME NOT NULL,
    ended_at    DATETIME,
    total_snaps INTEGER  DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_date      ON snapshots(date);
CREATE INDEX IF NOT EXISTS idx_timestamp ON snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_category  ON snapshots(category);
CREATE INDEX IF NOT EXISTS idx_session   ON snapshots(session_id);
```

#### Key Queries for `overview.py`

```sql
-- Category breakdown for a date range
SELECT category, COUNT(*) as cnt,
       SUM(interval_minutes) as total_minutes
FROM snapshots
WHERE date BETWEEN ? AND ?
  AND parse_error = 0
GROUP BY category;

-- Hourly focus average
SELECT hour, AVG(focus_score) as avg_focus
FROM snapshots
WHERE date BETWEEN ? AND ?
GROUP BY hour
ORDER BY hour;

-- Daily focus score
SELECT date, AVG(focus_score) as avg_focus
FROM snapshots
WHERE date BETWEEN ? AND ?
GROUP BY date
ORDER BY date;

-- Top discipline alert offenders
SELECT app_name, COUNT(*) as alert_count
FROM snapshots
WHERE date BETWEEN ? AND ?
  AND discipline_alert = 1
GROUP BY app_name
ORDER BY alert_count DESC
LIMIT 10;

-- Top activities
SELECT activity, SUM(interval_minutes) as total_minutes
FROM snapshots
WHERE date BETWEEN ? AND ?
  AND parse_error = 0
GROUP BY activity
ORDER BY total_minutes DESC
LIMIT 10;
```

---

### Master Prompt

This exact string is sent with every screenshot API call. Store it as a constant in `config.py` or in its own `prompt.py` file.

```
You are LifeScope, a precision productivity intelligence system.

Analyze this screenshot with ruthless accuracy.

Look at:
- What application is open and visible
- What content is on screen (code, video, article, social feed, terminal, etc.)
- What the user is ACTUALLY DOING — not just what app is open

Return ONLY a valid JSON object. No markdown fences. No explanation. No preamble. Raw JSON only.

{
  "activity": "<10-word max: what user is doing right now>",
  "category": "<deep_work|learning|distraction|communication|break>",
  "dopamine_level": "<low|medium|high>",
  "focus_score": <integer 0-100>,
  "app_name": "<primary visible application name>",
  "details": "<one sentence: exactly what is visible on this screen>",
  "discipline_alert": <true|false>,
  "tags": ["<tag1>", "<tag2>", "<tag3>"]
}

CATEGORY DEFINITIONS:
- deep_work: Active coding, writing, designing, analyzing data, building — user is PRODUCING output
- learning: Educational YouTube, courses, technical docs, non-fiction books, tutorials
- distraction: Social media (Instagram, Twitter/X, TikTok, Facebook), entertainment YouTube/Netflix, gaming, infinite scroll, memes
- communication: Email composing/reading, Slack, Discord, WhatsApp, Zoom/Meet calls, calendar
- break: Empty desktop, screensaver, system settings, file explorer idle, dark screen

DOPAMINE LEVEL:
- low: Sustained deep attention tasks (coding, writing, architecture) — builds focus capacity
- medium: Structured consumption (learning, reading, educational video) — moderate stimulation
- high: Infinite scroll, YouTube Shorts/Reels, social feeds, gaming — high dopamine drain, destroys focus capacity

FOCUS SCORE (0-100):
- 90-100: Deep flow state — demanding, complex, creative work
- 70-89: Productive with minor cognitive switching
- 50-69: Mixed — some productive, some passive or distracted
- 30-49: Mostly passive, light distraction
- 0-29: Full distraction, entertainment, or idle

DISCIPLINE ALERT = true when: social media feed visible, YouTube Shorts or Reels, entertainment streaming (Netflix/Prime), games, dating apps, or ANY clearly leisure activity during what appears to be a work session.

TAGS: 2-4 lowercase tags describing the content. Examples: ["python", "backend", "api"], ["youtube", "entertainment", "distraction"], ["email", "communication", "gmail"], ["docs", "reading", "reference"]

Return ONLY the JSON. Nothing else. Do not wrap in markdown.
```

---

### `setup.py` — One-Time Installer

Run once after cloning the repo. Does everything automatically.

#### What setup.py does

1. Creates `data/screenshots/` directory tree
2. Creates SQLite DB at `data/lifescope.db` and runs schema SQL
3. If `.env` doesn't exist: copies `.env.example` to `.env` and prompts user to enter their OpenRouter API key
4. Installs pip requirements: `pip install -r requirements.txt`
5. Detects OS and installs autostart entry:
   - **Linux**: writes `~/.config/autostart/lifescope.desktop`
   - **macOS**: writes `~/Library/LaunchAgents/com.lifescope.tracker.plist` and runs `launchctl load`
   - **Windows**: writes registry key `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` with value `"python <abs_path_to_tracker.py>"`
6. Prints success summary

#### Linux autostart (`~/.config/autostart/lifescope.desktop`)

```ini
[Desktop Entry]
Type=Application
Name=LifeScope Tracker
Exec=python /absolute/path/to/tracker.py
Hidden=false
NoDisplay=false
X-GNOME-Autostart-enabled=true
```

#### macOS LaunchAgent (`~/Library/LaunchAgents/com.lifescope.tracker.plist`)

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.lifescope.tracker</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>/absolute/path/to/tracker.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/tmp/lifescope.log</string>
    <key>StandardErrorPath</key>
    <string>/tmp/lifescope_error.log</string>
</dict>
</plist>
```

#### Windows Registry (via `winreg`)

```python
import winreg, sys, os
key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                     r"Software\Microsoft\Windows\CurrentVersion\Run",
                     0, winreg.KEY_SET_VALUE)
tracker_path = os.path.abspath("tracker.py")
python_path  = sys.executable
winreg.SetValueEx(key, "LifeScope", 0, winreg.REG_SZ,
                  f'"{python_path}" "{tracker_path}"')
winreg.CloseKey(key)
```

---

## Dependencies (`requirements.txt`)

```
mss>=9.0.0
Pillow>=10.0.0
requests>=2.31.0
python-dotenv>=1.0.0
rich>=13.0.0
click>=8.1.0
```

**No other dependencies.** SQLite3 is Python stdlib.

---

## `.env.example`

```env
# Get your free API key at https://openrouter.ai
OPENROUTER_API_KEY=your_openrouter_api_key_here
```

---

## OpenRouter Free Vision Model Notes

**Model string:** `google/gemini-2.0-flash-exp:free`

This model supports vision (image input) and is on the OpenRouter free tier. It accepts the OpenAI-compatible messages format with image_url content blocks using base64 data URIs.

If this model becomes unavailable, fallback options (also free vision):
- `google/gemini-flash-1.5-8b:free`
- `meta-llama/llama-3.2-11b-vision-instruct:free`

The `HTTP-Referer` header in API calls is required by OpenRouter for free-tier usage tracking.

---

## Running LifeScope

```bash
# 1. Clone and install
git clone https://github.com/you/lifescope
cd lifescope
python setup.py               # installs deps, creates DB, sets up autostart

# 2. Add your API key
# Edit .env:  OPENROUTER_API_KEY=sk-or-...

# 3. Start tracking (also auto-starts on next boot)
python tracker.py

# 4. Run reports anytime
python overview.py --date today
python overview.py --week
python overview.py --week --section distraction
python overview.py --month
python overview.py --start "2026-06-01" --end "2026-06-14"
python overview.py --week --export json > this_week.json
python overview.py --streaks
```

---

## Implementation Notes for Code Generator

1. **`tracker.py` must be a clean daemon.** No user input required after start. `while True` + `time.sleep()`. The only thing that stops it is a signal or system shutdown.

2. **Thread model for multi-monitor:** Capture all monitors sequentially (not in parallel) to avoid mss race conditions. Analyze them sequentially too — they can both fail independently without crashing each other.

3. **SQLite thread safety:** Open a new connection inside `tracker.py` main thread. Use `check_same_thread=False` only if using threads. Since this is single-threaded, keep it simple.

4. **`overview.py` uses `rich` for everything visual:** `rich.table.Table` for breakdowns, `rich.panel.Panel` for sections, `rich.progress.BarColumn` for the ASCII bars, `rich.console.Console` for printing. Do not use `print()` directly.

5. **ASCII bar generation for focus scores:**
   ```python
   def make_bar(value: int, max_val: int = 100, width: int = 20) -> str:
       filled = int((value / max_val) * width)
       return "█" * filled + "░" * (width - filled)
   ```

6. **Session ID:** `import uuid; session_id = str(uuid.uuid4())` at daemon startup. All `snapshots` rows from one daemon run share this `session_id`.

7. **`interval_minutes` in snapshots:** Store the actual interval that was used for the PREVIOUS wait — so each row records "how long ago was the last screenshot before this one." Useful for accurate time-weighted calculations in `overview.py`.

8. **Time weighting in `overview.py`:** When calculating "hours spent on X," use `SUM(interval_minutes)` grouped by category, not `COUNT(*) * AVG_INTERVAL`. This is more accurate since intervals are random.

9. **Tags storage:** JSON string in DB. When inserting: `json.dumps(tags_list)`. When reading: `json.loads(tags_str)`.

10. **`--streaks` flag in `overview.py`:** Query consecutive days where avg_focus_score > 60 (or any threshold). A "discipline streak" is the count of consecutive days without triggering more than N discipline alerts. Display current streak and longest streak.

11. **`--export json` in `overview.py`:** Dump the computed stats dict (not the raw DB rows) as pretty-printed JSON to stdout. User can pipe: `python overview.py --week --export json > report.json`.

12. **Windows SIGTERM alternative:** Windows doesn't send SIGTERM cleanly on shutdown. Register a `win32api.SetConsoleCtrlHandler` or rely on the atexit module: `import atexit; atexit.register(cleanup_fn)`.

13. **Screenshot path creation:** `os.makedirs(path, exist_ok=True)` before saving. Never assume the directory exists.

14. **No external logging framework:** Use Python's `logging` stdlib with `logging.basicConfig(level=config.LOG_LEVEL)`. Log file at `data/lifescope.log`.

15. **Privacy mode:** If `SAVE_SCREENSHOTS=False` in config, delete the local JPEG immediately after base64-encoding it for the API call. The screenshot never touches disk.

---

## Privacy & Security

- All analysis data stays in `data/lifescope.db` on your machine.
- Screenshots are sent to OpenRouter (and through it, to Google's Gemini API) for analysis only. They are not stored by LifeScope on disk if `SAVE_SCREENSHOTS=False`.
- Your OpenRouter API key is stored in `.env` only — never hardcoded.
- The `.env` and `data/` directory should be in `.gitignore`.

---

## Extending LifeScope

Ideas for future features (implement if desired):

- **Web dashboard:** Flask/FastAPI server with Chart.js graphs served at localhost:5000
- **Daily digest email:** send yourself a summary email via SMTP each night at 11 PM
- **Pomodoro integration:** auto-detect 25-min focus blocks and 5-min breaks
- **Goal tracking:** set a daily "deep_work minimum" and alert when you're falling behind
- **AI weekly coach:** at end of each week, send the weekly stats to Claude/GPT for personalized behavioral recommendations
- **App blocklist enforcement:** on discipline_alert, trigger a system notification or OS-level URL block via /etc/hosts
- **Multi-device sync:** replace SQLite with a lightweight cloud DB (Turso/LibSQL) to track across devices

---

*LifeScope — See yourself clearly. Win your days.*
