CREATE TABLE IF NOT EXISTS tool_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT NOT NULL,
    tool        TEXT NOT NULL,
    args        TEXT NOT NULL,
    output      TEXT,
    ts          TEXT NOT NULL,
    source      TEXT,
    as_of_date  TEXT,
    derived     INTEGER NOT NULL DEFAULT 0 CHECK (derived IN (0, 1)),
    status      TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'error')),
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_tool_log_run ON tool_log(run_id);

CREATE TABLE IF NOT EXISTS holdings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio  TEXT NOT NULL,
    ticker     TEXT NOT NULL,
    shares     REAL NOT NULL,
    cost_basis REAL,
    UNIQUE (portfolio, ticker)
);

CREATE TABLE IF NOT EXISTS briefings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio  TEXT NOT NULL,
    created_at TEXT NOT NULL,
    text       TEXT NOT NULL
);