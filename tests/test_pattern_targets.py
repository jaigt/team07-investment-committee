import importlib, pathlib, sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
pt = importlib.import_module("evaluation.pattern_targets")
from test_pattern_hit_rate import series  # noqa: E402


def path(*moves):
    return np.array([100.0, *moves])


def test_a_trade_ends_at_the_first_close_at_the_target_or_the_stop():
    assert pt.trade(path(101, 106, 90, 100, 100), 0, True, 0.05, 0.02, horizon=4) == ("target", 2.5)
    assert pt.trade(path(99, 97, 120, 100, 100), 0, True, 0.05, 0.02, horizon=4) == ("stop", -1.0)


def test_a_bearish_trade_wins_when_the_price_falls():
    assert pt.trade(path(98, 94, 110, 100, 100), 0, False, 0.05, 0.02, horizon=4) == ("target", 2.5)
    assert pt.trade(path(102, 110, 90, 100, 100), 0, False, 0.05, 0.02, horizon=4) == ("stop", -1.0)


def test_a_trade_that_reaches_neither_is_closed_at_the_market_in_units_of_risk():
    outcome, r = pt.trade(path(101, 101, 101, 101, 101), 0, True, 0.05, 0.02, horizon=4)
    assert outcome == "timeout" and r == pytest.approx(0.5)      # +1% at a 2% stop is half a unit


def test_a_trade_with_too_little_data_is_skipped():
    assert pt.trade(path(101, 102), 0, True, 0.05, 0.02, horizon=60) is None


def test_the_plan_uses_the_patterns_own_target_and_half_its_height_as_the_stop():
    e = {"direction": "bearish", "entry": 100.0, "level": 100.0, "target": 90.0}
    target_pct, stop_pct = pt.plan(e)
    assert target_pct == pytest.approx(0.10) and stop_pct == pytest.approx(0.05)
    assert pt.plan({**e, "entry": 85.0}) is None                 # already past the target: nothing left to trade
    assert pt.plan({"direction": "bullish", "entry": 50.0, "level": 49.0, "target": float("nan")}) == (0.08, 0.04)


def test_the_pattern_is_compared_with_the_same_trade_on_random_days():
    df = series([100, 120, 108, 119.5, 104, 90, 85, 80, 75, 70, 65, 60, 55], days=30)
    rows = pt.evaluate(df, "TEST", step=1)
    tops = [r for r in rows if r["pattern"] == "double_top"]
    assert tops and tops[0]["outcome"] in {"target", "stop", "timeout"}
    assert all(0 <= r["base_target"] <= 1 for r in rows)
    table = pt.summarize(rows)
    assert {"mean_r", "base_mean_r", "edge_r", "beats_random_days"} <= set(table.columns)


def test_cli_writes_the_report_and_the_trades(tmp_path):
    csv = tmp_path / "TEST.csv"
    series([100, 120, 108, 119.5, 104, 90, 85, 80, 75, 70, 65, 60, 55], days=30).to_csv(csv)
    pt.main(["--csv", str(csv), "--out", str(tmp_path / "out")])
    assert "Do patterns reach their target" in (tmp_path / "out" / "pattern_targets.md").read_text()
    assert (tmp_path / "out" / "pattern_trades.csv").exists()
