"""Specialist registry for the lead analyst.

value, technical and risk are stubs that log fixed mock numbers; each owner
replaces theirs with a real `(Request, log) -> Finding`. The briefer is real
(on mock market data).
"""
from __future__ import annotations

import pathlib

import briefer
from common.contract import Finding, Request

_MOCK = pathlib.Path(__file__).parents[2] / "data/mock"


class _RunBound:
    """The briefer on main calls log.record() without a run_id. Remove once
    it takes run_id itself (shubhankar/briefer-fact-checker)."""
    def __init__(self, log, run_id: str):
        self.log, self.run_id, self.ids = log, run_id, []

    def record(self, tool, args, output):
        e = self.log.record(tool, args, output, run_id=self.run_id, source="mock", derived=True)
        self.ids.append(e["id"])
        return e


def value_stub(req: Request, log) -> Finding:
    t = req.tickers[0] if req.tickers else "AAPL"
    out = {"ticker": t, "pe_ratio": 31.2, "peer_median_pe": 27.8, "revenue_growth": 0.062}
    e = log.record("value_snapshot", {"ticker": t}, out, run_id=req.run_id, source="mock", derived=True)
    return Finding(
        agent="value", stance="bearish", confidence=0.6, evidence=[e["id"]],
        summary=f"{t} trades at {out['pe_ratio']}x earnings against a peer median of {out['peer_median_pe']}x.",
        would_change="A P/E at or below the peer median.")


def technical_stub(req: Request, log) -> Finding:
    t = req.tickers[0] if req.tickers else "AAPL"
    out = {"ticker": t, "sma_50": 221.9, "sma_200": 209.4, "rsi_14": 58.3, "trend": "up"}
    e = log.record("technical_snapshot", {"ticker": t}, out, run_id=req.run_id, source="mock", derived=True)
    return Finding(
        agent="technical", stance="bullish", confidence=0.7, evidence=[e["id"]],
        summary=(f"{t} is in an uptrend: the 50-day average of ${out['sma_50']} is above "
                 f"the 200-day average of ${out['sma_200']}, and RSI is {out['rsi_14']}."),
        would_change="The 50-day average crossing below the 200-day average.")


def risk_stub(req: Request, log) -> Finding:
    name = req.portfolio or "demo"
    out = {"volatility": 0.184, "beta": 1.12, "max_weight": 0.47, "weight_limit": 0.10}
    e = log.record("portfolio_report", {"portfolio": name}, out, run_id=req.run_id, source="mock", derived=True)
    breach = out["max_weight"] > out["weight_limit"]
    return Finding(
        agent="risk", stance="bearish" if breach else "neutral", confidence=0.9,
        evidence=[e["id"]], risk_flags=["single_stock_limit"] if breach else [],
        summary=(f"Portfolio volatility is 18.4% with a beta of {out['beta']}. "
                 f"The largest position is 47% of the portfolio, over the 10% limit."),
        would_change="Trimming the largest position below the limit.")


def market_briefer(req: Request, log) -> Finding:
    market = briefer.load_json(_MOCK / "market.json")
    holdings = briefer.load_json(_MOCK / "holdings.json")
    bound = _RunBound(log, req.run_id)
    mkt = briefer.market_brief(market, bound)
    pf = briefer.portfolio_brief(market, holdings, bound)
    return Finding(agent="briefer", stance="neutral", confidence=1.0,
                   evidence=bound.ids, summary=briefer.render_text(mkt, pf))


SPECIALISTS = {
    "value": value_stub,
    "technical": technical_stub,
    "risk": risk_stub,
    "briefer": market_briefer,
}
