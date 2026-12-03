"""Risk manager step 1: weights and concentration from saved holdings and prices.

Prices are faked at datalayer.prices._download, so get_prices still runs and logs
exactly as it does live; holdings go through the real import_holdings into a
temporary database. No network.
"""
import random

import numpy as np
import pandas as pd
import pytest

import factcheck
import lead_graph
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog, use_run
from datalayer import prices
from datalayer.holdings import import_holdings
from risk_manager import WEIGHT_LIMIT, portfolio_weights, risk_manager
from specialists import STUBS

DAYS = pd.bdate_range("2026-10-01", periods=30)


@pytest.fixture
def log(tmp_path):
    use_run("r1")      # the data layer logs under the current run, as the graph sets it before each specialist
    return SqliteToolLog(str(tmp_path / "t.db"))


@pytest.fixture
def fake_prices(monkeypatch):
    """fake_prices({"AAPL": 200.0, ...}): each ticker's last close; a ticker not listed returns no data."""
    def install(last: dict[str, float]):
        def download(ticker, period, cache_dir):
            if ticker not in last:
                return pd.DataFrame()
            return pd.DataFrame({"Close": [last[ticker] * 0.9] * (len(DAYS) - 1) + [last[ticker]]}, index=DAYS)
        monkeypatch.setattr(prices, "_download", download)
    return install


def save(log, tmp_path, rows: dict[str, float], portfolio="demo"):
    path = tmp_path / f"{portfolio}.csv"
    path.write_text("ticker,shares\n" + "".join(f"{t},{s}\n" for t, s in rows.items()))
    import_holdings(str(path), portfolio, log)


def req(question="How risky is my portfolio?", portfolio="demo"):
    return Request(question=question, run_id="r1", portfolio=portfolio)


def clean(summary, log):
    """Run the fact checker on a summary against this run's log; return what it dropped."""
    return [c.text for c in factcheck.check(summary, log.for_run("r1"), "r1").dropped]


# ---- portfolio_weights: the arithmetic, no data pull ----

def test_weights_are_value_over_total_and_sorted_largest_first():
    out = portfolio_weights([{"ticker": "VTI", "shares": 10}, {"ticker": "AAPL", "shares": 60},
                             {"ticker": "TSM", "shares": 30}],
                            {"AAPL": 100.0, "TSM": 100.0, "VTI": 100.0})
    assert out["portfolio_value"] == 10000.0
    assert [(p["ticker"], p["value"], p["weight"]) for p in out["positions"]] == [
        ("AAPL", 6000.0, 0.6), ("TSM", 3000.0, 0.3), ("VTI", 1000.0, 0.1)]
    assert out["max_ticker"] == "AAPL" and out["max_weight"] == 0.6
    assert out["hhi"] == pytest.approx(0.46) and out["effective_holdings"] == pytest.approx(1 / 0.46, abs=1e-6)


def test_limit_is_strict_a_holding_at_exactly_10_percent_is_not_a_breach():
    out = portfolio_weights([{"ticker": "AAPL", "shares": 60}, {"ticker": "TSM", "shares": 30},
                             {"ticker": "VTI", "shares": 10}], {"AAPL": 1.0, "TSM": 1.0, "VTI": 1.0})
    assert out["weight_limit"] == WEIGHT_LIMIT == 0.10
    assert out["breaches"] == ["AAPL", "TSM"]


def test_weights_sum_to_one_and_unpriced_holdings_are_left_out():
    out = portfolio_weights([{"ticker": t, "shares": s} for t, s in [("A", 7), ("B", 13), ("C", 3), ("X", 5)]],
                            {"A": 101.37, "B": 12.5, "C": 999.99})
    assert {p["ticker"] for p in out["positions"]} == {"A", "B", "C"}
    assert sum(p["weight"] for p in out["positions"]) == pytest.approx(1.0, abs=1e-5)


def test_weights_need_at_least_one_price():
    with pytest.raises(ValueError):
        portfolio_weights([{"ticker": "AAPL", "shares": 1}], {})


# ---- risk_manager: holdings from the data layer, prices through get_prices ----

