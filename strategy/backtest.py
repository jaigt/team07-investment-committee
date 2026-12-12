"""Long-only cross-sectional backtest on the blended momentum and reversal score.

On each rebalance day (the last trading day of the week, month or quarter) the stocks that have a year of history
and a full liquidity window are ranked by w_mom * momentum + w_rev * reversal, computed from closes up to that day,
and the top third is held in equal weight. The trade happens at the next day's close, so a signal never earns the
return of the day it was computed on. Between rebalances the weights drift with prices.

Turnover on a trade day is the sum over stocks of |new weight - drifted weight|. Each unit of it costs the stock's
one-way cost from `common.costs` for its liquidity tier that day (5, 15 or 40 bps), times a cost multiplier, so
net return = gross return - turnover x cost.

    inp = prepare(panel, tickers)                      # signals, eligibility, liquidity and costs, all point-in-time
    res = simulate(inp, w_mom=1.0, w_rev=0.0, freq="monthly")
    res.net(1.0)                                       # daily net returns at the shared cost model
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from common import costs
from strategy import liquidity, signals
from strategy.data import Panel
from strategy.universe import CUTOFFS

REBALANCE = {"weekly": "W-FRI", "monthly": "M", "quarterly": "Q"}
TOP_FRACTION = 1 / 3
LAG = 1           # trading days between the signal's close and the trade's close


@dataclass
class Inputs:
    returns: pd.DataFrame     # daily simple returns, NaN where the stock did not trade
    momentum: pd.DataFrame
    reversal: pd.DataFrame
    eligible: pd.DataFrame    # bool: a year of closes and a full liquidity window that day
    liquidity_pct: pd.DataFrame
    cost_bps: pd.DataFrame    # one-way cost by liquidity tier that day


@dataclass
class Result:
    dates: pd.DatetimeIndex
    gross: np.ndarray         # daily gross returns from the first trade day on
    cost: np.ndarray          # daily cost at 1x the cost model, as a fraction of the portfolio
    traded: np.ndarray        # sum of |weight change| on each day (0 on days with no trade)
    holdings: int             # stocks held after the last trade
    weights: np.ndarray | None = None   # the book at the close of the last day, after any trade that day

    def net(self, mult: float = 1.0) -> np.ndarray:
        return self.gross - mult * self.cost

    @property
    def years(self) -> float:
        return len(self.gross) / 252

    def annual_turnover(self) -> float:
        """Share of the portfolio replaced per year (one-way: buys only, or sells only)."""
        return float(self.traded.sum() / 2 / self.years) if self.years else 0.0


def tier_bps(pct: pd.DataFrame) -> pd.DataFrame:
    """common.costs.one_way_bps applied element-wise; a stock with no liquidity reading gets the default."""
    return pct.apply(lambda col: col.map(lambda p: costs.one_way_bps(None if pd.isna(p) else float(p))))


def prepare(panel: Panel, tickers: list[str]) -> Inputs:
    """Everything the strategy needs, for the whole universe at once: the liquidity percentile, and so the cost tier,
    is a stock's rank within all of `tickers`, also when a run later uses only one segment."""
    close = panel.close[tickers]
    x = signals.panel_inputs(close)
    adv = liquidity.average_dollar_volume(panel.dollar_volume[tickers])
    pct = liquidity.percentile(adv)
    return Inputs(returns=close.pct_change(fill_method=None), momentum=signals.momentum_score(x),
                  reversal=signals.reversal_score(x), eligible=x["ret_12_1"].notna() & adv.notna() & close.notna(),
                  liquidity_pct=pct, cost_bps=tier_bps(pct))


def segment_mask(cap: pd.DataFrame, seg: str) -> pd.DataFrame:
    """Point-in-time membership from daily market caps (WRDS): the cap that day is inside the segment's band."""
    lo = CUTOFFS[seg]
    hi = {"large": np.inf, "mid": CUTOFFS["large"], "small": CUTOFFS["mid"]}[seg]
    return (cap >= lo) & (cap < hi)


LIQUIDITY_TIERS = ("high", "mid", "low")


