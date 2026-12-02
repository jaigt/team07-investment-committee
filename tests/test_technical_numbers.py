import pathlib, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "technical"))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "fact-checker"))
import factcheck as fc  # noqa: E402
import technical as tech  # noqa: E402
from common.contract import Request  # noqa: E402
from common.sqlite_log import SqliteToolLog  # noqa: E402


def frame(closes, volume=1_000):
    idx = pd.bdate_range(end="2026-11-27", periods=len(closes))
    return pd.DataFrame({"Close": closes, "Volume": volume}, index=idx)


def wavy(n=400, amp=3.0, base=100.0, drift=0.0):
    return list(base + np.arange(n) * drift + np.sin(np.arange(n) / 4) * amp)


def test_momentum_12_1_skips_the_latest_month():
    close = pd.Series(np.r_[np.linspace(100, 200, 300), np.linspace(200, 100, 21)])
    assert tech.momentum_12_1(close) == pytest.approx(close.iloc[-22] / close.iloc[-253] - 1)
    assert tech.momentum_12_1(close.iloc[:200]) is None


def test_max_drawdown_is_the_deepest_fall_from_a_running_peak():
    close = pd.Series([100.0] * 20 + [120, 90, 110, 130, 104])
    assert tech.max_drawdown(close) == pytest.approx(90 / 120 - 1)
    assert tech.max_drawdown(close.iloc[:-1]) == pytest.approx(90 / 120 - 1)
    assert tech.max_drawdown(pd.Series([1, 2, 3])) is None


def test_volatility_is_higher_for_a_choppier_series_and_none_without_history():
    calm, wild = pd.Series(wavy(amp=1.0)), pd.Series(wavy(amp=8.0))
    assert tech.daily_vol(wild, 252) > 3 * tech.daily_vol(calm, 252)
    assert tech.daily_vol(calm.iloc[:10], 21) is None


def test_typical_month_move_grows_with_volatility():
    calm, wild = pd.Series(wavy(amp=1.0)), pd.Series(wavy(amp=8.0))
    assert tech.typical_month_move(wild) > tech.typical_month_move(calm) > 0


def test_volume_ratio_compares_recent_to_longer_average():
    v = frame(wavy(300))
    v.loc[v.index[-20:], "Volume"] = 3_000
    assert tech.volume_ratio(v) == pytest.approx((3_000 * 20 / 20) / ((3_000 * 20 + 1_000 * 80) / 100))
    assert tech.volume_ratio(pd.DataFrame({"Close": [1.0] * 300})) is None


def test_snapshot_carries_the_new_numbers():
    snap = tech.technical_snapshot(frame(wavy(400)), "T")
    for k in ("ret_12_1", "from_52w_high", "above_sma_200", "vol_21d", "vol_1y", "max_drawdown_1y",
              "volume_ratio", "typical_month_move"):
        assert snap[k] is not None, k
    assert snap["from_52w_high"] <= 0 and snap["max_drawdown_1y"] <= 0


def test_a_short_history_leaves_long_window_numbers_empty_and_still_scores():
    snap = tech.technical_snapshot(frame(wavy(120)), "T")
    assert snap["ret_12_1"] is None and snap["above_sma_200"] is None
    assert -1 <= tech.signal_scores(snap)[0] <= 1


def test_patterns_carry_a_small_share_of_the_score():
    assert tech.PATTERN_WEIGHT <= 0.2
    snap = tech.technical_snapshot(frame(wavy(400)), "T")
    base = tech.decide(snap, "medium")["score"]
    with_pattern = tech.decide(snap, "medium", pattern=1.0)["score"]
    assert abs(with_pattern - base) <= tech.PATTERN_WEIGHT * 2 + 1e-9


def test_risk_notes_name_high_volatility_and_deep_falls():
    quiet = tech.technical_snapshot(frame(wavy(400, amp=1.0)), "T")
    assert tech.risk_notes(quiet) == []
    crash = frame(list(np.linspace(100, 200, 330)) + list(np.linspace(200, 100, 70)))
    notes = tech.risk_notes(tech.technical_snapshot(crash, "T"))
    assert any("deep fall" in n for n in notes)


def test_the_finding_leads_with_numbers_passes_the_fact_checker_and_never_sets_risk_flags(tmp_path):
    log = SqliteToolLog(str(tmp_path / "log.db"))
    closes = list(np.linspace(100, 200, 300) + np.sin(np.arange(300) / 5) * 4) + list(np.linspace(200, 120, 100))
    req = Request(question="Is AAPL risky?", run_id="n1", tickers=["AAPL"], horizon="medium")
    f = tech.technical(req, log, prices=frame(closes))
    for phrase in ("12-month return", "52-week high", "typical one-month move", "deepest fall"):
        assert phrase in f.summary, phrase
    assert f.summary.index("typical one-month move") < f.summary.index("Chart patterns")
    assert f.risk_flags == []        # reserved for the risk manager's breached limits; the resolver would veto on it
    res = fc.check(f.summary, log.for_run("n1"), run_id="n1")
    assert res.dropped == [], res.report()
