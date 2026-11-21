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


def _week_return(market: dict, ticker: str, prices: list) -> float | None:
    if "weekly_returns" in market:
        return market["weekly_returns"].get(ticker)
    return _ret(prices[-1], prices[0])


def _log(log: SqliteToolLog, ids: list | None, *args, **kwargs) -> dict:
    """Write a tool_log row and remember its id so the caller can report it."""
    entry = log.record(*args, **kwargs)
    if ids is not None:
        ids.append(entry["id"])
    return entry


def market_brief(market: dict, log: SqliteToolLog, run_id: str, ids: list | None = None) -> dict:
    idx = {t: {"close": p[-1], "day_return": _ret(p[-1], p[-2]),
               "week_return": _week_return(market, t, p)}
           for t, p in market["prices"].items() if t in ("SPY", "QQQ")}
    y = (market.get("rates") or {}).get("DGS10")
    out = {"as_of": market["as_of"], "indices": idx, "intraday": bool(market.get("intraday"))}
    if y and len(y) >= 2:
        out["ten_year_yield"] = round(y[-1] / 100, 6)
        out["ten_year_change_bp"] = round((y[-1] - y[-2]) * 100)
    if y and len(y) >= 6:
        out["dgs10_change_5_observations"] = round((y[-1] - y[-6]) / 100, 6)
        out["ten_year_change_5_observations_bp"] = round((y[-1] - y[-6]) * 100)
    _log(log, ids, "market_brief", {"as_of": market["as_of"]}, out, run_id=run_id,
         source=market.get("source", "mock"), as_of_date=market["as_of"], derived=True)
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
                     "week_return": _week_return(market, h["ticker"], p), "value": value})
        if h["ticker"] in market.get("price_dates", {}):
            rows[-1]["price_date"] = market["price_dates"][h["ticker"]]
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
         run_id=run_id, source=market.get("source", "mock"), as_of_date=market["as_of"], derived=True)
    return out


def ticker_brief(market: dict, ticker: str, log: SqliteToolLog, run_id: str,
                 ids: list | None = None) -> dict | None:
    """Price moves, next earnings date and recent 8-Ks for one ticker.
    Unknown ticker: logs an error row and returns None (nothing is invented)."""
    args = {"ticker": ticker, "as_of": market["as_of"]}
    p = market["prices"].get(ticker)
    if not p:
        _log(log, ids, "ticker_brief", args, None, run_id=run_id, source=market.get("source", "mock"),
             as_of_date=market["as_of"], status="error", error=f"No price data for ticker {ticker}")
        return None
    as_of = date.fromisoformat(market["as_of"])
    nxt = market["earnings"].get(ticker)
    out = {"ticker": ticker, "as_of": market["as_of"], "close": p[-1], "intraday": bool(market.get("intraday")),
           "day_return": _ret(p[-1], p[-2]), "week_return": _week_return(market, ticker, p),
           "next_earnings": nxt,
           "days_to_earnings": (date.fromisoformat(nxt) - as_of).days if nxt else None,
           "filings_window_days": market.get("filings_window_days"),
           "filings_8k": [f for f in market["filings_8k"] if f["ticker"] == ticker]}
    _log(log, ids, "ticker_brief", args, out, run_id=run_id, source=market.get("source", "mock"),
         as_of_date=market["as_of"], derived=True)
    return out


def render_market(mkt: dict) -> str:
    s = []
    spy = mkt["indices"].get("SPY")
    if spy:
        s.append(f"SPY {'is at' if mkt.get('intraday') else 'closed at'} ${spy['close']} ({spy['day_return'] * 100:.2f}% on the day).")
        if spy["week_return"] is not None:
            s.append(f"SPY moved {spy['week_return'] * 100:.2f}% over the week.")
    if "ten_year_yield" in mkt:
        bp = mkt.get("ten_year_change_5_observations_bp", mkt["ten_year_change_bp"])
        comparison = ("five observations ago" if "ten_year_change_5_observations_bp" in mkt
                      else "the previous observation")
        move = ("unchanged" if bp == 0 else
                f"{abs(bp)} basis points {'higher' if bp > 0 else 'lower'}")
        move += f" compared with {comparison}"
        s.append(f"The 10-year yield is {mkt['ten_year_yield'] * 100:.2f}%, {move}.")
    return " ".join(s) or "I have no market data to report."


def _headline(f: dict) -> str:
    """EDGAR gives the form and date but no headline, so the headline is optional."""
    return f": {f['headline']}" if f.get("headline") else ""