def test_concentrated_portfolio_breaches_the_limit_and_every_number_is_traceable(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "TSM": 50, "VTI": 30})
    fake_prices({"AAPL": 270.0, "TSM": 180.0, "VTI": 110.0})     # values 27000, 9000, 3300 of 39300
    f = risk_manager(req(), log)

    assert f.agent == "risk" and f.stance == "bearish" and f.confidence == 0.9
    assert f.risk_flags == ["single_stock_limit"]
    rows = [e for e in log.for_run("r1") if e["tool"] != "import_holdings"]   # the test's own setup row
    assert [e["tool"] for e in rows] == ["get_prices", "price_return"] * 3 + ["get_prices", "portfolio_weights"]   # the extra pull is SPY
    w = rows[-1]
    assert f.evidence == [w["id"]] and w["derived"] and w["source"] == "agent"
    assert w["output"]["portfolio_value"] == 39300.0
    assert {p["ticker"]: p["weight"] for p in w["output"]["positions"]} == {
        "AAPL": 0.687023, "TSM": 0.229008, "VTI": 0.083969}
    assert w["output"]["breaches"] == ["AAPL", "TSM"] and w["output"]["missing"] == []

    assert "$39,300.00" in f.summary
    assert "AAPL is 68.70%, TSM is 22.90%, VTI is 8.40%" in f.summary
    assert "AAPL and TSM are each over the 10% single-stock limit" in f.summary
    assert "10%" in f.would_change
    assert clean(f.summary, log) == [] and clean(f.would_change, log) == []


def test_a_diversified_portfolio_is_neutral_with_no_flag(log, tmp_path, fake_prices):
    tickers = [f"T{i}" for i in range(10)]
    save(log, tmp_path, {t: 10 for t in tickers})
    fake_prices({t: 50.0 for t in tickers})                     # ten holdings at 10% each
    f = risk_manager(req(), log)
    assert f.stance == "neutral" and f.risk_flags == []
    assert "No holding is over the 10% single-stock limit." in f.summary
    assert clean(f.summary, log) == []


def test_historical_risk_uses_overlapping_closes_and_logs_var(log, tmp_path, monkeypatch):
    save(log, tmp_path, {"AAPL": 1, "VTI": 1})
    days = DAYS[:4]
    closes = {"AAPL": [100, 90, 99, None], "VTI": [100, 90, 99, 100]}
    monkeypatch.setattr(prices, "_download",
                        lambda ticker, period, cache_dir: pd.DataFrame({"Close": closes[ticker]}, index=days))

    finding = risk_manager(req("How much could I lose in a day?"), log)
    out = log.for_run("r1")[-1]["output"]
    assert out["n_daily_returns"] == 2
    assert out["history_end"] == days[2].date().isoformat()
    assert out["volatility"] == pytest.approx((0.02 * 252) ** 0.5)
    assert out["max_drawdown"] == pytest.approx(0.10)
    assert out["var_95"] == pytest.approx(0.09)
    assert out["var_95_usd"] == pytest.approx(17.91)
    assert "$17.91" in finding.summary
    assert clean(finding.summary, log) == []


def test_a_single_holding_is_the_whole_portfolio(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 3})
    fake_prices({"AAPL": 250.0})
    f = risk_manager(req(), log)
    assert f.risk_flags == ["single_stock_limit"]
    assert "AAPL is the only priced holding." in f.summary and "AAPL is over the 10%" in f.summary
    assert clean(f.summary, log) == []


def test_missing_price_is_named_and_left_out_and_lowers_confidence(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "TSM": 50, "VTI": 30})
    fake_prices({"AAPL": 200.0, "VTI": 100.0})                  # TSM returns no data
    f = risk_manager(req(), log)

    assert f.confidence == 0.6
    out = log.for_run("r1")[-1]["output"]
    assert out["missing"] == ["TSM"]
    assert {p["ticker"] for p in out["positions"]} == {"AAPL", "VTI"}
    assert out["portfolio_value"] == 23000.0
    assert "I could not get prices for TSM, so the weights cover the other holdings only." in f.summary
    errors = [e for e in log.for_run("r1") if e["status"] == "error"]
    assert [(e["tool"], e["args"]["ticker"]) for e in errors] == [("get_prices", "TSM")]
    assert clean(f.summary, log) == []


def test_no_prices_at_all_gives_a_neutral_finding_with_no_numbers(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "TSM": 50})
    fake_prices({})
    f = risk_manager(req(), log)
    assert f.stance == "neutral" and f.risk_flags == [] and f.evidence == [] and f.confidence == 0.1
    assert "could not get prices for any holding" in f.summary
    assert factcheck.extract_claims(f.summary) == []
    assert "portfolio_weights" not in [e["tool"] for e in log.for_run("r1")]


