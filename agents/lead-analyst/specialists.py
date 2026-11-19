"""Specialist registry for the lead analyst.

SPECIALISTS is what the graph runs: the real value and technical analysts, the
briefer through its brief() interface (still on mock market data), and a risk
stub until the risk manager lands. STUBS swaps in fixed mock numbers for every
agent so tests and `ask.py --mock` need no network.
"""
from __future__ import annotations

from common.contract import Finding, Request
from interface import brief
from technical import technical
from value_analyst import value_analyst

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
    res = brief(req, log)
    return Finding(agent="briefer", stance="neutral", confidence=1.0,
                   evidence=res["row_ids"], summary=res["text"])


STUBS = {"value": value_stub, "technical": technical_stub, "risk": risk_stub,
         "briefer": market_briefer}

SPECIALISTS = {
    "value": value_analyst,
    "technical": technical,
    "risk": risk_stub,          # no risk manager on main yet
    "briefer": market_briefer,
}
