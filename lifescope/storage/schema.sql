-- LifeScope database schema. Idempotent: safe to run on every startup.

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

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
    -- 1 when the screen-diff idle gate skipped the vision call (static screen).
    -- An idle row counts toward time but carries no model-inferred activity, so
    -- analytics treat it distinctly from a real `break`. See database.py migration
    -- which back-fills this column on pre-existing databases.
    is_idle          INTEGER   DEFAULT 0,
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

-- Calm-tech nudge ledger. Every fire/snooze/decline is recorded so the engine can
-- enforce cooldowns, the per-hour ceiling, and fatigue down-tiering, and so the HMI
-- attention-residue signal (#11) has data. Inert (no rows) until the nudge engine runs.
CREATE TABLE IF NOT EXISTS nudges (
    id             INTEGER  PRIMARY KEY AUTOINCREMENT,
    fired_at       DATETIME NOT NULL,
    type           TEXT     NOT NULL,        -- step_away | movement | hydration | breath | ...
    trigger_signal TEXT,                     -- what condition fired it (for analysis)
    outcome        TEXT,                     -- shown | snoozed | declined | completed | suppressed
    snooze_until   DATETIME,                 -- remembered snooze, honored by the engine
    session_id     TEXT     NOT NULL
);

-- Local webcam presence samples. Frames are never stored or transmitted — only the
-- derived boolean + counters land here. `present` is NULL when the sensor could not
-- read (no camera / extra not installed): unknown, not absent. `source` records how
-- presence was determined (e.g. "webcam_haar") for provenance.
CREATE TABLE IF NOT EXISTS presence (
    id              INTEGER  PRIMARY KEY AUTOINCREMENT,
    timestamp       DATETIME NOT NULL,
    date            DATE     NOT NULL,
    hour            INTEGER  NOT NULL,        -- 0..23
    session_id      TEXT     NOT NULL,
    monitor_index   INTEGER  DEFAULT 0,
    present         INTEGER,                  -- 1 present, 0 absent, NULL unknown
    faces           INTEGER  DEFAULT 0,
    sitting_seconds INTEGER  DEFAULT 0,       -- continuous-sitting bout length at this sample
    source          TEXT     NOT NULL
);

-- Per-day cache of the computed Human↔Machine Index and its sub-scores, recomputed
-- incrementally by the analytics layer. Additive: the live report still works without it.
CREATE TABLE IF NOT EXISTS daily_metrics (
    date        DATE PRIMARY KEY,
    hmi         REAL,                         -- signed −100..+100
    coverage    REAL,                         -- 0..1 fraction of weight budget present
    sub_scores  TEXT,                         -- JSON {rhythm, embodiment, attention, recovery, balance}
    state       TEXT,                         -- dominant 4-state classification for the day
    computed_at DATETIME NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_date         ON snapshots(date);
CREATE INDEX IF NOT EXISTS idx_timestamp    ON snapshots(timestamp);
CREATE INDEX IF NOT EXISTS idx_category     ON snapshots(category);
CREATE INDEX IF NOT EXISTS idx_session      ON snapshots(session_id);
CREATE INDEX IF NOT EXISTS idx_nudges_fired ON nudges(fired_at);
CREATE INDEX IF NOT EXISTS idx_presence_ts  ON presence(timestamp);
CREATE INDEX IF NOT EXISTS idx_presence_date ON presence(date);