def render_portfolio(pf: dict) -> str:
    s = [f"Your portfolio is worth ${pf['portfolio_value']:,.2f}."]
    for r in pf["positions"]:
        timing = f"in its latest price data ({r['price_date']})" if "price_date" in r else "today"
        s.append(f"{r['ticker']} moved {r['day_return'] * 100:.2f}% {timing} and is {r['weight'] * 100:.2f}% of the portfolio.")
        if r["week_return"] is not None:
            s.append(f"{r['ticker']} moved {r['week_return'] * 100:.2f}% over the week ending at its latest close.")
    for e in pf["upcoming_earnings"]:
        s.append(f"{e['ticker']} reports earnings on {e['date']}.")
    for f in pf["filings_8k"]:
        s.append(f"{f['ticker']} filed an 8-K on {f['date']}{_headline(f)}.")
    return " ".join(s)


def render_ticker(tb: dict) -> str:
    t = tb["ticker"]
    s = [f"{t} {'is at' if tb.get('intraday') else 'closed at'} ${tb['close']} and moved {tb['day_return'] * 100:.2f}% today."]
    if tb["week_return"] is not None:
        s.append(f"{t} moved {tb['week_return'] * 100:.2f}% over the week.")
    s.append(f"{t} is expected to report earnings on {tb['next_earnings']}." if tb["next_earnings"]
             else f"No earnings date for {t} was found in the data.")
    for f in tb["filings_8k"]:
        form = f"[8-K]({f['url']})" if f.get("url") else "8-K"
        s.append(f"{t} filed an {form} on {f['date']}{_headline(f)}.")
    if not tb["filings_8k"]:
        window = tb.get("filings_window_days")
        period = f" in the last {window} days" if window is not None else ""
        s.append(f"No 8-K filings for {t} were found{period}.")
    return " ".join(s)


def render_text(mkt: dict, pf: dict) -> str:
    return render_market(mkt) + " " + render_portfolio(pf)


def changes_since(prev: dict, now: dict, log: SqliteToolLog, run_id: str, portfolio: str,
                  ids: list | None = None, source: str = "mock") -> dict:
    """What changed between two portfolio_brief outputs (the earlier one and the current one).
    Returns and weight changes are fractions; every number here is computed in Python and logged."""
    days = (date.fromisoformat(now["as_of"]) - date.fromisoformat(prev["as_of"])).days
    before = {p["ticker"]: p for p in prev["positions"]}
    moves = [{"ticker": p["ticker"],
              "price_change": _ret(p["close"], before[p["ticker"]]["close"]),
              "weight_change": round(p["weight"] - before[p["ticker"]]["weight"], 6)}
             for p in now["positions"] if p["ticker"] in before]
    now_tickers = {p["ticker"] for p in now["positions"]}
    seen = {(f["ticker"], f["date"], f.get("headline")) for f in prev["filings_8k"]}
    old_earn = {e["ticker"] for e in prev["upcoming_earnings"]}
    out = {"since": prev["as_of"], "as_of": now["as_of"], "days": days,
           "value_before": prev["portfolio_value"], "value_now": now["portfolio_value"],
           "value_change": round(now["portfolio_value"] - prev["portfolio_value"], 2),
           "value_change_pct": _ret(now["portfolio_value"], prev["portfolio_value"]),
           "moves": sorted(moves, key=lambda m: abs(m["price_change"]), reverse=True),
           "added": sorted(now_tickers - set(before)),
           "removed": sorted(set(before) - now_tickers),
           "new_8k": [f for f in now["filings_8k"] if (f["ticker"], f["date"], f.get("headline")) not in seen],
           "new_earnings": [e for e in now["upcoming_earnings"] if e["ticker"] not in old_earn]}
    _log(log, ids, "changes_since", {"portfolio": portfolio, "since": prev["as_of"], "as_of": now["as_of"]},
         out, run_id=run_id, source=source, as_of_date=now["as_of"], derived=True)
    return out


def _word(x: float) -> str:
    return "up" if x > 0 else "down"


def render_changes(ch: dict) -> str:
    s = [f"Since your last briefing on {ch['since']} ({ch['days']} day{'' if ch['days'] == 1 else 's'} ago), "
         f"your portfolio is worth ${ch['value_now']:,.2f}."]
    if ch["value_change"]:
        s.append(f"That is {_word(ch['value_change'])} ${abs(ch['value_change']):,.2f} "
                 f"({abs(ch['value_change_pct']) * 100:.2f}%).")
    else:
        s.append("That is unchanged.")
    for m in ch["moves"]:
        if m["price_change"]:
            s.append(f"{m['ticker']} is {_word(m['price_change'])} {abs(m['price_change']) * 100:.2f}% since then.")
        else:
            s.append(f"{m['ticker']} is unchanged since then.")
    for t in ch["added"]:
        s.append(f"{t} is new in your portfolio since then.")
    for t in ch["removed"]:
        s.append(f"{t} is no longer in your portfolio.")
    for f in ch["new_8k"]:
        s.append(f"New 8-K for {f['ticker']} on {f['date']}{_headline(f)}.")
    if not ch["new_8k"]:
        s.append("No new 8-K filings for your holdings since then.")
    for e in ch["new_earnings"]:
        s.append(f"{e['ticker']} now reports earnings on {e['date']}.")
    return " ".join(s)
