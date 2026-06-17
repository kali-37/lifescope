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
