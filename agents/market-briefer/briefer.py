"""Market briefer tools: market_brief, portfolio_brief and ticker_brief.

Python computes every number and logs the result; an LLM (added later) only
explains. render_text() is a deterministic stand-in for that explanation step.
Data comes from a dict shaped like data/mock/market.json, so the real
data layer only has to return the same shape.
"""
from __future__ import annotations
import json
from datetime import date

from common.sqlite_log import SqliteToolLog


def load_json(path: str):
    with open(path) as f:
        return json.load(f)


def _ret(new: float, old: float) -> float:
    """Return as a fraction (0.0039 = 0.39%), per the tool_log units rule."""
    return round((new - old) / old, 6)


def _log(log: SqliteToolLog, ids: list | None, *args, **kwargs) -> dict:
    """Write a tool_log row and remember its id so the caller can report it."""
    entry = log.record(*args, **kwargs)
    if ids is not None:
        ids.append(entry["id"])
    return entry


def market_brief(market: dict, log: SqliteToolLog, run_id: str, ids: list | None = None) -> dict:
    idx = {t: {"close": p[-1], "day_return": _ret(p[-1], p[-2]), "week_return": _ret(p[-1], p[0])}
           for t, p in market["prices"].items() if t in ("SPY", "QQQ")}
    y = market["rates"]["DGS10"]
    out = {"as_of": market["as_of"], "indices": idx,
           "ten_year_yield": round(y[-1] / 100, 6), "ten_year_change_bp": round((y[-1] - y[-2]) * 100)}
    _log(log, ids, "market_brief", {"as_of": market["as_of"]}, out, run_id=run_id,
         source="mock", as_of_date=market["as_of"], derived=True)
    return out


def portfolio_brief(market: dict, holdings: dict, log: SqliteToolLog, run_id: str,
                    earnings_window_days: int = 14, ids: list | None = None) -> dict:
    as_of = date.fromisoformat(market["as_of"])
    rows, total = [], 0.0
    for h in holdings["holdings"]:
        p = market["prices"][h["ticker"]]
        value = round(h["shares"] * p[-1], 2)
        total += value
        rows.append({"ticker": h["ticker"], "close": p[-1], "day_return": _ret(p[-1], p[-2]),
                     "week_return": _ret(p[-1], p[0]), "value": value})
    for r in rows:
        r["weight"] = round(r["value"] / total, 6)
    held = {r["ticker"] for r in rows}
    upcoming = [{"ticker": t, "date": d, "days_away": (date.fromisoformat(d) - as_of).days}
                for t, d in market["earnings"].items()
                if t in held and 0 <= (date.fromisoformat(d) - as_of).days <= earnings_window_days]
    out = {"as_of": market["as_of"], "portfolio_value": round(total, 2), "positions": rows,
           "biggest_mover": max(rows, key=lambda r: abs(r["day_return"]))["ticker"],
           "upcoming_earnings": upcoming,
           "filings_8k": [f for f in market["filings_8k"] if f["ticker"] in held]}
    _log(log, ids, "portfolio_brief", {"portfolio": holdings["portfolio"], "as_of": market["as_of"]}, out,
         run_id=run_id, source="mock", as_of_date=market["as_of"], derived=True)
    return out


def ticker_brief(market: dict, ticker: str, log: SqliteToolLog, run_id: str,
                 ids: list | None = None) -> dict | None:
    """Price moves, next earnings date and recent 8-Ks for one ticker.
    Unknown ticker: logs an error row and returns None (nothing is invented)."""
    args = {"ticker": ticker, "as_of": market["as_of"]}
    p = market["prices"].get(ticker)
    if not p:
        _log(log, ids, "ticker_brief", args, None, run_id=run_id, source="mock",
             as_of_date=market["as_of"], status="error", error=f"No price data for ticker {ticker}")
        return None
    as_of = date.fromisoformat(market["as_of"])
    nxt = market["earnings"].get(ticker)
    out = {"ticker": ticker, "as_of": market["as_of"], "close": p[-1],
           "day_return": _ret(p[-1], p[-2]), "week_return": _ret(p[-1], p[0]),
           "next_earnings": nxt,
           "days_to_earnings": (date.fromisoformat(nxt) - as_of).days if nxt else None,
           "filings_8k": [f for f in market["filings_8k"] if f["ticker"] == ticker]}
    _log(log, ids, "ticker_brief", args, out, run_id=run_id, source="mock",
         as_of_date=market["as_of"], derived=True)
    return out


def render_market(mkt: dict) -> str:
    return " ".join([
        f"SPY closed at ${mkt['indices']['SPY']['close']} ({mkt['indices']['SPY']['day_return'] * 100:.2f}% on the day).",
        f"The 10-year yield is {mkt['ten_year_yield'] * 100:.2f}%, {mkt['ten_year_change_bp']} basis points higher than yesterday."])


def render_portfolio(pf: dict) -> str:
    s = [f"Your portfolio is worth ${pf['portfolio_value']:,.2f}."]
    for r in pf["positions"]:
        s.append(f"{r['ticker']} moved {r['day_return'] * 100:.2f}% today and is {r['weight'] * 100:.2f}% of the portfolio.")
    for e in pf["upcoming_earnings"]:
        s.append(f"{e['ticker']} reports earnings on {e['date']}.")
    for f in pf["filings_8k"]:
        s.append(f"{f['ticker']} filed an 8-K on {f['date']}: {f['headline']}.")
    return " ".join(s)


def render_ticker(tb: dict) -> str:
    t = tb["ticker"]
    s = [f"{t} closed at ${tb['close']} and moved {tb['day_return'] * 100:.2f}% today and "
         f"{tb['week_return'] * 100:.2f}% over the week."]
    s.append(f"{t} is expected to report earnings on {tb['next_earnings']}." if tb["next_earnings"]
             else f"No earnings date for {t} was found in the data.")
    for f in tb["filings_8k"]:
        s.append(f"{t} filed an 8-K on {f['date']}: {f['headline']}.")
    if not tb["filings_8k"]:
        s.append(f"No recent 8-K filings for {t} were found in the data.")
    return " ".join(s)


def render_text(mkt: dict, pf: dict) -> str:
    return render_market(mkt) + " " + render_portfolio(pf)
