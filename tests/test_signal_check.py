import importlib, pathlib, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
sc = importlib.import_module("evaluation.signal_check")


def frame(closes):
    return pd.DataFrame({"Close": closes}, index=pd.bdate_range("2015-01-01", periods=len(closes)))


def steady_climb(n=900):
    return frame(100 * np.exp(np.linspace(0, 1.2, n)))


def test_the_analyst_sees_only_the_past_when_it_makes_each_call(monkeypatch):
    seen, real = [], sc.tech.technical_snapshot

    def spy(prices, ticker):
        seen.append(prices.index[-1])
        return real(prices, ticker)
    monkeypatch.setattr(sc.tech, "technical_snapshot", spy)
    df = steady_climb()
    rows = sc.scan(df, "TEST", step=10)
    assert seen == list(df.index[sc.hr.WARMUP: len(df) - 1: 10])
    for r in rows:   # the forward return starts at the test day's close and ends `days` later
        i = df.index.get_loc(pd.Timestamp(r["date"]))
        assert r["fwd_return"] == pytest.approx(df["Close"].iloc[i + sc.FORWARD[r["horizon"]]] / df["Close"].iloc[i] - 1)


def test_a_steady_uptrend_gets_bullish_calls_that_are_followed_by_gains():
    table = sc.summarize(sc.scan(steady_climb(), "TEST", step=5))
    bull = table[(table.horizon == "medium") & (table.stance == "bullish")].iloc[0]
    assert bull.days > 50 and bull.mean_return > 0 and bull.share_up == 1.0


def test_summary_compares_each_call_with_all_days():
    rows = [{"horizon": "short", "stance": s, "score": sc_, "fwd_return": r}
            for s, sc_, r in [("bullish", 0.5, 0.04), ("bullish", 0.4, 0.02), ("bearish", -0.5, -0.03), ("neutral", 0.0, 0.01)]]
    t = sc.summarize(rows)
    bull = t[t.stance == "bullish"].iloc[0]
    assert bull.mean_return == pytest.approx(0.03) and bull.all_days_mean == pytest.approx(0.01)
    assert bull.edge == pytest.approx(0.02) and bull.bull_minus_bear == pytest.approx(0.06)
    assert bull.rank_corr > 0.9


def test_cli_writes_the_report(tmp_path):
    csv = tmp_path / "TEST.csv"
    steady_climb().to_csv(csv)
    sc.main(["--csv", str(csv), "--out", str(tmp_path / "out"), "--step", "10"])
    assert "Does the analyst's trend and momentum view" in (tmp_path / "out" / "signal_check.md").read_text()
