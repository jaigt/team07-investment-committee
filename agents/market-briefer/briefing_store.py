"""Saved portfolio briefings, so "what has changed since I last looked?" has something to compare to.

The briefings table (db/schema.sql) has portfolio, created_at and text. We keep the
portfolio_brief output as JSON in `text`: the snapshot is the source of truth, and any
sentence about it can be re-rendered from it. A row that is not valid JSON (an older plain-text
briefing) is skipped, never guessed at.
"""
from __future__ import annotations
import json
import sqlite3
from datetime import datetime, timezone


def save_briefing(db_path: str, portfolio: str, snapshot: dict) -> int:
    """Remember this briefing as the user's latest look at `portfolio`. Returns the row id."""
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with sqlite3.connect(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO briefings (portfolio, created_at, text) VALUES (?, ?, ?)",
            (portfolio, created, json.dumps(snapshot)))
        return cur.lastrowid


def history(db_path: str, portfolio: str, limit: int | None = None) -> list[dict]:
    """Saved briefings for `portfolio`, newest first: [{"id", "created_at", "snapshot"}]."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT id, created_at, text FROM briefings WHERE portfolio = ? ORDER BY id DESC", (portfolio,)).fetchall()
    out = []
    for row_id, created, text in rows:
        try:
            snap = json.loads(text)
        except ValueError:
            continue
        if isinstance(snap, dict) and "as_of" in snap and "positions" in snap:
            out.append({"id": row_id, "created_at": created, "snapshot": snap})
            if limit and len(out) >= limit:
                break
    return out


def last_briefing(db_path: str, portfolio: str) -> dict | None:
    """The most recent saved snapshot for `portfolio`, or None if there is none.
    Call this BEFORE saving the new briefing, or it will return the new one."""
    found = history(db_path, portfolio, limit=1)
    return found[0]["snapshot"] if found else None
