import importlib.util, pathlib, sys

import numpy as np
import pandas as pd
import pytest

import technical as tech
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog

_p = pathlib.Path(__file__).parents[1] / "agents/fact-checker/factcheck.py"
_spec = importlib.util.spec_from_file_location("factcheck", _p)
fc = importlib.util.module_from_spec(_spec); sys.modules["factcheck"] = fc; _spec.loader.exec_module(fc)


def frame(closes) -> pd.DataFrame:
    idx = pd.bdate_range("2025-01-01", periods=len(closes))
    return pd.DataFrame({"Close": np.asarray(closes, dtype=float)}, index=idx)


def rising(n=300, start=100.0, step=0.5):
    return [start + step * i for i in range(n)]


@pytest.fixture
def log(tmp_path):
    return SqliteToolLog(str(tmp_path / "t.db"))


def req(horizon=None, run_id="r1"):
    return Request(question="How is the trend?", run_id=run_id, tickers=["TEST"], horizon=horizon)


def test_sma_and_returns_match_hand_computation():
    close = frame(range(1, 301))["Close"]
    assert tech.sma(close, 50) == pytest.approx(sum(range(251, 301)) / 50)
    assert tech.sma(close[:40], 50) is None
    assert tech.period_return(close, 5) == pytest.approx(300 / 295 - 1)
    assert tech.period_return(close[:5], 5) is None


def test_rsi_extremes():
    assert tech.rsi(frame(rising())["Close"]) == 100.0
    assert tech.rsi(frame([50.0] * 60)["Close"]) == 50.0
    assert tech.rsi(frame(rising()[::-1])["Close"]) == pytest.approx(0.0, abs=1e-9)
    assert tech.rsi(frame([1, 2, 3])["Close"]) is None


def test_steady_uptrend_is_bullish_on_a_long_horizon(log):
    f = tech.technical(req("long"), log, prices=frame(rising()))
    assert isinstance(f, Finding) and f.agent == "technical"
    assert f.stance == "bullish" and 0 < f.confidence <= 0.95


def test_steady_downtrend_is_bearish_on_a_long_horizon(log):
    f = tech.technical(req("long"), log, prices=frame(rising()[::-1]))
    assert f.stance == "bearish"


def test_a_sharp_spike_does_not_turn_the_stance_contrarian(log, monkeypatch):
    # long uptrend, then a sharp 5-day spike: the contrarian read says "stretched" but has no weight, so the stance
    # follows the trend at every horizon and the reversion score is still logged for the summary
    monkeypatch.setattr(tech, "HORIZON_WEIGHTS", dict(tech.DEFAULT_WEIGHTS))
    closes = rising(295) + [rising(295)[-1] * m for m in (1.02, 1.04, 1.06, 1.08, 1.10)]
    snap = tech.technical_snapshot(frame(closes), "TEST")
    scores = {h: tech.decide(snap, h) for h in ("short", "medium", "long", None)}
    assert len({v["score"] for v in scores.values()}) == 1
    assert scores["short"]["reversion_score"] < 0 < scores["short"]["momentum_score"]
    assert scores["short"]["score"] == scores["short"]["momentum_score"] and scores["short"]["stance"] == "bullish"
    assert tech.decide(snap, None)["horizon"] == "medium"


def test_flat_prices_are_neutral(log):
    assert tech.technical(req(), log, prices=frame([100.0] * 300)).stance == "neutral"


def test_logs_one_derived_row_and_cites_it(log):
    f = tech.technical(req("medium", run_id="run-a"), log, prices=frame(rising()))
    rows = log.for_run("run-a")
    assert len(rows) == 1 and f.evidence == [rows[0]["id"]]
    row = rows[0]
    assert row["tool"] == "technical_snapshot" and row["derived"] and row["status"] == "ok"
    assert row["output"]["ticker"] == "TEST" and row["output"]["stance"] == f.stance


