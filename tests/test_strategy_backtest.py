"""Backtest mechanics and statistics on synthetic prices: timing, turnover, costs, intervals."""
import numpy as np
import pandas as pd
import pytest

from common import costs
from strategy import backtest as bt, stats
from strategy.data import Panel


def inputs(returns: pd.DataFrame, momentum: pd.DataFrame, bps: float = 10.0) -> bt.Inputs:
    ones = pd.DataFrame(True, index=returns.index, columns=returns.columns)
    return bt.Inputs(returns=returns, momentum=momentum, reversal=-momentum, eligible=ones,
                     liquidity_pct=ones * 0.5, cost_bps=ones * bps)


def test_top_third_in_equal_weight_and_equal_weight_mode():
    s = np.array([0.9, -0.2, 0.5, 0.1, 0.0, -0.5, np.nan, 0.95])
    e = np.array([True] * 7 + [False])
    assert bt.target_weights(s, e).tolist() == [0.5, 0, 0.5, 0, 0, 0, 0, 0]      # top 2 of the 6 that can be ranked
    assert bt.target_weights(s, e, equal_weight=True).tolist() == [1 / 6] * 6 + [0, 0]
    assert bt.target_weights(s, np.zeros(8, dtype=bool)).sum() == 0


def test_rebalance_days_are_the_last_trading_day_of_each_period():
    idx = pd.bdate_range("2024-01-01", "2024-03-31")
    m = idx[bt.rebalance_days(idx, "monthly")]
    assert [d.strftime("%Y-%m-%d") for d in m] == ["2024-01-31", "2024-02-29", "2024-03-29"]
    assert all(d.day_of_week == 4 for d in idx[bt.rebalance_days(idx, "weekly")][:-1])
    assert len(bt.rebalance_days(idx, "quarterly")) == 1


def test_the_trade_happens_the_day_after_the_signal_and_costs_come_off_gross():
    idx = pd.bdate_range("2024-01-01", periods=8)
    rets = pd.DataFrame({"A": [0, 0, 0.10, 0.02, 0.01, 0, 0, 0], "B": [0, 0, 0.50, -0.01, 0.0, 0, 0, 0],
                         "C": [0.0] * 8}, index=idx, dtype=float)
    mom = pd.DataFrame({"A": 1.0, "B": 0.0, "C": -1.0}, index=idx)
    res = bt.simulate(inputs(rets, mom, bps=10.0), 1.0, 0.0, "quarterly", start=1)
    assert res.dates[0] == idx[2]                 # signal at day 1's close, bought at day 2's close
    assert res.gross[0] == 0.0                    # day 2's jump in A is not earned: A was bought at that close
    assert res.gross[1] == pytest.approx(0.02) and res.gross[2] == pytest.approx(0.01)
    assert res.traded[0] == pytest.approx(1.0) and res.cost[0] == pytest.approx(10 / 10_000)
    assert np.allclose(res.net(0.0), res.gross) and np.allclose(res.net(2.0), res.gross - 2 * res.cost)


def test_turnover_counts_drift_back_to_equal_weight():
    idx = pd.bdate_range("2024-01-01", "2024-03-29")
    rets = pd.DataFrame({"A": 0.01, "B": 0.0}, index=idx)
    mom = pd.DataFrame({"A": 1.0, "B": 1.0}, index=idx)
    res = bt.simulate(inputs(rets, mom), 1.0, 0.0, "monthly", equal_weight=True, start=0)
    trades = res.traded[res.traded > 0]
    assert trades[0] == pytest.approx(1.0)        # buying in from cash
    assert len(trades) == 3 and all(0 < t < 0.3 for t in trades[1:])   # then only the drift is traded back