def liquidity_mask(pct: pd.DataFrame, tier: str) -> pd.DataFrame:
    """Point-in-time membership by liquidity: the stock's dollar-volume percentile that day falls in `tier`, the same
    bands that set its trading cost (common.costs.liquidity_tier). False where the percentile is not known yet."""
    if tier not in LIQUIDITY_TIERS:
        raise ValueError(f"unknown liquidity tier {tier!r}")
    return pct.apply(lambda col: col.map(lambda p: not pd.isna(p) and costs.liquidity_tier(float(p)) == tier))


def rebalance_days(index: pd.DatetimeIndex, freq: str) -> np.ndarray:
    """Positions of the last trading day of each week, month or quarter."""
    pos = pd.Series(np.arange(len(index)), index=index)
    return pos.groupby(index.to_period(REBALANCE[freq])).max().to_numpy()


def target_weights(score: np.ndarray, eligible: np.ndarray, top_fraction: float = TOP_FRACTION,
                   equal_weight: bool = False) -> np.ndarray:
    ok = eligible & ~np.isnan(score)
    w = np.zeros(len(score))
    names = np.flatnonzero(ok)
    if len(names) == 0:
        return w
    if not equal_weight:
        k = max(1, int(round(top_fraction * len(names))))
        names = names[np.argsort(-score[names], kind="stable")[:k]]
    w[names] = 1.0 / len(names)
    return w


def first_signal_day(eligible: pd.DataFrame, min_names: int = 3, half: bool = True) -> int | None:
    """First day on which at least half the stocks (and at least `min_names`) can be ranked. With half=False only
    `min_names` are needed: a point-in-time segment holds a changing part of the columns, never half of them."""
    n = eligible.sum(axis=1).to_numpy()
    need = max(min_names, int(np.ceil(eligible.shape[1] / 2))) if half else min_names
    hits = np.flatnonzero(n >= need)
    return int(hits[0]) if len(hits) else None


def simulate(inp: Inputs, w_mom: float, w_rev: float, freq: str = "monthly", columns: list[str] | None = None,
             mask: pd.DataFrame | None = None, equal_weight: bool = False, top_fraction: float = TOP_FRACTION,
             lag: int = LAG, start: int | None = None, stop: int | None = None,
             w0: np.ndarray | None = None) -> Result:
    """Run the strategy on `columns` (default: all). `mask` narrows eligibility day by day (point-in-time segments).
    `start` fixes the first signal day so runs at different frequencies cover the same days. `stop` ends the run
    before that day's position, and `w0` is the book held going into the first trade day (default: all cash), so a
    walk-forward run can chain one window onto the next and pay the real turnover of switching."""
    cols = list(columns or inp.returns.columns)
    elig = inp.eligible[cols] if mask is None else inp.eligible[cols] & mask[cols].fillna(False).astype(bool)
    score = (w_mom * inp.momentum[cols] + w_rev * inp.reversal[cols]).to_numpy()
    R = inp.returns[cols].fillna(0.0).to_numpy()
    E = elig.to_numpy()
    B = np.nan_to_num(inp.cost_bps[cols].to_numpy(), nan=costs.DEFAULT_BPS)
    T = len(R) if stop is None else min(stop, len(R))
    first = first_signal_day(elig) if start is None else start
    if first is None or first + lag >= T:
        raise ValueError("too little history to start the backtest")
    signal_days = [first] + [p for p in rebalance_days(inp.returns.index, freq) if p > first]
    trade_at = {p + lag: p for p in signal_days if p + lag < T}
    begin = first + lag
    w = np.zeros(len(cols)) if w0 is None else np.asarray(w0, dtype=float).copy()
    gross, cost, traded = np.zeros(T), np.zeros(T), np.zeros(T)
    for d in range(begin, T):
        rp = float(w @ R[d])                      # from cash this is 0 on the buy day, as before
        gross[d] = rp
        if 1 + rp > 0:
            w = w * (1 + R[d]) / (1 + rp)
        if d in trade_at:
            s = trade_at[d]
            target = target_weights(score[s], E[s], top_fraction, equal_weight)
            dw = np.abs(target - w)
            traded[d] = dw.sum()
            cost[d] = float((dw * B[d]).sum()) / 10_000
            w = target
    return Result(dates=inp.returns.index[begin:T], gross=gross[begin:], cost=cost[begin:], traded=traded[begin:],
                  holdings=int((w > 0).sum()), weights=w)