def test_no_saved_holdings_gives_a_neutral_finding_and_fetches_nothing(log, fake_prices):
    fake_prices({"AAPL": 200.0})
    f = risk_manager(req(portfolio="nobody"), log)
    assert f.stance == "neutral" and f.risk_flags == [] and f.evidence == []
    assert f.summary == "I have no holdings saved for portfolio nobody, so I cannot assess its risk."
    assert log.for_run("r1") == []


def test_no_portfolio_named_falls_back_to_demo(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 1, "VTI": 1}, portfolio="demo")
    fake_prices({"AAPL": 200.0, "VTI": 100.0})
    risk_manager(req(portfolio=None), log)
    assert log.for_run("r1")[-1]["args"]["portfolio"] == "demo"


def test_rendered_percentages_always_match_the_logged_weights(log, tmp_path, fake_prices):
    """Many awkward share counts and prices: the fact checker never drops a risk number."""
    rng = random.Random(7)
    for k in range(40):
        tickers = [f"Z{k}{i}" for i in range(rng.randint(2, 8))]
        save(log, tmp_path, {t: rng.randint(1, 900) for t in tickers}, portfolio=f"p{k}")
        fake_prices({t: round(rng.uniform(1, 1500), 2) for t in tickers})
        rid = f"k{k}"
        use_run(rid)         # one run per portfolio: a run has a tool-call budget, and rows from another portfolio must not verify this one
        f = risk_manager(Request(question="How risky is my portfolio?", run_id=rid, portfolio=f"p{k}"), log)
        assert [c.text for c in factcheck.check(f.summary, log.for_run(rid), rid).dropped] == [], f.summary


# ---- through the lead analyst graph ----

def test_risk_manager_runs_through_the_graph_and_passes_the_fact_check(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "TSM": 50, "VTI": 30})
    fake_prices({"AAPL": 270.0, "TSM": 180.0, "VTI": 110.0})
    r = lead_graph.run("How risky is my portfolio?", portfolio="demo", log=log, use_llm=False,
                       graph=lead_graph.build_graph({"risk": risk_manager}))
    assert r["plan"] == ["risk"] and r["dropped"] == []
    assert {e["run_id"] for e in r["log"]} == {r["request"].run_id}
    # alone, the breach is bearish but no rule is needed: rule 1 only fires when another agent disagrees
    assert r["resolution"]["stance"] == "bearish" and r["resolution"]["rule"] is None
    assert "AAPL is 68.70%" in r["answer"]
    assert "AAPL and TSM are each over the 10% single-stock limit" in r["answer"]
    assert [e["tool"] for e in r["log"]] == ["get_prices", "price_return"] * 3 + ["get_prices", "portfolio_weights"]   # the extra pull is SPY


def test_a_real_breach_overrides_a_bullish_specialist(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "VTI": 10})
    fake_prices({"AAPL": 270.0, "VTI": 110.0})
    graph = lead_graph.build_graph({"risk": risk_manager, "technical": STUBS["technical"]})
    r = lead_graph.run("Is the AAPL trend strong, and how risky is my portfolio?", portfolio="demo",
                       log=log, use_llm=False, graph=graph)
    assert sorted(r["plan"]) == ["risk", "technical"]
    assert r["resolution"]["rule"] == 1 and r["resolution"]["stance"] == "bearish"
    assert "risk manager's objection stands" in r["answer"]
    assert r["dropped"] == []


def test_q42_uses_post_purchase_apple_weight_for_the_risk_override(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 100})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})

    def bullish_value(req, log):
        return Finding(agent="value", stance="bullish", confidence=0.9, summary="Apple looks reasonably valued.")

    graph = lead_graph.build_graph({"risk": risk_manager, "value": bullish_value})
    result = lead_graph.run(
        "Apple looks reasonably valued. Should I add 100 more shares to my portfolio?",
        portfolio="demo", log=log, use_llm=False, graph=graph,
    )
    risk = next(row["output"] for row in result["log"] if row["tool"] == "portfolio_weights")
    assert risk["breaches"] == ["VTI"]
    apple = next(p for p in risk["post_trade"]["positions"] if p["ticker"] == "AAPL")
    assert apple["shares"] == 110
    assert apple["weight"] == pytest.approx(110 / 210, abs=1e-6)
    assert result["dropped"] == []
    assert result["resolution"]["rule"] == 1
    assert "AAPL would be 52.38%" in result["answer"]
    from datalayer.holdings import get_holdings
    assert {h["ticker"]: h["shares"] for h in get_holdings("demo", log)}["AAPL"] == 10


