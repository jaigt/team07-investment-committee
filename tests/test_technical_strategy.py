"""The technical analyst's sub-analysts, fitted horizon weights, and market context (cap, liquidity, SPY), offline."""
import json
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "fact-checker"))
import factcheck as fc  # noqa: E402
import technical as tech  # noqa: E402
from common.contract import Request  # noqa: E402
from common.sqlite_log import SqliteToolLog  # noqa: E402


def frame(closes, volume=2_000_000.0, end="2026-11-27"):
    idx = pd.bdate_range(end=end, periods=len(closes))
    return pd.DataFrame({"Close": np.asarray(closes, dtype=float), "Volume": volume}, index=idx)


def uptrend(n=400, seed=0):
    r = np.random.default_rng(seed).normal(0.001, 0.012, n)
    return list(100 * np.exp(np.cumsum(r)))


@pytest.fixture
def log(tmp_path):
    return SqliteToolLog(str(tmp_path / "t.db"))


@pytest.fixture
def universe_file(tmp_path):
    u = {"benchmark": "SPY", "as_of": "2026-12-02", "large": ["AAPL", "MSFT"], "mid": ["CROX"], "small": ["GT"],
         "market_cap": {"AAPL": 5.108e12, "MSFT": 3.5e12, "CROX": 7.54e9, "GT": 9.6e8},
         "dollar_volume_63d": {"AAPL": 1.5e10, "MSFT": 1.2e10, "CROX": 1.6e8, "GT": 4.5e7}}
    path = tmp_path / "universe.json"
    path.write_text(json.dumps(u))
    return path


def test_the_snapshot_logs_both_sub_analysts_with_the_three_reversal_reads(log):
    f = tech.technical(Request("How is the trend?", "s1", ["TEST"]), log, prices=frame(uptrend()))
    out = log.for_run("s1")[0]["output"]
    mom, rev = out["momentum_analyst"], out["reversion_analyst"]
    assert set(rev["sub_signals"]) == {"rev_3d", "rev_5d", "rev_1m"} and out["ret_3d"] is not None
    assert set(mom["sub_signals"]) == {"trend", "ret_6m", "ret_12_1", "near_high", "macd"}
    assert out["momentum_score"] == mom["score"] and out["reversion_score"] == rev["score"]
    assert out["weights"] == {"momentum": 1.0, "reversion": 0.0} or out["weights"]["momentum"] >= 0
    assert "momentum read is" in f.summary and "mean-reversion read" in f.summary


def test_weights_come_from_the_file_only_where_a_fit_was_adopted(tmp_path):
    path = tmp_path / "w.json"
    path.write_text(json.dumps({"horizons": {
        "short": {"adopted": True, "weights": {"momentum": 0.7, "reversion": 0.3}},
        "medium": {"adopted": False, "weights": {"momentum": -0.8, "reversion": 0.2}}}}))
    w = tech.load_weights(path)
    assert w["short"] == (0.7, 0.3) and w["medium"] == (1.0, 0.0) and w["long"] == (1.0, 0.0)
    path.write_text("not json")
    assert tech.load_weights(path) == tech.DEFAULT_WEIGHTS
    assert tech.load_weights(tmp_path / "missing.json") == tech.DEFAULT_WEIGHTS


def test_the_committed_weights_file_matches_what_the_analyst_uses():
    w = json.loads(tech.WEIGHTS_FILE.read_text())
    for h, e in w["horizons"].items():
        want = (e["weights"]["momentum"], e["weights"]["reversion"]) if e["adopted"] else tech.DEFAULT_WEIGHTS[h]
        assert tech.HORIZON_WEIGHTS[h] == pytest.approx(want), h


def test_an_adopted_weighting_changes_the_blend_and_is_stated_in_the_summary(log, monkeypatch):
    monkeypatch.setattr(tech, "HORIZON_WEIGHTS", {**tech.DEFAULT_WEIGHTS, "short": (0.6, 0.4)})
    f = tech.technical(Request("Trend?", "s2", ["TEST"], horizon="short"), log, prices=frame(uptrend()))
    out = log.for_run("s2")[0]["output"]
    assert out["weights"] == {"momentum": 0.6, "reversion": 0.4}
    assert "weighs them 0.60 and 0.40" in f.summary
    assert fc.check(f.summary, log.for_run("s2"), run_id="s2").dropped == []