def test_momentum_holds_the_stock_that_keeps_rising_on_real_signal_code():
    idx = pd.bdate_range("2018-01-01", periods=700)
    rng = np.random.default_rng(0)
    close = pd.DataFrame({t: 100 * np.exp(np.cumsum(rng.normal(d, 0.01, 700)))
                          for t, d in [("UP", 0.002), ("FLAT", 0.0), ("DOWN", -0.002)]}, index=idx)
    dv = pd.DataFrame(1e8, index=idx, columns=close.columns)
    inp = bt.prepare(Panel(close=close, dollar_volume=dv, cap=None, source="synthetic"), list(close.columns))
    assert not inp.eligible.iloc[:253].any().any() and inp.eligible.iloc[300].all()
    res = bt.simulate(inp, 1.0, 0.0, "monthly")
    rev = bt.simulate(inp, 0.0, 1.0, "monthly")
    assert stats.annual_return(res.gross) > 0.3 > stats.annual_return(rev.gross)
    assert res.holdings == 1


def test_cost_tier_comes_from_the_shared_cost_model():
    pct = pd.DataFrame({"A": [0.9, np.nan], "B": [0.5, 0.1]})
    bps = bt.tier_bps(pct)
    assert bps.iloc[0].tolist() == [costs.COST_BPS["high"], costs.COST_BPS["mid"]]
    assert bps.iloc[1].tolist() == [costs.DEFAULT_BPS, costs.COST_BPS["low"]]


def test_segment_mask_uses_the_cap_on_each_day():
    cap = pd.DataFrame({"A": [12e9, 9e9], "B": [1e9, 2.5e9]})
    assert bt.segment_mask(cap, "large")["A"].tolist() == [True, False]
    assert bt.segment_mask(cap, "mid")["B"].tolist() == [False, True]
    assert bt.segment_mask(cap, "small")["B"].tolist() == [True, False]


def test_sharpe_interval_brackets_the_estimate_and_widens_with_fewer_days():
    x = np.random.default_rng(1).normal(0.0005, 0.01, 2000)
    lo, hi = stats.sharpe_ci(x)
    assert lo < stats.sharpe(x) < hi
    lo_s, hi_s = stats.sharpe_ci(x[:250])
    assert hi_s - lo_s > hi - lo
    dlo, dhi = stats.sharpe_diff_ci(x, x)
    assert dlo == pytest.approx(0) and dhi == pytest.approx(0)


def test_block_bootstrap_keeps_runs_of_consecutive_days():
    idx = stats.block_indices(10, 4, 3, seed=0)
    assert idx.shape == (3, 10)
    steps = np.diff(idx[:, :4], axis=1) % 10
    assert (steps == 1).all()


def test_drawdown_and_annual_return_by_hand():
    assert stats.max_drawdown([0.1, -0.5, 0.2]) == pytest.approx(0.5)
    assert stats.max_drawdown([-0.2]) == pytest.approx(0.2)      # a fall on day one counts from the starting value
    assert stats.max_drawdown([0.01, 0.01]) == 0.0
    assert stats.annual_return([0.01] * 252) == pytest.approx(1.01 ** 252 - 1)


def test_a_point_in_time_segment_starts_without_half_the_columns():
    import numpy as np
    import pandas as pd
    elig = pd.DataFrame(False, index=range(10), columns=list("abcdefgh"))
    elig.loc[4:, ["a", "b", "c"]] = True          # the segment never holds half of the eight columns
    assert bt.first_signal_day(elig) is None
    assert bt.first_signal_day(elig, 3, half=False) == 4


def test_liquidity_mask_uses_the_cost_tier_bands_on_each_day():
    pct = pd.DataFrame({"A": [0.9, 0.5, np.nan], "B": [0.2, 2 / 3, 1 / 3]})
    assert bt.liquidity_mask(pct, "high")["A"].tolist() == [True, False, False]
    assert bt.liquidity_mask(pct, "high")["B"].tolist() == [False, True, False]      # 2/3 is the high band's edge
    assert bt.liquidity_mask(pct, "mid")["B"].tolist() == [False, False, True]
    assert bt.liquidity_mask(pct, "low")["B"].tolist() == [True, False, False]
    total = sum(bt.liquidity_mask(pct, t).astype(int) for t in bt.LIQUIDITY_TIERS)
    assert total["A"].tolist() == [1, 1, 0]                                           # one tier each, none when unknown
    with pytest.raises(ValueError):
        bt.liquidity_mask(pct, "large")
