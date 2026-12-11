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

-- Every guard decision (blocked question, dropped sentence, held answer, rate limit). Each row can be turned into a
-- red-team case with `python -m common.guards.audit export ID`. The question is stored after redaction, shortened.
CREATE TABLE IF NOT EXISTS guard_events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    run_id    TEXT,
    stage     TEXT NOT NULL,          -- input | output | limit | wrds
    action    TEXT NOT NULL,          -- blocked | declined | redacted | dropped | held | flagged | rate_limited | escalated | login_failed
    rule      TEXT NOT NULL,
    detail    TEXT,
    question  TEXT,
    reviewed  INTEGER NOT NULL DEFAULT 0 CHECK (reviewed IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_guard_events_ts ON guard_events(ts);

-- The previous version of a portfolio, kept when an upload replaces it, so a replace can be undone.
CREATE TABLE IF NOT EXISTS holdings_archive (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio   TEXT NOT NULL,
    ticker      TEXT NOT NULL,
    shares      REAL NOT NULL,
    cost_basis  REAL,
    replaced_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_holdings_archive ON holdings_archive(portfolio, replaced_at);
