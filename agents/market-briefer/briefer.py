"""Market briefer tools: market_brief and portfolio_brief.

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


def market_brief(market: dict, log: SqliteToolLog, run_id: str) -> dict:
    idx = {t: {"close": p[-1], "day_return": _ret(p[-1], p[-2]), "week_return": _ret(p[-1], p[0])}
           for t, p in market["prices"].items() if t in ("SPY", "QQQ")}
    y = market["rates"]["DGS10"]
    out = {"as_of": market["as_of"], "indices": idx,
           "ten_year_yield": round(y[-1] / 100, 6), "ten_year_change_bp": round((y[-1] - y[-2]) * 100)}
    log.record("market_brief", {"as_of": market["as_of"]}, out, run_id=run_id,
               source="mock", as_of_date=market["as_of"], derived=True)
    return out


def portfolio_brief(market: dict, holdings: dict, log: SqliteToolLog, run_id: str,
                    earnings_window_days: int = 14) -> dict:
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
    log.record("portfolio_brief", {"portfolio": holdings["portfolio"], "as_of": market["as_of"]}, out,
               run_id=run_id, source="mock", as_of_date=market["as_of"], derived=True)
    return out


def render_text(mkt: dict, pf: dict) -> str:
    s = [f"SPY closed at ${mkt['indices']['SPY']['close']} ({mkt['indices']['SPY']['day_return'] * 100:.2f}% on the day).",
         f"The 10-year yield is {mkt['ten_year_yield'] * 100:.2f}%, {mkt['ten_year_change_bp']} basis points higher than yesterday."]
    s.append(f"Your portfolio is worth ${pf['portfolio_value']:,.2f}.")
    for r in pf["positions"]:
        s.append(f"{r['ticker']} moved {r['day_return'] * 100:.2f}% today and is {r['weight'] * 100:.2f}% of the portfolio.")
    for e in pf["upcoming_earnings"]:
        s.append(f"{e['ticker']} reports earnings on {e['date']}.")
    for f in pf["filings_8k"]:
        s.append(f"{f['ticker']} filed an 8-K on {f['date']}: {f['headline']}.")
    return " ".join(s)
