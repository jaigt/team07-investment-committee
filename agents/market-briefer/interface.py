"""One-call interface for the lead analyst.

    from interface import Request, brief
    result = brief(Request(question=..., run_id=..., tickers=["AAPL"]))
    result["text"]     draft answer (every number was computed in Python and logged)
    result["row_ids"]  ids of the tool_log rows this call wrote
    result["kind"]     "market" | "portfolio" | "ticker"

The lead decides WHICH agents run. Inside brief() the choice of briefing comes only
from the request: portfolio set -> portfolio briefing; else tickers -> one per ticker;
else market-wide. Request is common.contract.Request.
"""
from __future__ import annotations
import os
import pathlib
import re

import briefer
import briefing_store
from common.contract import Request   # the shared contract (Jai); re-exported here
from common.sqlite_log import SqliteToolLog, use_run

MOCK = pathlib.Path(__file__).parents[2] / "data" / "mock"

# "what has changed since I last looked?" (Q33): compare with the last saved portfolio briefing
SINCE_LAST = re.compile(r"since (i|we) (last|previously)|what (has|have) changed|what changed|changed since",
                        re.IGNORECASE)


def _changes_text(req, log, pf: dict, ids: list, source: str = "mock") -> str:
    """Compare today's portfolio briefing with the last one saved for this portfolio."""
    prev = briefing_store.last_briefing(log.db_path, req.portfolio)
    if prev is None:
        return ("I have no earlier briefing saved for this portfolio, so I cannot say what has changed. "
                "I have saved today's, so ask again after the next market data. " + briefer.render_portfolio(pf))
    if prev["as_of"] == pf["as_of"]:
        return (f"Your last briefing already used the data as of {pf['as_of']}, "
                "so there is nothing newer to compare it with.")
    return briefer.render_changes(briefer.changes_since(prev, pf, log, req.run_id, req.portfolio, ids, source))


def _live_market(req, log, holdings, tickers, ids):
    """Fetch market data and holdings from the data layer. Returns (market, holdings, text); `text`
    is a ready answer when we cannot go on, otherwise None."""
    import live_market
    from datalayer.prices import DataUnavailable
    use_run(req.run_id)                         # the data layer logs under this run
    if req.portfolio:
        holdings = holdings or live_market.holdings_from_db(req.portfolio, log)
        if holdings is None:
            return None, None, f"I have no holdings saved for portfolio {req.portfolio}, so I cannot brief on it."
        tickers = [h["ticker"] for h in holdings["holdings"]]
    before = {r["id"] for r in log.for_run(req.run_id)}
    try:
        question = req.question or ""
        extended_filings = re.search(r"\b(?:filings?|filed|8-Ks?)\b", question, re.IGNORECASE)
        window = 30 if extended_filings and re.search(r"\b(?:30 days|last month)\b", question, re.IGNORECASE) else 14
        market = live_market.build_market(tickers, log, filings_window_days=window)
    except DataUnavailable:
        return None, None, "I could not get market data right now, so I cannot brief you."
    ids.extend(r["id"] for r in log.for_run(req.run_id) if r["id"] not in before and r["status"] == "ok")
    return market, holdings, None


def brief(req, log: SqliteToolLog | None = None, market: dict | None = None,
          holdings: dict | None = None) -> dict:
    """Data comes from data/mock unless BRIEFER_DATA=live (or a market dict is passed in)."""
    log = log or SqliteToolLog()
    run_id, ids, tickers = req.run_id, [], list(getattr(req, "tickers", None) or [])
    portfolio = getattr(req, "portfolio", None)
    kind = "portfolio" if portfolio else "ticker" if tickers else "market"

    if market is None and os.getenv("BRIEFER_DATA", "mock").lower() == "live":
        market, holdings, text = _live_market(req, log, holdings, tickers, ids)
        if text:
            return {"text": text, "row_ids": ids, "kind": kind}
    market = market or briefer.load_json(MOCK / "market.json")

    if portfolio:
        holdings = holdings or briefer.load_json(MOCK / "holdings.json")
        left_out = [h["ticker"] for h in holdings["holdings"] if h["ticker"] in market.get("missing", [])]
        holdings = {**holdings, "holdings": [h for h in holdings["holdings"] if h["ticker"] not in left_out]}
        if not holdings["holdings"]:
            return {"text": "I could not get prices for any of your holdings, so I cannot brief you.",
                    "row_ids": ids, "kind": kind}
        pf_only = bool(SINCE_LAST.search(getattr(req, "question", "") or ""))
        mkt = None if pf_only else briefer.market_brief(market, log, run_id, ids)
        pf = briefer.portfolio_brief(market, holdings, log, run_id, ids=ids)
        text = _changes_text(req, log, pf, ids, market.get("source", "mock")) if pf_only else briefer.render_text(mkt, pf)
        if left_out:
            text += f" I could not get prices for {', '.join(left_out)}, so they are left out."
        briefing_store.save_briefing(log.db_path, portfolio, pf)   # this look is now "last time"
        return {"text": text, "row_ids": ids, "kind": kind}
    if tickers:
        parts = []
        for t in tickers:
            tb = briefer.ticker_brief(market, t, log, run_id, ids)
            parts.append(briefer.render_ticker(tb) if tb else
                         f"I could not find data for {t}, so I cannot brief on it.")
        return {"text": " ".join(parts), "row_ids": ids, "kind": kind}
    mkt = briefer.market_brief(market, log, run_id, ids)
    return {"text": briefer.render_market(mkt), "row_ids": ids, "kind": kind}
