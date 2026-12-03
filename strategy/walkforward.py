"""Walk-forward test of the strategy choice: pick on the past, leave a buffer, trade the pick forward.

The full-period backtest compares every score and rebalance frequency over the same years it reports on, so its best
row is chosen with hindsight. Here the choice is made the way it would have to be made live:

    for each test window of `test_len` trading days (a quarter), back to back:
        training = every day from the backtest's first trade day up to `buffer` days before the window
        pick the candidate with the highest net Sharpe over the training days
        trade the pick through the window, starting from the book the previous window ended with

The buffer (63 or 126 trading days, 3 or 6 months) keeps the most recent past, whose 12-month signals overlap the
test window's, out of the choice. Test windows tile the out-of-sample period with no gaps, so the stitched daily
series is what one account following the rule would have earned, switching costs included: each window's first trade
moves from the previous window's book to the new pick's and pays that turnover at the stock's cost tier.

    wf = walk_forward(inp, candidates, start=start, buffer=63)
    wf["result"].net()             # out-of-sample daily net returns
    wf["picks"]                    # [{"test_start", "test_end", "train_end", "pick", "train_sharpe"}]
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from strategy import backtest as bt, stats

TRAIN_MIN = 252    # trading days of strategy returns before the first choice
TEST_LEN = 63      # a quarter of trading days per test window
BUFFERS = (63, 126)


def windows(begin: int, end: int, buffer: int, train_min: int = TRAIN_MIN,
            test_len: int = TEST_LEN) -> list[tuple[int, int, int]]:
    """(train_end, test_start, test_end) positions, test windows back to back; training is [begin, train_end)."""
    if buffer < 0 or train_min < 1 or test_len < 1:
        raise ValueError("buffer must be >= 0, train_min and test_len >= 1")
    out, a = [], begin + train_min + buffer
    while a < end:
        out.append((a - buffer, a, min(a + test_len, end)))
        a += test_len
    return out


def walk_forward(inp: bt.Inputs, candidates: dict[str, tuple[float, float, str]], start: int, buffer: int,
                 columns: list[str] | None = None, mask: pd.DataFrame | None = None, mult: float = 1.0,
                 train_min: int = TRAIN_MIN, test_len: int = TEST_LEN, lag: int = bt.LAG,
                 full: dict[str, bt.Result] | None = None) -> dict:
    """candidates: {label: (w_mom, w_rev, freq)}. `start` is the common first signal day of the full runs, which
    can be passed in as `full` ({label: Result}) when already computed with the same start, columns and mask.

    Returns {"result": bt.Result over the out-of-sample days, "picks": [...], "full": {label: full-period Result}}.
    Ties in training Sharpe go to the candidate listed first.
    """
    full = full or {k: bt.simulate(inp, wm, wr, f, columns, mask, lag=lag, start=start)
            for k, (wm, wr, f) in candidates.items()}
    begin, end = start + lag, len(inp.returns)
    net = {k: r.net(mult) for k, r in full.items()}
    plan = windows(begin, end, buffer, train_min, test_len)
    if not plan:
        raise ValueError("too little history for one walk-forward window")

    n = len(columns or inp.returns.columns)
    w, picks, parts = np.zeros(n), [], []
    for train_end, a, b in plan:
        scores = {k: stats.sharpe(x[:train_end - begin]) for k, x in net.items()}
        pick = max(scores, key=lambda k: (scores[k], -list(candidates).index(k)))
        wm, wr, f = candidates[pick]
        res = bt.simulate(inp, wm, wr, f, columns, mask, lag=lag, start=a - lag, stop=b, w0=w)
        w = res.weights
        parts.append(res)
        idx = inp.returns.index
        picks.append({"train_end": idx[train_end - 1], "test_start": idx[a], "test_end": idx[b - 1],
                      "pick": pick, "train_sharpe": scores[pick]})
    result = bt.Result(dates=pd.DatetimeIndex(np.concatenate([p.dates for p in parts])),
                       gross=np.concatenate([p.gross for p in parts]), cost=np.concatenate([p.cost for p in parts]),
                       traded=np.concatenate([p.traded for p in parts]), holdings=parts[-1].holdings, weights=w)
    return {"result": result, "picks": picks, "full": full, "buffer": buffer, "test_len": test_len,
            "train_min": train_min}


def hindsight_pick(full: dict[str, bt.Result], mult: float = 1.0) -> str:
    """The candidate with the best net Sharpe over the whole backtest: the choice the full-period table invites."""
    return max(full, key=lambda k: (stats.sharpe(full[k].net(mult)), -list(full).index(k)))


def restrict(res: bt.Result, dates: pd.DatetimeIndex) -> bt.Result:
    """A full-period run cut to `dates` (all inside the run), to set it beside the out-of-sample series."""
    pos = res.dates.get_indexer(dates)
    if (pos < 0).any():
        raise ValueError("dates outside the run")
    return bt.Result(dates=res.dates[pos], gross=res.gross[pos], cost=res.cost[pos], traded=res.traded[pos],
                     holdings=res.holdings, weights=res.weights)
