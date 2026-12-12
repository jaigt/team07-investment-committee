"""Momentum and reversal sub-signals: the scalar (live) and panel (horizon fit) forms agree, and only the past is used."""
import math

import numpy as np
import pandas as pd
import pytest

import technical as tech
from strategy import signals


def walk(n=400, seed=0, drift=0.0003, vol=0.015):
    r = np.random.default_rng(seed).normal(drift, vol, n)
    return pd.Series(100 * np.exp(np.cumsum(r)), index=pd.bdate_range("2020-01-01", periods=n))


def panel():
    a, b = walk(400, 1), walk(400, 2)
    b.iloc[:150] = np.nan                 # a stock that listed later
    b = b.drop(b.index[200:203])          # and missed three days
    return pd.DataFrame({"A": a, "B": b})


@pytest.mark.parametrize("ticker", ["A", "B"])
def test_panel_inputs_match_the_scalar_form_on_every_day(ticker):
    close = panel()
    x = signals.panel_inputs(close)
    s = close[ticker].dropna()
    for day in [s.index[10], s.index[60], s.index[130], s.index[230], s.index[-1]]:
        scalar = signals.inputs(s.loc[:day])
        for k in signals.INPUTS:
            got = x[k].loc[day, ticker]
            if scalar[k] is None:
                assert math.isnan(got), (k, day)
            else:
                assert got == pytest.approx(scalar[k], rel=1e-9), (k, day)


def test_scores_are_the_same_for_one_day_and_for_the_panel():
    close = panel()
    x = signals.panel_inputs(close)
    mom, rev = signals.momentum_score(x), signals.reversal_score(x)
    for t in ("A", "B"):
        s = close[t].dropna()
        one = signals.inputs(s)
        assert mom[t].iloc[-1] == pytest.approx(signals.momentum_score(one))
        assert rev[t].iloc[-1] == pytest.approx(signals.reversal_score(one))
    assert ((mom >= -1) & (mom <= 1)).all().all() and ((rev >= -1) & (rev <= 1)).all().all()


def test_a_signal_on_a_day_never_changes_when_later_prices_change():
    close = panel()
    later = close.copy()
    later.iloc[300:] *= 3.0
    before, after = signals.panel_inputs(close), signals.panel_inputs(later)
    for k in signals.INPUTS:
        pd.testing.assert_frame_equal(before[k].iloc[:300], after[k].iloc[:300])


def test_a_fall_reads_as_bullish_for_the_reversion_analyst_and_a_rise_as_bearish():
    base = list(np.full(300, 100.0))
    down = pd.Series(base + [97, 94, 91], index=pd.bdate_range("2020-01-01", periods=303))
    up = pd.Series(base + [103, 106, 109], index=down.index)
    d, u = signals.reversal_parts(signals.inputs(down)), signals.reversal_parts(signals.inputs(up))
    assert set(d) == {"rev_3d", "rev_5d", "rev_1m"}
    assert all(v > 0 for v in d.values()) and all(v < 0 for v in u.values())
    assert d["rev_3d"] > d["rev_1m"]           # the same fall is a bigger move on a 3-day scale


def test_missing_inputs_drop_out_and_the_rest_are_reweighted():
    snap = {"close": 110.0, "sma_50": 100.0, "sma_200": None, "ret_126d": None, "ret_21d": 0.1,
            "ret_12_1": None, "from_52w_high": None, "macd_hist": None}
    parts = signals.momentum_parts(snap)
    assert parts["trend"] == 1 and math.isnan(parts["ret_12_1"])      # under 200 days: price against the 50-day
    want = (0.30 * 1 + 0.20 * math.tanh(0.1 / 0.2)) / 0.50
    assert signals.momentum_score(snap) == pytest.approx(want)
    assert signals.reversal_score({}) == 0.0


def test_the_live_analyst_uses_these_definitions():
    prices = walk(400, 3).to_frame("Close")
    snap = tech.technical_snapshot(prices, "T")
    mom, rev = tech.signal_scores(snap)
    assert mom == round(signals.momentum_score(snap), 4) and rev == round(signals.reversal_score(snap), 4)
    assert tech.sma is signals.sma and tech.momentum_12_1 is signals.momentum_12_1
    subs = tech.sub_analysts(snap)
    assert set(subs["momentum_analyst"]["sub_signals"]) == set(signals.MOMENTUM_WEIGHTS)
    assert set(subs["reversion_analyst"]["sub_signals"]) == {"rev_3d", "rev_5d", "rev_1m"}
