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
import pathlib
import re

import briefer
import briefing_store
from common.contract import Request   # the shared contract (Jai); re-exported here
from common.sqlite_log import SqliteToolLog

MOCK = pathlib.Path(__file__).parents[2] / "data" / "mock"

# "what has changed since I last looked?" (Q33): compare with the last saved portfolio briefing
SINCE_LAST = re.compile(r"since (i|we) (last|previously)|what (has|have) changed|what changed|changed since",
                        re.IGNORECASE)


def _changes_text(req, log, pf: dict, ids: list) -> str:
    """Compare today's portfolio briefing with the last one saved for this portfolio."""
    prev = briefing_store.last_briefing(log.db_path, req.portfolio)
    if prev is None:
        return ("I have no earlier briefing saved for this portfolio, so I cannot say what has changed. "
                "I have saved today's, so ask again after the next market data. " + briefer.render_portfolio(pf))
    if prev["as_of"] == pf["as_of"]:
        return (f"Your last briefing already used the data as of {pf['as_of']}, "
                "so there is nothing newer to compare it with.")
    return briefer.render_changes(briefer.changes_since(prev, pf, log, req.run_id, req.portfolio, ids))


def brief(req, log: SqliteToolLog | None = None, market: dict | None = None,
          holdings: dict | None = None) -> dict:
    log = log or SqliteToolLog()
    market = market or briefer.load_json(MOCK / "market.json")
    run_id, ids, tickers = req.run_id, [], list(getattr(req, "tickers", None) or [])
    portfolio = getattr(req, "portfolio", None)

    if portfolio:
        holdings = holdings or briefer.load_json(MOCK / "holdings.json")
        pf_only = bool(SINCE_LAST.search(getattr(req, "question", "") or ""))
        mkt = None if pf_only else briefer.market_brief(market, log, run_id, ids)
        pf = briefer.portfolio_brief(market, holdings, log, run_id, ids=ids)
        text = _changes_text(req, log, pf, ids) if pf_only else briefer.render_text(mkt, pf)
        briefing_store.save_briefing(log.db_path, portfolio, pf)   # this look is now "last time"
        return {"text": text, "row_ids": ids, "kind": "portfolio"}
    if tickers:
        parts = []
        for t in tickers:
            tb = briefer.ticker_brief(market, t, log, run_id, ids)
            parts.append(briefer.render_ticker(tb) if tb else
                         f"I could not find data for {t}, so I cannot brief on it.")
        return {"text": " ".join(parts), "row_ids": ids, "kind": "ticker"}
    mkt = briefer.market_brief(market, log, run_id, ids)
    return {"text": briefer.render_market(mkt), "row_ids": ids, "kind": "market"}
