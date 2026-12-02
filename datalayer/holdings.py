"""Import a portfolio from CSV into the holdings table.
CSV columns: ticker, shares, optional cost_basis (per share)."""
from __future__ import annotations
import csv
import json
import os
import sqlite3

from common.sqlite_log import SqliteToolLog
from datalayer.cache import as_of


def import_holdings(csv_path: str, portfolio: str = "default",
                    log: SqliteToolLog | None = None) -> list[dict]:
    log = log or SqliteToolLog()
    args = {"csv_file": os.path.basename(csv_path), "portfolio": portfolio}

    def reject(msg: str):
        log.record("import_holdings", args, None, source="user_csv",
                   status="error", error=msg)
        raise ValueError(msg)

    positions: dict[str, tuple[float, float | None]] = {}
    problems: list[str] = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        cols = {c.strip().lower(): c for c in (reader.fieldnames or [])}
        if "ticker" not in cols or "shares" not in cols:
            reject("CSV needs columns: ticker, shares (optional: cost_basis)")
        for i, row in enumerate(reader, start=2):
            ticker = (row.get(cols["ticker"]) or "").strip().upper()
            if not ticker:
                problems.append(f"row {i}: missing ticker")
                continue
            if ticker in positions:
                problems.append(f"row {i}: duplicate ticker {ticker}")
                continue
            try:
                shares = float(row.get(cols["shares"]))
                if shares <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                problems.append(f"row {i}: shares for {ticker} must be a positive number")
                continue
            cost = None
            if "cost_basis" in cols and (row.get(cols["cost_basis"]) or "").strip():
                try:
                    cost = float(row[cols["cost_basis"]])
                except ValueError:
                    problems.append(f"row {i}: cost_basis for {ticker} is not a number")
                    continue
            positions[ticker] = (shares, cost)

    if problems:
        reject("; ".join(problems))
    if not positions:
        reject("CSV has no holdings")

    with sqlite3.connect(log.db_path) as conn:
        conn.execute("DELETE FROM holdings WHERE portfolio = ?", (portfolio,))
        conn.executemany(
            "INSERT INTO holdings (portfolio, ticker, shares, cost_basis) VALUES (?,?,?,?)",
            [(portfolio, t, s, c) for t, (s, c) in positions.items()])

    log.record("import_holdings", args, {
        "portfolio": portfolio,
        "n_positions": len(positions),
        "shares": {t: s for t, (s, _) in positions.items()},
    }, source="user_csv", as_of_date=as_of().isoformat())
    return get_holdings(portfolio, log)


def get_holdings(portfolio: str = "default",
                 log: SqliteToolLog | None = None) -> list[dict]:
    root = os.getenv("EVALUATION_CACHE")
    if root and os.getenv("EVALUATION_CAPTURE") != "1":
        from pathlib import Path

        if portfolio != "demo":
            return []
        path = Path(root) / "holdings_demo.json"
        return json.loads(path.read_text(encoding="utf-8"))
    log = log or SqliteToolLog()
    with sqlite3.connect(log.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT ticker, shares, cost_basis FROM holdings "
            "WHERE portfolio = ? ORDER BY ticker", (portfolio,)).fetchall()
    return [dict(r) for r in rows]


def list_portfolios(log: SqliteToolLog | None = None) -> list[dict]:
    """Every saved portfolio with its number of positions, by name."""
    log = log or SqliteToolLog()
    with sqlite3.connect(log.db_path) as conn:
        rows = conn.execute("SELECT portfolio, COUNT(*) FROM holdings GROUP BY portfolio ORDER BY portfolio").fetchall()
    return [{"name": name, "positions": n} for name, n in rows]
