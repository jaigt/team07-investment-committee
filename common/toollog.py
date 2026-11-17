"""Tool-call log, backed by a SQLite table `tool_log` (same schema the data layer uses).

Columns: id, run_id, tool, args (JSON), output (JSON), ts, source,
as_of_date, status ('ok'|'error'), error (text), derived (0|1).

Rules: numbers in `output` are raw floats in real units (0.0312, not "3.1%";
3450000000000, not "3.45T"); dates are ISO strings.
"""
from __future__ import annotations
import json
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS tool_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      TEXT NOT NULL,
    tool        TEXT NOT NULL,
    args        TEXT NOT NULL,
    output      TEXT,
    ts   TEXT NOT NULL,
    source      TEXT,
    as_of_date  TEXT,
    status      TEXT NOT NULL DEFAULT 'ok',
    error       TEXT,
    derived     INTEGER NOT NULL DEFAULT 0
)"""


class ToolLog:
    def __init__(self, db_path: str = ":memory:"):
        self.db = sqlite3.connect(db_path)
        self.db.execute(SCHEMA)

    def record(self, tool: str, args: dict, output: dict | None, *, run_id: str,
               source: str = "", as_of_date: str = "", status: str = "ok",
               error: str | None = None, derived: bool = False) -> int:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        cur = self.db.execute(
            "INSERT INTO tool_log (run_id, tool, args, output, ts, source, as_of_date, status, error, derived)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (run_id, tool, json.dumps(args), json.dumps(output), ts, source, as_of_date, status, error, int(derived)))
        self.db.commit()
        return cur.lastrowid

    def rows(self, run_id: str | None = None) -> list[dict]:
        q, p = "SELECT * FROM tool_log", ()
        if run_id is not None:
            q, p = q + " WHERE run_id = ?", (run_id,)
        cur = self.db.execute(q + " ORDER BY id", p)
        cols = [c[0] for c in cur.description]
        out = []
        for r in cur.fetchall():
            d = dict(zip(cols, r))
            d["args"], d["output"], d["derived"] = json.loads(d["args"]), json.loads(d["output"]), bool(d["derived"])
            out.append(d)
        return out

    @property
    def entries(self) -> list[dict]:
        return self.rows()

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.entries, f, indent=2)
