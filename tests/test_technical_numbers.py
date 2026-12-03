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


def _snap(**kw):
    base = {"close": 100.0, "sma_50": 100.0, "sma_200": 100.0, "rsi_14": 50.0, "macd_hist": 0.0, "ret_5d": 0.0,
            "ret_21d": 0.0, "ret_126d": 0.0, "ret_12_1": 0.0, "from_52w_high": -0.05}
    return {**base, **kw}


def test_a_bounce_inside_a_clear_downtrend_is_not_called_bullish():
    # the NVDA case: well below the 200-day average, down on six months, with a sharp recent drop that reads as "oversold"
    snap = _snap(close=157, sma_50=199, sma_200=202, ret_126d=-0.30, ret_12_1=0.16, from_52w_high=-0.35, macd_hist=-1.0,
                 ret_5d=-0.05, ret_21d=-0.25, rsi_14=41.8)
    assert tech.signal_scores(snap)[0] <= -tech.TREND_CLEAR and tech.signal_scores(snap)[1] > 0
    for horizon in ("short", "medium", "long", None):
        assert tech.decide(snap, horizon)["stance"] != "bullish", horizon


def test_a_pullback_inside_a_clear_uptrend_is_not_called_bearish():
    snap = _snap(close=140, sma_50=130, sma_200=110, ret_126d=0.30, ret_12_1=0.40, from_52w_high=-0.02, macd_hist=1.0,
                 ret_5d=0.08, ret_21d=0.15, rsi_14=75.0)
    assert tech.signal_scores(snap)[0] >= tech.TREND_CLEAR and tech.signal_scores(snap)[1] < 0
    for horizon in ("short", "medium", "long", None):
        assert tech.decide(snap, horizon)["stance"] != "bearish", horizon


def test_when_there_is_no_clear_trend_the_blend_is_unchanged():
    snap = _snap(ret_126d=0.02, ret_5d=-0.08, ret_21d=-0.12, rsi_14=30.0)
    mom, rev = tech.signal_scores(snap)
    assert abs(mom) < tech.TREND_CLEAR
    w_mom, w_rev = tech.HORIZON_WEIGHTS["short"]
    assert tech.decide(snap, "short")["score"] == pytest.approx(w_mom * mom + w_rev * rev, abs=1e-3)


def test_naming_two_tickers_says_only_the_first_was_read(tmp_path):
    log = SqliteToolLog(str(tmp_path / "log.db"))
    req = Request(question="Compare AAPL and MSFT on trend", run_id="m1", tickers=["AAPL", "MSFT"])
    f = tech.technical(req, log, prices=frame(wavy(400)))
    assert "I read only AAPL here" in f.summary and "MSFT" in f.summary
    one = tech.technical(Request(question="Trend?", run_id="m2", tickers=["AAPL"]), log, prices=frame(wavy(400)))
    assert "I read only" not in one.summary


def _asked(question, closes, tmp_path):
    log = SqliteToolLog(str(tmp_path / "log.db"))
    f = tech.technical(Request(question=question, tickers=["XYZ"], run_id="q1"), log, prices=frame(closes), benchmark=frame(closes))
    return f.summary, fc.check(f.summary, log.for_run("q1"), run_id="q1")


def test_past_n_months_question_states_that_calendar_return_and_follows_its_sign(tmp_path):
    closes = list(np.linspace(100, 160, 300)) + list(np.linspace(160, 150, 100))
    text, res = _asked("Has momentum over the past three months been positive?", closes, tmp_path)
    s = pd.Series(closes, index=frame(closes).index)
    start = s.loc[:s.index[-1] - pd.DateOffset(months=3)].iloc[-1]
    assert f"Over the past 3 months it returned {tech._pct(s.iloc[-1] / start - 1)}, so its momentum over that period has been negative." in text
    assert "has been negative" in text and "over six months" in text
    assert not res.dropped_sentences
    assert tech.asked_months("last 6 months") == 6 and tech.asked_months("Is it up?") is None


def test_six_month_question_has_a_single_six_month_figure(tmp_path):
    text, _ = _asked("Is it trending up over the last six months?", wavy(drift=0.2), tmp_path)
    assert "Over the past 6 months it returned" in text and "over six months" not in text


def test_52_week_high_low_closes_and_prior_rsi_are_stated_and_survive_the_checker(tmp_path):
    closes = wavy(drift=0.1)
    text, res = _asked("Is it closer to its 52-week high or low?", closes, tmp_path)
    tail = pd.Series(closes[-252:])
    assert f"52-week high close is ${tail.max():.2f} and its 52-week low close is ${tail.min():.2f}" in text
    assert " a month ago." in text
    assert not res.dropped_sentences
