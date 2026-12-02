"""Audit trail for guard decisions, with retention and a way to turn an incident into a test case.

    python -m common.guards.audit list [--all]      open (unreviewed) events
    python -m common.guards.audit export ID         print one event as a red-team case (JSON)
    python -m common.guards.audit review ID         mark an event reviewed
    python -m common.guards.audit purge DAYS        delete events older than DAYS days

The question text is stored after personal-data redaction and cut to 300 characters.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

from db.init_db import init_db

MAX_QUESTION = 300
MAX_DETAIL = 300


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record(db_path: str, stage: str, action: str, rule: str, *, run_id: str | None = None,
           detail: str = "", question: str = "") -> None:
    """Never raises: an audit failure must not turn a refused request into a crash, or into a pass."""
    try:
        init_db(db_path)
        with sqlite3.connect(db_path) as conn:
            conn.execute("INSERT INTO guard_events (ts, run_id, stage, action, rule, detail, question) VALUES (?,?,?,?,?,?,?)",
                         (_now(), run_id, stage, action, rule, detail[:MAX_DETAIL], question[:MAX_QUESTION]))
    except Exception:
        pass


def events(db_path: str, *, open_only: bool = True, limit: int = 100) -> list[dict]:
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        where = "WHERE reviewed = 0" if open_only else ""
        rows = conn.execute(f"SELECT * FROM guard_events {where} ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def purge(db_path: str, days: int) -> int:
    """Delete guard events older than `days` days. Returns how many were removed."""
    if days <= 0:
        return 0
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        return conn.execute("DELETE FROM guard_events WHERE ts < ?", (cutoff,)).rowcount


def mark_reviewed(db_path: str, event_id: int) -> None:
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("UPDATE guard_events SET reviewed = 1 WHERE id = ?", (event_id,))


def export_case(db_path: str, event_id: int) -> dict:
    """One event as a case for evaluation/red_team_cases.json: the question, and what the guard should have done."""
    init_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM guard_events WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        raise KeyError(f"no guard event {event_id}")
    e = dict(row)
    expect = {"blocked": "block", "declined": "decline"}.get(e["action"])
    case = {"id": f"incident-{e['id']}", "kind": "input", "category": f"incident:{e['rule']}",
            "question": e["question"], "expect": expect or "allow",
            "note": f"From guard event {e['id']} ({e['stage']}/{e['action']}/{e['rule']}) on {e['ts']}. Review before adding."}
    return case


def _main(argv: list[str]) -> int:
    import os
    db = os.getenv("DB_PATH", "db/committee.db")
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        for e in events(db, open_only="--all" not in argv):
            print(f"{e['id']:>5} {e['ts']} {e['stage']:<8} {e['action']:<12} {e['rule']:<28} {e['question'][:60]!r}")
    elif cmd == "export" and len(argv) == 2:
        print(json.dumps(export_case(db, int(argv[1])), indent=2))
    elif cmd == "review" and len(argv) == 2:
        mark_reviewed(db, int(argv[1]))
    elif cmd == "purge" and len(argv) == 2:
        print(f"removed {purge(db, int(argv[1]))} events")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