def test_cap_liquidity_and_spy_sentences_are_logged_and_pass_the_fact_checker(log, monkeypatch, universe_file):
    monkeypatch.setattr(tech, "UNIVERSE_FILE", universe_file)
    stock, spy = frame(uptrend(400, 1), volume=1_000_000.0), frame(uptrend(400, 2))
    f = tech.technical(Request("Should I buy CROX?", "s3", ["CROX"]), log, prices=stock, benchmark=spy)
    out = log.for_run("s3")[0]["output"]
    assert out["cap_segment"] == "mid" and out["market_cap"] == 7.54e9
    assert 0 <= out["liquidity_pct"] <= 1 and out["avg_dollar_volume_63d"] > 0
    assert out["ret_1y"] == pytest.approx(tech.full_year_return(stock["Close"]), abs=1e-4)
    assert out["spy_ret_1y"] == pytest.approx(tech.full_year_return(spy["Close"]), abs=1e-4)
    for phrase in ("mid-cap stock, about $7.54 billion", "of the other stocks in our list", "for the S&P 500 (SPY)"):
        assert phrase in f.summary, phrase
    res = fc.check(f.summary, log.for_run("s3"), run_id="s3")
    assert res.dropped == [], res.report()


def test_a_past_year_question_states_spy_over_the_same_year(log, monkeypatch, universe_file):
    monkeypatch.setattr(tech, "UNIVERSE_FILE", universe_file)
    f = tech.technical(Request("What is the trend for AAPL over the past year?", "s4", ["AAPL"]), log,
                       prices=frame(uptrend(400, 3)), benchmark=frame(uptrend(400, 4)))
    assert "The S&P 500 (SPY) returned" in f.summary and "over the same year" in f.summary
    assert fc.check(f.summary, log.for_run("s4"), run_id="s4").dropped == []


def test_context_is_left_out_quietly_when_it_cannot_be_had(log, monkeypatch, tmp_path):
    monkeypatch.setattr(tech, "UNIVERSE_FILE", tmp_path / "missing.json")
    f = tech.technical(Request("Trend?", "s5", ["ZZZ"]), log, prices=frame(uptrend()))
    out = log.for_run("s5")[0]["output"]
    assert not {"cap_segment", "liquidity_pct", "ret_1y", "spy_ret_1y"} & set(out)
    assert "S&P 500" not in f.summary and "our list" not in f.summary
    short_spy = frame(uptrend(100))                                       # under a year of benchmark history
    assert "spy_ret_1y" not in tech.market_context(frame(uptrend()), "ZZZ", short_spy)
    assert tech.market_context(frame(uptrend()), "7203.T", frame(uptrend())) == {}   # no yen-vs-dollar comparison


def test_the_live_path_survives_a_failed_benchmark_pull(log, monkeypatch):
    from datalayer import prices as dp
    stock = frame(uptrend())

    def fake(ticker, period="1y", log=None, cache_dir=None):
        if ticker == "SPY":
            raise dp.DataUnavailable("no SPY today")
        if log is not None:
            log.record("get_prices", {"ticker": ticker}, {"ticker": ticker}, run_id="s6")
        return stock
    monkeypatch.setattr(dp, "get_prices", fake)
    f = tech.technical(Request("Trend?", "s6", ["TEST"]), log)
    assert f.stance in ("bullish", "neutral", "bearish") and "S&P 500" not in f.summary
    assert [r["tool"] for r in log.for_run("s6")] == ["get_prices", "technical_snapshot"]   # the SPY pull is not logged


def test_percentages_are_rounded_the_way_the_fact_checker_rounds():
    assert tech._pct(0.0125) == "1.3%" and tech._pct(-0.0125) == "-1.3%" and tech._pct(0.0) == "0.0%"
    rows = [{"id": 1, "run_id": "r", "tool": "t", "output": {"ret_5d": 0.0125}, "status": "ok"}]
    assert fc.check(f"It returned {tech._pct(0.0125)} over five days.", rows, run_id="r").dropped == []
    assert tech._money(5.108e12) == "$5.11 trillion" and tech._money(4.5e7) == "$45.00 million"
