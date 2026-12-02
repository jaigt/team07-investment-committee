"""Trading cost assumptions shared by the backtest and the what-if trade answers.

    one_way_bps(0.9)            -> 5.0     # a very liquid stock
    trade_cost(10_000, 0.1)     -> 40.0    # dollars to trade $10,000 of an illiquid one

One-way cost in basis points of the trade's value: half the bid-ask spread plus slippage. Commission is taken as
zero, as at US retail brokers. The figures are assumptions, not measured from fills; the backtest reports results
at several cost levels so the conclusion does not rest on them.

`liquidity_pct` is the stock's dollar-volume percentile within the universe (0 = least traded, 1 = most).
"""
from __future__ import annotations

COST_BPS = {"high": 5.0, "mid": 15.0, "low": 40.0}
DEFAULT_BPS = 10.0   # when the stock's liquidity is not known


def liquidity_tier(liquidity_pct: float | None) -> str | None:
    if liquidity_pct is None:
        return None
    return "high" if liquidity_pct >= 2 / 3 else "mid" if liquidity_pct >= 1 / 3 else "low"


def one_way_bps(liquidity_pct: float | None = None) -> float:
    tier = liquidity_tier(liquidity_pct)
    return DEFAULT_BPS if tier is None else COST_BPS[tier]


def trade_cost(trade_value: float, liquidity_pct: float | None = None) -> float:
    """Dollars lost to spread and slippage on one trade of `trade_value` dollars (buy or sell)."""
    return abs(trade_value) * one_way_bps(liquidity_pct) / 10_000
