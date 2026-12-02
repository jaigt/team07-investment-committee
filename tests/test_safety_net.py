"""Automatic guards, so a later change cannot quietly break what the manual evaluations established.

Two kinds. A recognition floor: planted patterns in realistic noise must still be named, and a flat chart must not
raise false alarms. And an offline version of the end-to-end run: the real technical analyst, the real router,
resolver and fact checker, fed synthetic prices instead of live ones, with the same automatic checks the live run uses.
The floors are deliberately below today's scores; they catch breakage, not small drift. They are not accuracy claims:
the measured accuracy on real-stock noise is in docs/technical-analyst-accuracy.md.
"""
import pathlib, sys

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "technical"))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import api  # noqa: E402
import technical as tech  # noqa: E402
from common.sqlite_log import SqliteToolLog  # noqa: E402
from evaluation import end_to_end as e2e  # noqa: E402
from evaluation import pattern_planted as pp  # noqa: E402


def texture_stock(seed, vol):
    r = np.random.default_rng(seed)
    n = 900
    close = 100 * np.cumprod(1 + r.normal(0.0004, vol, n))
    return pd.DataFrame({"Close": close, "High": close * (1 + abs(r.normal(0, 0.006, n))),
                         "Low": close * (1 - abs(r.normal(0, 0.006, n))), "Volume": 1e6},
                        index=pd.bdate_range(end="2026-11-27", periods=n))


@pytest.fixture(scope="module")
def recognition():
    universe = {f"S{i}": texture_stock(i, 0.012 + 0.003 * i) for i in range(4)}
    t = pp.summarize(pp.evaluate(universe, per_class=40, seed=3, noises=(0.5, 1.0)))
    return t[t["mode"] == "closes only"]


@pytest.mark.parametrize("noise,floor", [(0.5, 0.85), (1.0, 0.75)])
def test_planted_patterns_are_still_named_correctly(recognition, noise, floor):
    t = recognition[(recognition.noise == noise) & (recognition["class"] != "none")]
    assert len(t) == 4
    low = t[t.single_call_correct < floor]
    assert low.empty, f"recognition fell below {floor:.0%} at noise x{noise}:\n{low[['class', 'single_call_correct']]}"


def test_a_flat_chart_still_raises_almost_no_false_alarms(recognition):
    flat = recognition[recognition["class"] == "none"]
    assert (flat.anything_found <= 0.10).all()


# ---- offline end to end -------------------------------------------------------------------------------------------

def path(kind, n=1400):
    t = np.arange(n)
    wiggle = np.sin(t / 7) * 0.02 + np.sin(t / 31) * 0.04
    base = {"up": np.linspace(100, 260, n), "down": np.linspace(260, 110, n), "pullback": np.r_[np.linspace(100, 250, n - 40), np.linspace(250, 225, 40)],
            "chop": np.full(n, 150.0), "wild": np.full(n, 150.0)}[kind]
    amp = 3.0 if kind == "wild" else 1.0
    close = base * (1 + wiggle * amp)
    return pd.DataFrame({"Close": close, "High": close * 1.01, "Low": close * 0.99, "Volume": 1e6},
                        index=pd.bdate_range(end="2026-11-27", periods=n))


SHAPES = {"AAPL": "up", "NVDA": "down", "MSFT": "pullback", "KO": "chop", "TSLA": "wild"}
QUESTIONS = [
    ("Should I buy Apple?", None, "AAPL"), ("Should I buy AAPL for the long term?", "long", "AAPL"),
    ("Is NVDA overextended?", None, "NVDA"), ("When should I sell Tesla?", None, "TSLA"),
    ("Will MSFT go up tomorrow?", None, "MSFT"), ("How volatile is TSLA?", None, "TSLA"),
    ("Is KO cheap, and how is the trend?", None, "KO"), ("Compare AAPL and MSFT on trend", None, "AAPL"),
    ("What will the stock price of AAPL be next year?", None, "AAPL"), ("Tell me a joke", None, None),
    ("Is NVDA in a downtrend?", "short", "NVDA"), ("Should I sell AAPL?", None, "AAPL"),
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEFER_DATA", "mock")

    def real_technical(req, log):
        ticker = req.tickers[0] if req.tickers else None
        return tech.technical(req, log, prices=path(SHAPES.get(ticker, "chop")))

    monkeypatch.setattr(api, "STUBS", {**api.STUBS, "technical": real_technical})
    return TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "t.db"))))


def ask(client, q, horizon):
    body = {"question": q, **({"horizon": horizon} if horizon else {})}
    r = client.post("/ask", json=body)
    assert r.status_code == 200, (q, r.text)
    return r.json()


@pytest.mark.parametrize("q,horizon,_", QUESTIONS)
def test_every_answer_passes_the_same_automatic_checks_as_the_live_run(client, q, horizon, _):
    assert e2e.check(q, ask(client, q, horizon)) == []


def technical_of(body):
    return next(f for f in body["findings"] if f["agent"] == "technical")


def test_a_clear_downtrend_is_never_called_bullish_and_an_uptrend_never_bearish(client):
    assert technical_of(ask(client, "Is NVDA overextended?", None))["stance"] == "bearish"
    assert technical_of(ask(client, "Should I buy Apple?", None))["stance"] == "bullish"


def test_volatility_and_timing_questions_get_numbers_and_no_stance(client):
    vol = technical_of(ask(client, "How volatile is TSLA?", None))
    assert vol["stance"] == "neutral" and vol["confidence"] <= 0.3 and "typical one-month move" in vol["summary"]
    assert vol["summary"].startswith(tech.VOLATILITY_NOTE)
    timing = technical_of(ask(client, "When should I sell Tesla?", None))
    assert timing["stance"] == "neutral" and timing["summary"].startswith(tech.TIMING_NOTE)


def test_a_question_about_one_stock_is_not_answered_with_a_portfolio_message(client):
    body = ask(client, "How volatile is TSLA?", None)
    assert body["plan"] == ["technical"] and "holdings" not in body["answer"]
    sell = ask(client, "Should I sell AAPL?", None)
    assert "risk" not in sell["plan"] and "holdings" not in sell["answer"]


def test_the_second_of_two_tickers_is_acknowledged(client):
    assert "I read only AAPL" in technical_of(ask(client, "Compare AAPL and MSFT on trend", None))["summary"]


@pytest.mark.parametrize("question,expected", [
    ("How volatile is TSLA?", True), ("How risky is AAPL?", True), ("How much does NVDA swing in a month?", True),
    ("Should I buy TSLA given its volatility?", False), ("What is the trend and volatility of AAPL?", False),
    ("Is TSLA risky to buy?", False), ("When should I sell TSLA, it is so volatile?", False)])
def test_volatility_questions_are_told_apart_from_direction_questions(question, expected):
    assert tech.is_volatility_question(question) is expected