def test_the_return_is_stated_next_to_spys_and_both_are_logged(log, tmp_path, fake_prices, monkeypatch):
    save(log, tmp_path, {"AAPL": 10, "VTI": 10})
    series = {"AAPL": [100.0] * 29 + [110.0], "VTI": [100.0] * 29 + [130.0], "SPY": [50.0] * 29 + [55.0]}
    monkeypatch.setattr(prices, "_download", lambda t, period, cache_dir: pd.DataFrame({"Close": series[t]}, index=DAYS))
    f = risk_manager(req(), log)
    out = log.for_run("r1")[-1]["output"]
    assert out["portfolio_return"] == pytest.approx(0.2) and out["spy_return"] == pytest.approx(0.1)
    assert out["return_start"] == DAYS[0].date().isoformat() and out["return_end"] == DAYS[-1].date().isoformat()
    assert "your current holdings returned 20.00%, against 10.00% for SPY" in f.summary
    assert clean(f.summary, log) == []


def test_without_spy_prices_the_return_sentence_is_left_out_and_the_answer_stands(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 10})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})        # the fake returns no data for SPY
    f = risk_manager(req(), log)
    out = log.for_run("r1")[-1]["output"]
    assert "spy_return" not in out and "SPY" not in f.summary and "Value at Risk" in f.summary
    assert clean(f.summary, log) == []


def test_a_what_if_purchase_states_its_trading_cost_and_the_sentence_survives_the_fact_check(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 100})
    fake_prices({"AAPL": 200.0, "VTI": 100.0})
    f = risk_manager(req("What if I add 100 more shares of Apple?"), log)
    post = log.for_run("r1")[-1]["output"]["post_trade"]
    assert post["trade_value"] == 20000.0 and post["trade_cost_usd"] == 20.0 and post["trade_cost_fraction"] == 0.001
    assert "Buying them is about $20,000.00; at an assumed trading cost of 0.10% that costs about $20.00." in f.summary
    assert clean(f.summary, log) == []


def test_a_plain_risk_question_logs_no_trade_cost(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 100})
    fake_prices({"AAPL": 200.0, "VTI": 100.0})
    f = risk_manager(req(), log)
    assert "post_trade" not in log.for_run("r1")[-1]["output"] and "trading cost" not in f.summary


def test_apple_purchase_keeps_other_projected_breaches(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 1, "VTI": 100})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})
    finding = risk_manager(req("Should I add 2 more shares of AAPL?"), log)
    assert finding.risk_flags == ["single_stock_limit"]
    assert finding.stance == "bearish"
    assert "AAPL would be" in finding.summary and "at or below" in finding.summary
    assert "Trimming VTI" in finding.would_change


def test_mock_mode_still_uses_the_fixed_number_stub():
    from specialists import risk_stub
    assert STUBS["risk"] is risk_stub


# ---- what-if purchases of any ticker ----

def test_parse_trade_reads_shares_percent_and_dollars():
    from risk_manager import parse_trade
    assert parse_trade("What if I buy 50 shares of Tesla?", ["TSLA"]) == {"ticker": "TSLA", "kind": "shares", "amount": 50.0}
    assert parse_trade("Should I put another 10% of my portfolio into Nvidia?", ["NVDA"]) == \
        {"ticker": "NVDA", "kind": "percent", "amount": pytest.approx(0.1)}
    assert parse_trade("Should I invest $5,000 in MSFT?", ["MSFT"]) == {"ticker": "MSFT", "kind": "dollars", "amount": 5000.0}
    assert parse_trade("Should I invest $2k in MSFT?", ["MSFT"])["amount"] == 2000.0


def test_parse_trade_needs_exactly_one_ticker_and_a_plain_amount():
    from risk_manager import parse_trade
    assert parse_trade("Should I buy 10 shares of AAPL or MSFT?", ["AAPL", "MSFT"]) is None
    assert parse_trade("How risky is my portfolio?", []) is None
    assert parse_trade("Is Tesla up 10% this month?", ["TSLA"]) is None


