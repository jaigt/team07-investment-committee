"""Import a portfolio from CSV into the holdings table.
CSV columns: ticker, shares, optional cost_basis (per share)."""
from __future__ import annotations
import csv
import io
import json
import math
import os
import re
import sqlite3
from datetime import datetime, timezone

from common.sqlite_log import SqliteToolLog
from datalayer.cache import as_of

TICKER = re.compile(r"[A-Z0-9.=^-]{1,15}")
# Reading a portfolio looks up one price per position, so its size bounds the outbound requests of one call.
MAX_POSITIONS = 200
# A question about the user's own holdings ("which of my stocks ...", "I own ..."). With no ticker named and a
# portfolio selected, the value and technical analysts read the saved holdings instead of asking for a ticker.
OWN_HOLDINGS = re.compile(r"\b(my|our)\s+(stocks?|holdings?|positions?|portfolio|shares|names|companies)\b"
                          r"|\bi (own|hold)\b", re.IGNORECASE)
MAX_SWEEP = 20     # most holdings one sweep reads, largest by shares first


def held(portfolio: str | None, tickers, log=None) -> list[str]:
    """The tickers among `tickers` that the saved portfolio holds, in the order given. [] without a portfolio."""
    if not portfolio or not tickers:
        return []
    owned = {h["ticker"] for h in get_holdings(portfolio, log)}
    return [t for t in dict.fromkeys(tickers) if t in owned]


# "Should I sell / trim / keep AMD?" about a stock the user holds: a question about their position, not a new purchase.
SELL_OR_HOLD = re.compile(r"\b(sell|selling|trim|trimming|hold|holding on|keep|exit|cash out|take profits?)\b", re.I)
BUY_MORE = re.compile(r"\b(buy|buying|add|adding|invest|get into|put (?:more|another))\b", re.I)


def about_own_holdings(question: str) -> bool:
    return bool(OWN_HOLDINGS.search(question or ""))


def sweep_tickers(portfolio: str, log=None) -> tuple[list[str], list[str]]:
    """(tickers to read, tickers left out): the saved holdings, largest by shares first, at most MAX_SWEEP."""
    rows = sorted(get_holdings(portfolio, log), key=lambda h: -float(h.get("shares") or 0))
    tickers = list(dict.fromkeys(h["ticker"] for h in rows))
    return tickers[:MAX_SWEEP], tickers[MAX_SWEEP:]
# Bounds on what one row may say. float() also accepts "inf" and "nan", which would break every weight and ratio.
MAX_SHARES = 1e9
MAX_PRICE = 1e7
KEEP_VERSIONS = 5       # previous versions of a portfolio kept for undo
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
            if not math.isfinite(shares) or not 0 < shares <= MAX_SHARES:
                raise ValueError
        except (TypeError, ValueError):
            problems.append(f"row {i}: shares for {ticker} must be a positive number up to {MAX_SHARES:,.0f}")
            continue
        cost = None
        if "cost_basis" in cols and (row.get(cols["cost_basis"]) or "").strip():
            try:
                cost = float(row[cols["cost_basis"]].strip().lstrip("$"))
                if not math.isfinite(cost) or not 0 < cost <= MAX_PRICE:
                    raise ValueError
            except ValueError:
                problems.append(f"row {i}: cost_basis for {ticker} must be a positive number")
                continue
        positions[ticker] = (shares, cost)

    if problems:
        reject("; ".join(problems))
    if not positions:
        reject("CSV has no holdings")

    with sqlite3.connect(log.db_path) as conn:
        _archive(conn, portfolio)           # a replace keeps the old version, so it can be undone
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


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _archive(conn: sqlite3.Connection, portfolio: str) -> bool:
    """Copy the current rows of a portfolio into holdings_archive as one dated version. Keeps the last KEEP_VERSIONS."""
    if not conn.execute("SELECT 1 FROM holdings WHERE portfolio = ? LIMIT 1", (portfolio,)).fetchone():
        return False
    conn.execute("INSERT INTO holdings_archive (portfolio, ticker, shares, cost_basis, replaced_at) "
                 "SELECT portfolio, ticker, shares, cost_basis, ? FROM holdings WHERE portfolio = ?", (_stamp(), portfolio))
    old = conn.execute("SELECT DISTINCT replaced_at FROM holdings_archive WHERE portfolio = ? "
                       "ORDER BY replaced_at DESC LIMIT -1 OFFSET ?", (portfolio, KEEP_VERSIONS)).fetchall()
    for (ts,) in old:
        conn.execute("DELETE FROM holdings_archive WHERE portfolio = ? AND replaced_at = ?", (portfolio, ts))
    return True


def restore_previous(portfolio: str, log: SqliteToolLog | None = None) -> list[dict]:
    """Undo the last replace: bring back the newest archived version. The version being replaced is archived in turn,
    so calling this twice swaps back. Raises ValueError when there is nothing to restore."""
    log = log or SqliteToolLog()
    with sqlite3.connect(log.db_path) as conn:
        row = conn.execute("SELECT MAX(replaced_at) FROM holdings_archive WHERE portfolio = ?", (portfolio,)).fetchone()
        if not row or not row[0]:
            raise ValueError("There is no earlier version of this portfolio to restore.")
        version = row[0]
        saved = conn.execute("SELECT ticker, shares, cost_basis FROM holdings_archive WHERE portfolio = ? AND replaced_at = ?",
                             (portfolio, version)).fetchall()
        conn.execute("DELETE FROM holdings_archive WHERE portfolio = ? AND replaced_at = ?", (portfolio, version))
        _archive(conn, portfolio)
        conn.execute("DELETE FROM holdings WHERE portfolio = ?", (portfolio,))
        conn.executemany("INSERT INTO holdings (portfolio, ticker, shares, cost_basis) VALUES (?,?,?,?)",
                         [(portfolio, *r) for r in saved])
    log.record("restore_holdings", {"portfolio": portfolio}, {"portfolio": portfolio, "n_positions": len(saved)},
               source="user_action", as_of_date=as_of().isoformat())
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

