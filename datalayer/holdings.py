"""Import a portfolio from CSV into the holdings table.
CSV columns: ticker, shares, optional cost_basis (per share)."""
from __future__ import annotations
import csv
import io
import json
import os
import re
import sqlite3

from common.sqlite_log import SqliteToolLog
from datalayer.cache import as_of

TICKER = re.compile(r"[A-Z0-9.=^-]{1,15}")
# Reading a portfolio looks up one price per position, so its size bounds the outbound requests of one call.
MAX_POSITIONS = 200
_ALIASES = {"symbol": "ticker", "quantity": "shares", "qty": "shares", "cost": "cost_basis", "price": "cost_basis"}


def _as_csv(text: str) -> str:
    """Holdings typed by hand into CSV: rows split on tabs, semicolons or spaces become comma rows, and a first
    row that is already a holding (its second cell is a number) gets the header it is missing."""
    lines = [ln.strip() for ln in text.lstrip("\ufeff").splitlines() if ln.strip()]
    lines = [ln if "," in ln else ",".join(re.split(r"[\t; ]+", ln)) for ln in lines]
    if lines:
        cells = lines[0].split(",")
        try:
            float(cells[1])
            lines.insert(0, "ticker,shares,cost_basis")
        except (IndexError, ValueError):
            if len(cells) == 1 and cells[0].lower() not in ("ticker", "symbol"):
                lines.insert(0, "ticker,shares,cost_basis")
    return "\n".join(lines) + "\n"


def import_holdings(csv_path: str, portfolio: str = "default",
                    log: SqliteToolLog | None = None) -> list[dict]:
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        return import_holdings_text(f.read(), portfolio, log, label=os.path.basename(csv_path))


def import_holdings_text(text: str, portfolio: str = "default", log: SqliteToolLog | None = None,
                         label: str = "upload", source: str = "user_csv") -> list[dict]:
    """The same import from CSV text (a pasted or uploaded file)."""
    log = log or SqliteToolLog()
    args = {"csv_file": label, "portfolio": portfolio}

    def reject(msg: str):
        log.record("import_holdings", args, None, source=source,
                   status="error", error=msg)
        raise ValueError(msg)

    positions: dict[str, tuple[float, float | None]] = {}
    problems: list[str] = []
    reader = csv.DictReader(io.StringIO(_as_csv(text)))
    cols = {_ALIASES.get(c.strip().lower(), c.strip().lower()): c for c in (reader.fieldnames or [])}
    if "ticker" not in cols or "shares" not in cols:
        reject("CSV needs columns: ticker, shares (optional: cost_basis)")
    for i, row in enumerate(reader, start=2):
        ticker = (row.get(cols["ticker"]) or "").strip().upper()
        if not ticker:
            problems.append(f"row {i}: missing ticker")
            continue
        if not TICKER.fullmatch(ticker):
            problems.append(f"row {i}: {ticker[:20]!r} does not look like a ticker")
            continue
        if len(positions) >= MAX_POSITIONS:
            reject(f"A portfolio can hold at most {MAX_POSITIONS} positions")
        if len(problems) >= 10:
            break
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
                cost = float(row[cols["cost_basis"]].strip().lstrip("$"))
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
    }, source=source, as_of_date=as_of().isoformat())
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