def test_summary_survives_the_fact_checker(log):
    closes = list(np.linspace(100, 160, 300) + np.sin(np.arange(300) / 5) * 3)
    f = tech.technical(req("long", run_id="run-b"), log, prices=frame(closes))
    result = fc.check(f.summary, log.for_run("run-b"), run_id="run-b")
    assert result.dropped == [], result.report()
    assert result.clean_text == f.summary


def test_short_history_gives_a_low_confidence_neutral(log):
    f = tech.technical(req(), log, prices=frame(rising(30)))
    assert f.stance == "neutral" and f.confidence <= 0.1 and not f.evidence
    assert log.for_run("r1") == []


def test_missing_ticker_asks_for_one(log):
    f = tech.technical(Request(question="trend?", run_id="r1"), log, prices=frame(rising()))
    assert f.stance == "neutral" and "ticker" in f.summary


def test_data_failure_is_reported_not_raised(log, monkeypatch):
    from datalayer import prices as dp

    def boom(*a, **k):
        raise dp.DataUnavailable("no data")
    monkeypatch.setattr(dp, "get_prices", boom)
    f = tech.technical(req(), log)
    assert f.stance == "neutral" and "could not get price data" in f.summary


# --- "which of my stocks are in an uptrend?": the saved portfolio is read when no ticker is named

def test_a_question_about_my_stocks_reads_each_holding(monkeypatch, log):
    import datalayer.holdings as dh
    import datalayer.prices as dp
    monkeypatch.setattr(dh, "get_holdings", lambda name, log=None: [
        {"ticker": "UPP", "shares": 5}, {"ticker": "DWN", "shares": 50}, {"ticker": "NODATA", "shares": 1}])
    data = {"UPP": frame(rising()), "DWN": frame(rising(step=-0.25, start=200.0))}

    def fake(t, period, log):
        if t not in data:
            raise dp.DataUnavailable(t)
        return data[t]
    monkeypatch.setattr(dp, "get_prices", fake)
    f = tech.technical(Request("Which of my stocks are in an uptrend?", "r1", portfolio="p-abc"), log)
    assert f.stance == "neutral" and len(f.evidence) == 2
    assert "Uptrend: UPP at $" in f.summary and "Downtrend: DWN at $" in f.summary
    assert "No usable price history for NODATA" in f.summary and "p-abc" not in f.summary
    rows = [r for r in log.for_run("r1") if r["tool"] == "technical_snapshot"]
    assert {r["args"]["ticker"] for r in rows} == {"UPP", "DWN"}


def test_without_my_holdings_in_the_question_a_ticker_is_still_asked_for(log):
    f = tech.technical(Request("Which stocks are trending?", "r1", portfolio="p-abc"), log)
    assert "I need a ticker" in f.summary


def test_naming_several_stocks_reads_each_of_them(monkeypatch, log):
    import datalayer.prices as dp
    data = {"UPP": frame(rising()), "DWN": frame(rising(step=-0.25, start=200.0))}
    monkeypatch.setattr(dp, "get_prices", lambda t, period, log: data[t])
    f = tech.technical(Request("How are UPP and DWN trending?", "r9", tickers=["UPP", "DWN"]), log)
    assert "I read only" not in f.summary and f.stance == "neutral" and len(f.evidence) == 2
    assert "trend of UPP, DWN" in f.summary
    assert "Uptrend: UPP at $" in f.summary and "Downtrend: DWN at $" in f.summary


def test_more_than_five_named_stocks_names_the_ones_left_out(monkeypatch, log):
    import datalayer.prices as dp
    monkeypatch.setattr(dp, "get_prices", lambda t, period, log: frame(rising()))
    names = ["A", "B", "C", "D", "E", "F", "G"]
    f = tech.technical(Request("Trend of all of these?", "r10", tickers=names), log)
    assert len(f.evidence) == 5 and "I read at most five stocks at a time, so I left out F, G." in f.summary
