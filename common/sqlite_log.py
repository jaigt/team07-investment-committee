"""SQLite-backed tool log. Entry shape: id, run_id, tool, args, output, ts,
source, as_of_date, derived, status, error."""
from __future__ import annotations
import json, os, sqlite3, uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from common.guards.limits import ToolBudgetExceeded, env_int
from db.init_db import init_db

DB_PATH = os.getenv("DB_PATH", "db/committee.db")
# A run is a handful of tool calls per ticker. A cap well above any real run stops a loop or an oversized portfolio
# from making thousands of outbound requests for one question. Specialists run in parallel threads, so the count can
# overshoot by a few calls; it is a runaway stop, not an exact meter.
MAX_TOOL_CALLS_PER_RUN = env_int("MAX_TOOL_CALLS_PER_RUN", 400)
_run_id: ContextVar[str] = ContextVar("run_id", default="no-run")


def new_run() -> str:
    """Call once at the start of each user query."""
    rid = uuid.uuid4().hex[:12]
    _run_id.set(rid)
    return rid


def use_run(run_id: str) -> None:
    """Make run_id current in this thread, for data-layer calls that log without an explicit run_id."""
    _run_id.set(run_id)


class SqliteToolLog:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        init_db(db_path)

    def record(self, tool: str, args: dict, output: dict | None, *,
               source: str | None = None, as_of_date: str | None = None,
               derived: bool = False, status: str = "ok",
               error: str | None = None, run_id: str | None = None) -> dict:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rid = run_id or _run_id.get()
        with sqlite3.connect(self.db_path) as conn:
            if rid != "no-run" and MAX_TOOL_CALLS_PER_RUN > 0:
                used = conn.execute("SELECT COUNT(*) FROM tool_log WHERE run_id = ?", (rid,)).fetchone()[0]
                if used >= MAX_TOOL_CALLS_PER_RUN:
                    raise ToolBudgetExceeded(f"more than {MAX_TOOL_CALLS_PER_RUN} tool calls in one run")
            cur = conn.execute(
                "INSERT INTO tool_log (run_id, tool, args, output, ts, source,"
                " as_of_date, derived, status, error) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (rid, tool, json.dumps(args), json.dumps(output), ts, source,
                 as_of_date, int(derived), status, error))
            entry_id = cur.lastrowid
        return {"id": entry_id, "run_id": rid, "tool": tool, "args": args,
                "output": output, "ts": ts, "source": source,
                "as_of_date": as_of_date, "derived": derived,
                "status": status, "error": error}

    def for_run(self, run_id: str) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM tool_log WHERE run_id = ? ORDER BY id",
                (run_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["args"] = json.loads(d["args"])
            d["output"] = json.loads(d["output"]) if d["output"] else None
            d["derived"] = bool(d["derived"])
            out.append(d)
        return out
