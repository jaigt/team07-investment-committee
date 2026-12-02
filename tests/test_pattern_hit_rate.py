import importlib, pathlib, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
hr = importlib.import_module("evaluation.pattern_hit_rate")


def series(waypoints, days=20, warmup=300):
    """A quiet, gently rising year of warm-up, then straight legs between the waypoints."""
    closes = list(np.linspace(80, waypoints[0], warmup))
    for a, b in zip(waypoints, waypoints[1:]):
        closes += list(np.linspace(a, b, days + 1)[1:])
    return pd.DataFrame({"Close": closes}, index=pd.bdate_range("2020-01-01", periods=len(closes)))


DOUBLE_TOP_THEN_FALL = [100, 120, 108, 119.5, 104, 90, 85]


def test_a_double_top_that_keeps_falling_is_a_hit():
    events, base = hr.scan(series(DOUBLE_TOP_THEN_FALL), "TEST", horizon=20, step=1)
    tops = [e for e in events if e["pattern"] == "double_top"]
    assert len(tops) == 1                                  # counted once, not on every day it stays visible
    e = tops[0]
    assert e["direction"] == "bearish" and e["hit"] and e["fwd_return"] < 0
    assert e["seen_date"] >= e["breakout_date"]           # no look-ahead: seen on or after the breakout
    assert base and set(base) <= {-1, 0, 1}


def test_a_double_top_that_reverses_is_a_miss():
    events, _ = hr.scan(series([100, 120, 108, 119.5, 104, 125, 130]), "TEST", horizon=20, step=1)
    tops = [e for e in events if e["pattern"] == "double_top"]
    assert tops and not tops[0]["hit"] and tops[0]["fwd_return"] > 0


def test_the_detector_never_sees_the_future(monkeypatch):
    seen_lengths, real = [], hr.pt.detect_patterns

    def spy(prices, *args):
        seen_lengths.append(prices.index[-1])
        return real(prices, *args)
    monkeypatch.setattr(hr.pt, "detect_patterns", spy)
    df = series(DOUBLE_TOP_THEN_FALL)
    hr.scan(df, "TEST", horizon=20, step=7)
    test_days = list(df.index[hr.WARMUP: len(df) - 20: 7])
    assert seen_lengths == test_days


def test_wilson_interval():
    lo, hi = hr.wilson(60, 100)
    assert lo == pytest.approx(0.502, abs=0.002) and hi == pytest.approx(0.691, abs=0.002)
    assert all(np.isnan(v) for v in hr.wilson(0, 0))


def test_summary_compares_each_direction_with_its_own_base_rate():
    events = [{"pattern": "double_top", "direction": "bearish", "hit": h, "fwd_return": r}
              for h, r in [(True, -0.05), (True, -0.02), (False, 0.01), (True, -0.03)]]
    base = [1, 1, 1, -1, -1, 0]                            # 50% up, 33% down
    row = hr.summarize(events, base).iloc[0]
    assert row.events == 4 and row.hit_rate == 0.75
    assert row.base_rate == pytest.approx(2 / 6) and row.edge == pytest.approx(0.75 - 2 / 6)
    assert row.mean_fwd_return == pytest.approx(-0.0225)
    assert row.beats_base == (row.ci_low > row.base_rate)


def test_cli_writes_the_table_and_events(tmp_path):
    csv = tmp_path / "TEST.csv"
    series(DOUBLE_TOP_THEN_FALL).to_csv(csv)
    table = hr.main(["--csv", str(csv), "--out", str(tmp_path / "out"), "--step", "1"])
    assert "double_top" in set(table.pattern)
    md = (tmp_path / "out" / "pattern_hit_rate.md").read_text()
    assert "| double_top | bearish |" in md and "Tickers: TEST" in md
    assert (tmp_path / "out" / "pattern_events.csv").exists()


def test_weekly_mode_reads_weekly_bars_with_a_wider_swing(tmp_path, monkeypatch):
    calls = []
    real = hr.pt.detect_patterns

    def spy(prices, threshold):
        calls.append((len(prices), threshold, (prices.index[1] - prices.index[0]).days))
        return real(prices, threshold)
    monkeypatch.setattr(hr.pt, "detect_patterns", spy)
    df = series([100, 120, 108, 119.5, 104, 90, 85], days=60, warmup=1300)
    events, base = hr.scan(df, "TEST", horizon=13, step=1, weekly=True)
    assert calls and all(days == 7 and thr == 0.10 and n <= 260 for n, thr, days in calls)
    assert base and set(base) <= {-1, 0, 1}


def test_cli_weekly_writes_separate_files(tmp_path):
    csv = tmp_path / "TEST.csv"
    series([100, 120, 108, 119.5, 104, 90, 85], days=60, warmup=1300).to_csv(csv)
    hr.main(["--csv", str(csv), "--weekly", "--out", str(tmp_path / "out")])
    md = (tmp_path / "out" / "pattern_hit_rate_weekly.md").read_text()
    assert "13-week horizon, weekly chart" in md and (tmp_path / "out" / "pattern_events_weekly.csv").exists()
