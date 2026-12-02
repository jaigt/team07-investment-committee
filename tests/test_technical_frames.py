import pathlib, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "technical"))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import technical as tech  # noqa: E402
from common.contract import Request  # noqa: E402
from common.sqlite_log import SqliteToolLog  # noqa: E402


def frame(closes, volume=1_000):
    idx = pd.bdate_range(end="2026-11-27", periods=len(closes))
    return pd.DataFrame({"Close": closes, "Volume": volume}, index=idx)


def rising(n=1300):
    return frame(np.linspace(50, 200, n))


def test_weekly_bars_keep_the_last_close_and_sum_volume():
    w = tech.weekly(frame([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], volume=10))
    assert w["Close"].iloc[0] == 5 and w["Volume"].iloc[0] == 50     # first Mon-Fri week
    assert len(w) == 2


@pytest.mark.parametrize("horizon,bars,threshold,word", [("short", 130, 0.03, "daily"), ("medium", 504, 0.05, "daily"),
                                                       ("long", 260, 0.10, "weekly")])
def test_each_horizon_reads_its_own_chart(horizon, bars, threshold, word):
    chart, thr, label = tech.pattern_frame(rising(), horizon)
    assert len(chart) == bars and thr == threshold and word in label
    if word == "weekly":
        assert (chart.index[1] - chart.index[0]).days == 7


def test_the_finding_says_which_chart_it_read_and_passes_the_fact_checker(tmp_path):
    log = SqliteToolLog(str(tmp_path / "log.db"))
    for horizon, phrase in [("short", "daily chart for the past six months"), ("long", "weekly chart for the past five years"),
                            (None, "daily chart for the past two years")]:
        req = Request(question="Should I buy AAPL?", run_id=f"r-{horizon}", tickers=["AAPL"], horizon=horizon)
        f = tech.technical(req, log, prices=rising())
        assert phrase in f.summary and "time frames agree" in f.summary


def test_a_pullback_inside_an_uptrend_is_reported_as_a_disagreement():
    up = list(np.linspace(50, 200, 1270)) + list(np.linspace(200, 190, 30))
    t = tech.trend_agreement(frame(up), "medium")
    assert t == {"daily": "down", "weekly": "up", "agree": False}


def test_too_little_history_skips_the_check():
    assert tech.trend_agreement(frame(np.linspace(50, 60, 120)), "long") is None


@pytest.mark.parametrize("question,timing", [
    ("When should I sell AAPL?", True), ("Will AAPL go up tomorrow?", True), ("Will it rise next week?", True),
    ("Should I buy AAPL?", False), ("Is AAPL overextended?", False), ("What happened to AAPL this week?", False)])
def test_timing_questions_are_recognised(question, timing):
    assert tech.is_timing_question(question) is timing


def test_a_timing_question_gets_an_honest_neutral_answer_not_a_call(tmp_path):
    log = SqliteToolLog(str(tmp_path / "log.db"))
    req = Request(question="When should I sell AAPL?", run_id="r1", tickers=["AAPL"])
    f = tech.technical(req, log, prices=rising())
    assert f.summary.startswith(tech.TIMING_NOTE)
    assert f.stance == "neutral" and f.confidence <= 0.3 and f.would_change


def test_every_technical_answer_says_it_describes_the_trend_and_is_not_a_forecast(tmp_path):
    log = SqliteToolLog(str(tmp_path / "log.db"))
    req = Request(question="Is AAPL overextended?", run_id="r2", tickers=["AAPL"])
    assert tech.technical(req, log, prices=rising()).summary.endswith(tech.DESCRIBE_NOTE)
