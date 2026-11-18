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

import briefer
from common.contract import Request   # the shared contract (Jai); re-exported here
from common.sqlite_log import SqliteToolLog

MOCK = pathlib.Path(__file__).parents[2] / "data" / "mock"


def brief(req, log: SqliteToolLog | None = None, market: dict | None = None,
          holdings: dict | None = None) -> dict:
    log = log or SqliteToolLog()
    market = market or briefer.load_json(MOCK / "market.json")
    run_id, ids, tickers = req.run_id, [], list(getattr(req, "tickers", None) or [])
    portfolio = getattr(req, "portfolio", None)

    if portfolio:
        holdings = holdings or briefer.load_json(MOCK / "holdings.json")
        mkt = briefer.market_brief(market, log, run_id, ids)
        pf = briefer.portfolio_brief(market, holdings, log, run_id, ids=ids)
        return {"text": briefer.render_text(mkt, pf), "row_ids": ids, "kind": "portfolio"}
    if tickers:
        parts = []
        for t in tickers:
            tb = briefer.ticker_brief(market, t, log, run_id, ids)
            parts.append(briefer.render_ticker(tb) if tb else
                         f"I could not find data for {t}, so I cannot brief on it.")
        return {"text": " ".join(parts), "row_ids": ids, "kind": "ticker"}
    mkt = briefer.market_brief(market, log, run_id, ids)
    return {"text": briefer.render_market(mkt), "row_ids": ids, "kind": "market"}
