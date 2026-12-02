"""Efficient frontier: the maths on made-up returns, then the risk manager's answer. No network."""
import numpy as np
import pandas as pd
import pytest

import factcheck
from common.contract import Request
from common.sqlite_log import SqliteToolLog, use_run
from datalayer import prices
from datalayer.holdings import import_holdings
from frontier import efficient_frontier
from risk_manager import risk_manager

DAYS = pd.bdate_range("2026-01-01", periods=120)


def returns(seed=0):
    rng = np.random.default_rng(seed)
    base = rng.normal(0.0004, 0.01, len(DAYS))
    return pd.DataFrame({"A": base + rng.normal(0.0008, 0.004, len(DAYS)),     # higher return, more noise
                         "B": base * 0.5 + rng.normal(0.0002, 0.003, len(DAYS)),   # calm
                         "C": rng.normal(0.0001, 0.012, len(DAYS))}, index=DAYS)


def test_weights_are_long_only_and_sum_to_one():
    f = efficient_frontier(returns(), {"A": 0.5, "B": 0.3, "C": 0.2})
    for key in ("current", "min_variance", "max_sharpe"):
        w = f[key]["weights"]
        assert min(w.values()) >= 0 and sum(w.values()) == pytest.approx(1.0, abs=1e-5)


def test_min_variance_has_the_lowest_volatility_and_max_sharpe_the_highest_ratio():
    f = efficient_frontier(returns(), {"A": 0.5, "B": 0.3, "C": 0.2})
    assert f["min_variance"]["volatility"] <= min(c["volatility"] for c in f["frontier"]) + 1e-6
    assert f["max_sharpe"]["sharpe"] >= f["current"]["sharpe"] - 1e-6
    assert f["max_sharpe"]["sharpe"] >= f["min_variance"]["sharpe"] - 1e-6


def test_the_frontier_return_rises_with_volatility_and_beats_the_current_mix_at_its_risk():
    f = efficient_frontier(returns(), {"A": 0.2, "B": 0.2, "C": 0.6})
    vols = [c["volatility"] for c in f["frontier"]]
    assert vols == sorted(vols) or all(b >= a - 1e-6 for a, b in zip(vols, vols[1:]))
    assert f["return_at_current_risk"] >= f["current"]["return"] - 1e-6


def test_one_holding_or_too_little_history_gives_no_frontier():
    assert efficient_frontier(returns()[["A"]], {"A": 1.0}) == {}
    assert efficient_frontier(returns().iloc[:10], {"A": 0.5, "B": 0.3, "C": 0.2}) == {}


@pytest.fixture
def log(tmp_path):
    use_run("r1")
    return SqliteToolLog(str(tmp_path / "t.db"))


def test_the_risk_answer_gives_the_frontier_and_survives_the_fact_check(log, tmp_path, monkeypatch):
    path = tmp_path / "p.csv"
    path.write_text("ticker,shares\nAAPL,10\nVTI,10\nXOM,10\n")
    import_holdings(str(path), "demo", log)
    r = returns()
    closes = {t: 100 * (1 + r[c]).cumprod() for t, c in zip(["AAPL", "VTI", "XOM"], ["A", "B", "C"])}
    monkeypatch.setattr(prices, "_download", lambda t, period, cache_dir: pd.DataFrame({"Close": closes[t]}) if t in closes else pd.DataFrame())
    f = risk_manager(Request(question="Where is my portfolio on the efficient frontier?", run_id="r1", portfolio="demo"), log)
    out = log.for_run("r1")[-1]["output"]
    assert "frontier" in out and "best return per unit of risk" in f.summary
    assert [c.text for c in factcheck.check(f.summary, log.for_run("r1"), "r1").dropped] == []


def test_a_plain_risk_question_has_no_frontier(log, tmp_path, monkeypatch):
    path = tmp_path / "p.csv"
    path.write_text("ticker,shares\nAAPL,10\nVTI,10\n")
    import_holdings(str(path), "demo", log)
    monkeypatch.setattr(prices, "_download", lambda t, period, cache_dir: pd.DataFrame({"Close": 100 + np.arange(30.0)}, index=DAYS[:30]))
    risk_manager(Request(question="How risky is my portfolio?", run_id="r1", portfolio="demo"), log)
    assert "frontier" not in log.for_run("r1")[-1]["output"]
