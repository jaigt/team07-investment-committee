"""Walk-forward choice of strategy: windows, no look-ahead, the buffer, and chained books that pay switching costs."""
import numpy as np
import pandas as pd
import pytest

from strategy import backtest as bt, walkforward as wf

BPS = 10.0
SWITCH = 300        # X rises before this day and falls after it; Z does the opposite


def inputs(returns: pd.DataFrame, momentum: pd.DataFrame, bps: float = BPS) -> bt.Inputs:
    ones = pd.DataFrame(True, index=returns.index, columns=returns.columns)
    return bt.Inputs(returns=returns, momentum=momentum, reversal=-momentum, eligible=ones,
                     liquidity_pct=ones * 0.5, cost_bps=ones * bps)


@pytest.fixture
def regime():
    n, d = 800, 0.001
    t = np.arange(n)
    noise = 0.0005 * (-1.0) ** t
    trend = np.where(t < SWITCH, d, -d)
    idx = pd.bdate_range("2018-01-01", periods=n)
    rets = pd.DataFrame({"X": trend + noise, "Y": noise, "Z": -trend + noise}, index=idx)
    mom = pd.DataFrame({"X": 1.0, "Y": 0.0, "Z": -1.0}, index=idx)     # momentum holds X, reversal holds Z
    cands = {"momentum monthly": (1.0, 0.0, "monthly"), "reversal monthly": (0.0, 1.0, "monthly")}
    return inputs(rets, mom), cands


def test_windows_tile_the_test_period_and_leave_the_buffer_out_of_training():
    w = wf.windows(begin=1, end=500, buffer=63, train_min=252, test_len=63)
    assert w[0] == (253, 316, 379)
    assert all(a - te == 63 for te, a, _ in w)
    assert all(w[i][2] == w[i + 1][1] for i in range(len(w) - 1))        # back to back, no gaps
    assert w[-1][2] == 500                                               # the last window is cut at the end
    assert wf.windows(1, 300, 63, 252, 63) == []


def test_a_run_can_start_from_a_book_and_stop_early():
    idx = pd.bdate_range("2024-01-01", periods=8)
    rets = pd.DataFrame({"A": [0.0, 0, 0.10, 0.02, 0, 0, 0, 0], "B": [0.0, 0, 0.50, -0.01, 0, 0, 0, 0],
                         "C": [0.0] * 8}, index=idx)
    mom = pd.DataFrame({"A": 1.0, "B": 0.0, "C": -1.0}, index=idx)
    res = bt.simulate(inputs(rets, mom), 1.0, 0.0, "quarterly", start=1, stop=5, w0=np.array([0.0, 1.0, 0.0]))
    assert len(res.dates) == 3 and res.dates[-1] == idx[4]
    assert res.gross[0] == pytest.approx(0.50)                           # the old book (B) earns the trade day
    assert res.traded[0] == pytest.approx(2.0) and res.cost[0] == pytest.approx(2 * BPS / 10_000)
    assert res.weights.tolist() == [1.0, 0.0, 0.0]
    plain = bt.simulate(inputs(rets, mom), 1.0, 0.0, "quarterly", start=1)
    assert plain.gross[0] == 0.0 and plain.traded[0] == pytest.approx(1.0)     # from cash, unchanged


def test_the_pick_uses_only_training_days_and_the_buffer_delays_the_switch(regime):
    inp, cands = regime
    idx = inp.returns.index
    first_rev = {}
    for buffer in (0, 126):
        out = wf.walk_forward(inp, cands, start=0, buffer=buffer)
        for p in out["picks"]:
            assert idx.get_loc(p["test_start"]) - idx.get_loc(p["train_end"]) == buffer + 1
        assert out["picks"][0]["pick"] == "momentum monthly"
        first_rev[buffer] = next(idx.get_loc(p["test_start"]) for p in out["picks"] if p["pick"] == "reversal monthly")
    # X's training Sharpe turns negative once training reaches past ~day 600: at 631 without a buffer, 757 with one
    assert first_rev == {0: 631, 126: 757}


def test_out_of_sample_returns_follow_the_pick_and_pay_to_switch(regime):
    inp, cands = regime
    out = wf.walk_forward(inp, cands, start=0, buffer=0)
    res, idx = out["result"], inp.returns.index
    assert res.dates[0] == idx[253] and res.dates[-1] == idx[-1] and res.dates.is_unique
    mom_net = wf.restrict(out["full"]["momentum monthly"], res.dates).net()
    held_x = res.dates < idx[631]
    # while the pick stays on momentum the book never changes, so after the first buy the returns match the full run
    assert np.allclose(res.net()[held_x][1:], mom_net[held_x][1:])
    k = res.dates.get_loc(idx[631])
    assert res.gross[k] == pytest.approx(inp.returns["X"].iloc[631])     # X is still held on the switch day
    assert res.traded[k] == pytest.approx(2.0) and res.cost[k] == pytest.approx(2 * BPS / 10_000)
    assert res.traded[0] == pytest.approx(1.0)                           # the first window buys in from cash


def test_hindsight_picks_the_full_period_winner(regime):
    inp, cands = regime
    out = wf.walk_forward(inp, cands, start=0, buffer=63)
    assert wf.hindsight_pick(out["full"]) == "reversal monthly"         # Z rises for 500 of the 800 days


def test_the_backtest_report_runs_end_to_end_with_walk_forward_sections():
    from evaluation import strategy_backtest as sb
    from strategy.data import Panel
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2016-01-01", periods=1400)
    names = {"large": ["L1", "L2", "L3", "L4", "L5", "L6"], "mid": ["M1", "M2", "M3", "M4", "M5", "M6"],
             "small": ["S1", "S2", "S3", "S4", "S5", "S6"]}
    tickers = [t for v in names.values() for t in v]
    close = pd.DataFrame({t: 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, len(idx)))) for t in [*tickers, "SPY"]},
                         index=idx)
    dv = pd.DataFrame({t: rng.uniform(1e6, 1e9) for t in close.columns}, index=idx)
    out = sb.run(Panel(close=close, dollar_volume=dv, cap=None, source="synthetic"), {**names, "benchmark": "SPY"})
    for buffer in wf.BUFFERS:
        w = out["walk"][buffer]
        assert w["result"].dates[0] > out["dates"][0] and w["result"].dates[-1] == idx[-1]
        assert all(r["net"]["max_dd"] >= 0 for r in w["rows"].values())
    meta = {"segments": names, "benchmark": "SPY", "source": "synthetic", "start": "2016-01-01", "end": "2021-05-13",
            "fetched": "2026-12-02", "segment_note": "Fixed lists."}
    md = sb.to_markdown(out, meta)
    assert "## Walk-forward: choosing the strategy without hindsight" in md
    assert "### 3-month buffer (63 trading days)" in md and "### 6-month buffer (126 trading days)" in md
    assert "| walk-forward pick |" in md and "| SPY buy and hold |" in md
    assert "## By liquidity tier (monthly rebalancing, costs at 1x)" in md
    for tier in ("high", "mid", "low"):
        assert f"| {tier} | momentum |" in md and f"{tier} liquidity" in out["sets"]
    section = md.split("## Walk-forward")[1].split("## By cap")[0]
    assert not [ln for ln in section.splitlines() if ln.startswith("| ") and ln.rstrip().endswith("% |")
                and ln.split("|")[-2].strip().startswith("-")]          # max drawdown, the last column, is positive