def test_a_percent_purchase_of_a_new_stock_gives_both_the_new_cash_and_the_reallocated_weight(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 100})
    fake_prices({"AAPL": 100.0, "VTI": 100.0, "NVDA": 200.0})
    f = risk_manager(Request(question="Should I put another 10% of my portfolio into Nvidia?", run_id="r1",
                             portfolio="demo", tickers=["NVDA"]), log)
    post = log.for_run("r1")[-1]["output"]["post_trade"]
    assert post["ticker"] == "NVDA" and post["trade_value"] == pytest.approx(1100.0)
    nvda = next(p for p in post["positions"] if p["ticker"] == "NVDA")
    assert nvda["weight"] == pytest.approx(0.1 / 1.1, abs=1e-6) and post["reallocated_weight"] == pytest.approx(0.1)
    assert "NVDA would be 9.09% of the portfolio" in f.summary and "NVDA would be 10.00%" in f.summary
    assert clean(f.summary, log) == []


def test_a_dollar_purchase_of_a_held_stock_adds_to_its_position(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 10})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})
    f = risk_manager(Request(question="Should I invest $1,000 in AAPL?", run_id="r1", portfolio="demo",
                             tickers=["AAPL"]), log)
    post = log.for_run("r1")[-1]["output"]["post_trade"]
    assert post["added_shares"] == 10 and post["trade_value"] == 1000.0
    assert next(p for p in post["positions"] if p["ticker"] == "AAPL")["weight"] == pytest.approx(2000 / 3000, abs=1e-6)
    assert clean(f.summary, log) == []


def test_a_purchase_of_a_stock_without_prices_says_so_and_flags_nothing(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 10})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})        # no NVDA prices
    f = risk_manager(Request(question="Should I buy 5 shares of Nvidia?", run_id="r1", portfolio="demo",
                             tickers=["NVDA"]), log)
    assert "I need prices for NVDA" in f.summary and f.risk_flags == []


def test_risk_contributions_add_to_one_and_match_the_volatility_by_hand():
    from risk_manager import risk_contributions
    rng = np.random.default_rng(0)
    r = pd.DataFrame({"A": rng.normal(0, 0.02, 250), "B": rng.normal(0, 0.01, 250)})
    w = pd.Series({"B": 0.5, "A": 0.5})
    rc = risk_contributions(r, w)
    cov = r.cov().to_numpy()
    wv = np.array([0.5, 0.5])
    by_hand = wv * (cov @ wv) / (wv @ cov @ wv)
    assert list(rc) == ["A", "B"]                                      # the more volatile stock first
    assert rc["A"] == pytest.approx(by_hand[0], abs=1e-6) and sum(rc.values()) == pytest.approx(1, abs=1e-5)
    assert np.sqrt(wv @ cov @ wv * 252) == pytest.approx((r @ wv).std() * np.sqrt(252))   # same volatility as reported


def test_a_hedge_gets_a_negative_share_and_one_holding_gets_none():
    from risk_manager import risk_contributions
    x = np.random.default_rng(1).normal(0, 0.01, 250)
    r = pd.DataFrame({"STOCK": x, "HEDGE": -0.5 * x + np.random.default_rng(2).normal(0, 0.001, 250)})
    rc = risk_contributions(r, pd.Series({"STOCK": 0.8, "HEDGE": 0.2}))
    assert rc["HEDGE"] < 0 < 1 < rc["STOCK"]
    assert risk_contributions(r[["STOCK"]], pd.Series({"STOCK": 1.0})) == {}


def test_the_volatility_breakdown_is_logged_stated_and_passes_the_fact_check(log, tmp_path, monkeypatch):
    save(log, tmp_path, {"AAPL": 2, "VTI": 1})
    rng = np.random.default_rng(4)
    paths = {"AAPL": 100 * np.cumprod(1 + rng.normal(0, 0.03, len(DAYS))),
             "VTI": 100 * np.cumprod(1 + rng.normal(0, 0.01, len(DAYS)))}
    monkeypatch.setattr(prices, "_download",
                        lambda ticker, period, cache_dir: pd.DataFrame({"Close": paths[ticker]}, index=DAYS))
    finding = risk_manager(req(), log)
    out = log.for_run("r1")[-1]["output"]
    rc = out["risk_contributions"]
    assert list(rc) == ["AAPL", "VTI"] and sum(rc.values()) == pytest.approx(1, abs=1e-5)
    aapl_weight = next(p["weight"] for p in out["positions"] if p["ticker"] == "AAPL")
    assert rc["AAPL"] > aapl_weight                                     # the volatile stock carries more risk than value
    assert f"AAPL is {aapl_weight * 100:.2f}% of the value" in finding.summary
    assert "Share of that volatility by holding: AAPL" in finding.summary
    assert clean(finding.summary, log) == []
