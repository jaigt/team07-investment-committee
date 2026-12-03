"""Horizon weights: walk-forward with an embargo, the adoption rule, and the two evaluation entry points, offline."""
import json

import numpy as np
import pandas as pd
import pytest

import technical as tech
from evaluation import horizon_weights as hw, strategy_backtest as sb
from strategy import horizon as hz
from strategy.data import Panel


def closes(n_stocks=24, n_days=1500, drift_spread=0.0, seed=0):
    """Random walks; with drift_spread > 0 each stock keeps its own drift, so past winners keep winning."""
    rng = np.random.default_rng(seed)
    drift = rng.normal(0, drift_spread, n_stocks)
    r = rng.normal(0, 0.015, (n_days, n_stocks)) + drift
    idx = pd.bdate_range("2015-01-01", periods=n_days)
    return pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=idx, columns=[f"S{i:02d}" for i in range(n_stocks)])


def test_embargo_is_at_least_a_quarter_and_never_shorter_than_the_window():
    assert hz.embargo(21) == 63 and hz.embargo(63) == 63 and hz.embargo(252) == 252


def test_samples_use_past_closes_for_features_and_the_future_only_for_labels():
    c = closes(4, 600)
    df = hz.build_samples(c)
    row = df.iloc[len(df) // 2]
    i = c.index.get_loc(row.date)
    assert row.fwd_short == pytest.approx(c[row.ticker].iloc[i + 21] / c[row.ticker].iloc[i] - 1)
    later = c.copy()
    later.iloc[i + 1:] *= 2
    again = hz.build_samples(later)
    same = again[(again.date == row.date) & (again.ticker == row.ticker)].iloc[0]
    assert same.momentum == row.momentum and same.reversion == row.reversion
    assert df.date.min() >= c.index[253]          # a year of history before the first sample


@pytest.mark.parametrize("horizon", ["short", "medium", "long"])
def test_no_training_label_reaches_the_test_window(horizon, monkeypatch):
    df = hz.build_samples(closes(6, 1500))
    last_train, real = [], hz.fit

    def spy(train, y):
        last_train.append(train.pos.max())
        return real(train, y)
    monkeypatch.setattr(hz, "fit", spy)
    out = hz.walk_forward(df, horizon)
    days = hz.FORWARD[horizon]
    assert out["windows"] == len(last_train) > 0 and out["embargo_days"] == hz.embargo(days)
    assert out["shortest_gap_days"] >= hz.embargo(days) and out["shortest_gap_days"] > days
    assert max(last_train) + days < df.pos.max()


def test_a_planted_momentum_effect_is_found_out_of_sample_and_adopted():
    df = hz.build_samples(closes(24, 1500, drift_spread=0.001))
    ev = hz.walk_forward(df, "short")
    fit = hz.full_fit(df, "short")
    assert ev["fitted"]["ci"][0] > 0 and ev["momentum_only"]["rank_corr"] > 0
    assert fit["coef"]["momentum"] > 0 and fit["hac_t"]["momentum"] > 2
    assert abs(fit["weights"]["momentum"]) + abs(fit["weights"]["reversion"]) == pytest.approx(1)
    assert hz.adopt(ev, fit["weights"])[0] is True


def test_pure_noise_is_not_adopted():
    df = hz.build_samples(closes(24, 1500, drift_spread=0.0, seed=3))
    ev = hz.walk_forward(df, "medium")
    ok, why = hz.adopt(ev, hz.full_fit(df, "medium")["weights"])
    assert ok is False and "rank correlation" in why


def test_the_rule_also_refuses_a_negative_momentum_weight():
    ev = {"fitted": {"rank_corr": 0.05, "ci": [0.01, 0.09]}}
    assert hz.adopt(ev, {"momentum": -0.6, "reversion": 0.4})[0] is False
    assert hz.adopt(ev, {"momentum": 0.6, "reversion": -0.4})[0] is True
    assert hz.adopt({"fitted": {"rank_corr": 0.05, "ci": [-0.01, 0.09]}}, {"momentum": 1, "reversion": 0})[0] is False


def test_vif_and_adf_report_what_they_should():
    df = hz.build_samples(closes(6, 900))
    v = hz.vifs(df, hz.FEATURES)
    assert set(v) == set(hz.FEATURES) and all(x >= 1 for x in v.values())
    adf = hz.adf_share(df)
    assert adf["reversion"]["share_stationary"] >= 0.5 and adf["momentum"]["stocks"] == 6


def _universe(tmp_path, c):
    cols = list(c.columns)
    u = {"benchmark": "SPY", "as_of": "2026-01-02", "large": cols[:4], "mid": cols[4:8], "small": cols[8:12]}
    path = tmp_path / "universe.json"
    path.write_text(json.dumps(u))
    return path


def _panel(c):
    c = c.assign(SPY=c.mean(axis=1))
    return Panel(close=c, dollar_volume=pd.DataFrame(1e8, index=c.index, columns=c.columns), cap=None, source="synthetic")


def test_horizon_weights_cli_writes_the_report_and_a_file_the_analyst_reads(tmp_path, monkeypatch):
    c = closes(12, 1500, drift_spread=0.001, seed=5)
    monkeypatch.setattr(hw, "load_panel", lambda tickers, source, period: _panel(c))
    wpath = tmp_path / "w.json"
    hw.main(["--universe", str(_universe(tmp_path, c)), "--out", str(tmp_path), "--weights", str(wpath)])
    md = (tmp_path / "horizon_weights.md").read_text()
    assert "Newey-West" in md and "Dickey-Fuller" in md and "VIF" in md
    w = json.loads(wpath.read_text())
    assert set(w["horizons"]) == {"short", "medium", "long"} and set(w["segments"]) == {"large", "mid", "small"}
    live = tech.load_weights(wpath)
    for h, e in w["horizons"].items():
        want = (e["weights"]["momentum"], e["weights"]["reversion"]) if e["adopted"] else tech.DEFAULT_WEIGHTS[h]
        assert live[h] == pytest.approx(want)


def test_strategy_backtest_cli_compares_frequencies_costs_and_segments(tmp_path, monkeypatch):
    c = closes(12, 900, drift_spread=0.0005, seed=6)
    monkeypatch.setattr(sb, "load_panel", lambda tickers, source, period: _panel(c))
    sb.main(["--universe", str(_universe(tmp_path, c)), "--out", str(tmp_path)])
    md = (tmp_path / "strategy_backtest.md").read_text()
    for phrase in ("weekly", "monthly", "quarterly", "2x costs", "Net minus SPY", "| small | momentum |",
                   "Survivorship", "## By liquidity tier", "## Walk-forward"):
        assert phrase in md, phrase
