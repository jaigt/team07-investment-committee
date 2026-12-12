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
    assert f.summary == "I have no holdings saved for your portfolio, so I cannot assess its risk."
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


def test_a_purchase_under_the_limit_is_not_objected_to_for_another_holdings_breach(log, tmp_path, fake_prices):
    """Rule 1 is 'if a move breaks the user's limits'. VTI was over the limit before the AAPL purchase and the purchase
    keeps AAPL under it, so the breach is reported but raises no objection to this trade (was Q43 and Q48)."""
    save(log, tmp_path, {"AAPL": 1, "VTI": 100})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})
    finding = risk_manager(req("Should I add 2 more shares of AAPL?"), log)
    assert finding.risk_flags == [] and finding.stance == "neutral"
    assert "AAPL would be" in finding.summary and "at or below" in finding.summary
    assert "AAPL is not among the holdings over the limit" in finding.summary
    assert "VTI" in finding.summary                        # the existing breach is still reported
    assert finding.would_change == "AAPL growing past 10% of the portfolio."


def test_a_purchase_that_breaks_the_limit_is_objected_to(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 50, "VTI": 100})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})
    finding = risk_manager(req("Should I add 100 more shares of AAPL?"), log)
    assert finding.risk_flags == ["single_stock_limit"] and finding.stance == "bearish"


def test_a_question_about_an_unrelated_stock_is_judged_on_that_stock(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "VTI": 1})
    fake_prices({"AAPL": 100.0, "VTI": 100.0, "JPM": 100.0})
    finding = risk_manager(Request("Is JPM still a good buy?", "r1", tickers=["JPM"], portfolio="demo"), log)
    assert finding.risk_flags == [] and finding.stance == "neutral"
    assert "AAPL" in finding.summary                    # the breach is still reported


def test_a_whole_portfolio_question_counts_every_breach(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 100, "VTI": 1})
    fake_prices({"AAPL": 100.0, "VTI": 100.0})
    finding = risk_manager(req("How risky is my portfolio?"), log)
    assert finding.risk_flags == ["single_stock_limit"] and finding.stance == "bearish"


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


# ---- what-if sales, trims and swaps; risk before and after every trade ----

def test_parse_sale_reads_trims_sales_and_swaps():
    from risk_manager import parse_sale
    sale = lambda q, t=(): parse_sale(q, list(t))
    assert sale("What happens to my risk if I trim my Apple position by half?") == \
        {"side": "sell", "ticker": "AAPL", "buy": None, "kind": "fraction", "amount": 0.5}
    assert sale("What if I sell all my TSM and buy VTI with the proceeds?", ["TSM", "VTI"]) == \
        {"side": "sell", "ticker": "TSM", "buy": "VTI", "kind": "all", "amount": 1.0}
    assert sale("What if I sell 10 shares of AAPL?")["kind"] == "shares"
    assert sale("Sell $5,000 of Apple")["amount"] == 5000.0
    assert sale("What if I trim NVDA to 10% of my portfolio?") == \
        {"side": "sell", "ticker": "NVDA", "buy": None, "kind": "target", "amount": pytest.approx(0.1)}
    assert sale("What if I reduce my Apple position by 25%?")["amount"] == pytest.approx(0.25)
    assert sale("Swap my Tesla for Microsoft")[("ticker")] == "TSLA" and sale("Swap my Tesla for Microsoft")["buy"] == "MSFT"
    assert sale("sell my Nvidia and put the money into VTI")["buy"] == "VTI"


def test_parse_sale_leaves_unclear_trades_to_the_plain_answer():
    from risk_manager import parse_sale
    for q in ("What if I trim Apple?",                      # no amount
              "Buy 10 shares of AAPL and sell TSM",          # a purchase named first
              "Sell TSM and buy 10 shares of VTI",           # the purchase has its own amount
              "Sell AAPL and MSFT",                          # two stocks sold
              "Is the Fed going to cut rates?", "How risky is my portfolio?"):
        assert parse_sale(q, []) is None, q
    assert parse_sale("If I add 50 shares of NVDA, does my portfolio get riskier?", []) is None


SNAPSHOT_DAYS = pd.bdate_range("2025-11-21", "2026-11-20")


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    """A small answer-key snapshot (holdings and closes) and the same closes served to the risk manager."""
    import json
    rng = np.random.default_rng(11)
    n = len(SNAPSHOT_DAYS)
    vol = {"AAPL": 0.02, "TSM": 0.025, "VTI": 0.01, "NVDA": 0.03}
    closes = {t: pd.Series(100 * np.cumprod(1 + rng.normal(0.0004, v, n)), index=SNAPSHOT_DAYS, name="Close")
              for t, v in vol.items()}
    closes["NVDA"] = closes["NVDA"].iloc[60:] * 1.5           # a shorter history: post-trade dates differ for Q30
    root = tmp_path / "snap"
    root.mkdir()
    holdings = {"AAPL": 30.0, "TSM": 25.0, "VTI": 40.0}      # floats, as the data layer saves them
    (root / "holdings_demo.json").write_text(json.dumps([{"ticker": t, "shares": s} for t, s in holdings.items()]))
    (root / "peer_groups.json").write_text(json.dumps({"groups": {}}))
    for t, c in closes.items():
        c.rename_axis("Date").to_frame().to_csv(root / f"price_{t}.csv")
    monkeypatch.setattr(prices, "_download",
                        lambda ticker, period, cache_dir: closes[ticker].to_frame() if ticker in closes else pd.DataFrame())
    return root, holdings


def answer_key_numbers(root, qid):
    import csv
    from evaluation import answer_key
    with open("evaluation/queries/questions.csv", newline="", encoding="utf-8") as f:
        row = next(r for r in csv.DictReader(f) if r["id"] == qid)
    return row["question"], {k: v["value"] for k, v in answer_key.build(root, [row], "2026-11-21")[qid]["numbers"].items()}


@pytest.mark.parametrize("qid", ["Q24", "Q25", "Q30"])
def test_what_if_risk_before_and_after_matches_the_answer_key(qid, snapshot, log, tmp_path):
    root, holdings = snapshot
    question, key = answer_key_numbers(root, qid)
    save(log, tmp_path, holdings)
    finding = risk_manager(Request(question=question, run_id="r1", portfolio="demo"), log)
    out = log.for_run("r1")[-1]["output"]
    post = out["post_trade"]["risk"]
    assert set(key) == {"volatility", "max_drawdown", "post_trade_volatility", "post_trade_max_drawdown"}
    assert out["volatility"] == pytest.approx(key["volatility"], abs=1e-9)
    assert out["max_drawdown"] == pytest.approx(key["max_drawdown"], abs=1e-9)
    assert post["volatility"] == pytest.approx(key["post_trade_volatility"], abs=1e-9)
    assert post["max_drawdown"] == pytest.approx(key["post_trade_max_drawdown"], abs=1e-9)
    stated = f"from {float(key['volatility']) * 100:.2f}% before the trade to {key['post_trade_volatility'] * 100:.2f}%"
    assert stated in finding.summary
    assert clean(finding.summary, log) == []


def test_q24_trim_holds_the_proceeds_as_cash(snapshot, log, tmp_path):
    root, holdings = snapshot
    save(log, tmp_path, holdings)
    risk_manager(req("What happens to my risk if I trim my Apple position by half?"), log)
    out = log.for_run("r1")[-1]["output"]
    post, before = out["post_trade"], {p["ticker"]: p for p in out["positions"]}
    assert post["sold_shares"] == pytest.approx(15) and post["bought_ticker"] is None
    assert post["cash"] == pytest.approx(before["AAPL"]["value"] / 2, abs=0.01)
    assert post["portfolio_value"] == pytest.approx(out["portfolio_value"], abs=0.01)    # value moves to cash, not out
    aapl = next(p for p in post["positions"] if p["ticker"] == "AAPL")
    assert aapl["weight"] == pytest.approx(before["AAPL"]["weight"] / 2, abs=1e-6)


def test_q25_swap_moves_the_whole_tsm_value_into_vti(snapshot, log, tmp_path):
    root, holdings = snapshot
    save(log, tmp_path, holdings)
    f = risk_manager(req("What if I sell all my TSM and buy VTI with the proceeds?"), log)
    out = log.for_run("r1")[-1]["output"]
    post, before = out["post_trade"], {p["ticker"]: p for p in out["positions"]}
    assert {p["ticker"] for p in post["positions"]} == {"AAPL", "VTI"} and "cash" not in post
    assert post["bought_shares"] * before["VTI"]["last_close"] == pytest.approx(before["TSM"]["value"], rel=1e-3)
    assert "Selling all 25 TSM shares" in f.summary and "TSM would leave it" in f.summary
    assert "selling and buying costs about" in f.summary and "VTI and AAPL would each be over" in f.summary


def test_q30_purchase_states_whether_the_portfolio_gets_riskier(snapshot, log, tmp_path):
    root, holdings = snapshot
    save(log, tmp_path, holdings)
    f = risk_manager(req("If I add 50 shares of NVDA, does my portfolio get riskier?"), log)
    risk = log.for_run("r1")[-1]["output"]["post_trade"]["risk"]
    assert risk["history_start"] == SNAPSHOT_DAYS[60].date().isoformat()     # aligned on NVDA's shorter history
    assert "so by volatility the portfolio would be riskier" in f.summary or "less risky" in f.summary


def test_trimming_a_breach_to_the_limit_clears_the_risk_flag(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 50, "VTI": 50, "MSFT": 50, "KO": 50, "PG": 50, "JNJ": 50, "XOM": 50, "JPM": 50,
                         "WMT": 50, "NVDA": 200})
    fake_prices({t: 100.0 for t in ("AAPL", "VTI", "MSFT", "KO", "PG", "JNJ", "XOM", "JPM", "WMT", "NVDA")})
    plain = risk_manager(req("How risky is my portfolio?"), log)
    assert plain.risk_flags == ["single_stock_limit"]
    f = risk_manager(req("What if I trim NVDA to 10% of my portfolio?"), log)
    post = log.for_run("r1")[-1]["output"]["post_trade"]
    nvda = next(p for p in post["positions"] if p["ticker"] == "NVDA")
    assert nvda["weight"] == pytest.approx(0.10, abs=1e-6) and post["breaches"] == []
    assert f.risk_flags == [] and f.stance == "neutral"
    assert "No holding would be over the 10% single-stock limit." in f.summary
    assert clean(f.summary, log) == []


def test_selling_what_is_not_held_or_more_than_is_held(log, tmp_path, fake_prices):
    save(log, tmp_path, {"AAPL": 10, "VTI": 10})
    fake_prices({"AAPL": 100.0, "VTI": 100.0, "TSLA": 50.0})
    f = risk_manager(req("What if I sell all my Tesla?"), log)
    assert "holds no TSLA, so there is nothing to sell" in f.summary
    f = risk_manager(req("What if I sell 25 shares of AAPL?"), log)
    post = log.for_run("r1")[-1]["output"]["post_trade"]
    assert post["sold_shares"] == 10 and "You hold 10 AAPL shares" in f.summary
    assert "AAPL would leave it" in f.summary and clean(f.summary, log) == []


# ---- beta: only when the question asks, matching evaluation/answer_key.py ----

def _beta_setup(monkeypatch, log, tmp_path, factors_ok=True):
    from datalayer import factors
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2026-01-01", periods=60)
    mkt = pd.Series(rng.normal(0, 0.01, len(days)), index=days)
    ret = pd.Series(1.5 * mkt.values, index=days)
    close = (1 + ret).cumprod() * 100
    monkeypatch.setattr(prices, "_download", lambda t, p, c: pd.DataFrame({"Close": close}))
    frame = pd.DataFrame({"mkt_rf": mkt, "smb": 0.0, "hml": 0.0, "rf": 0.0})

    def get_factors(start=None, log=None, **kw):
        if not factors_ok:
            raise prices.DataUnavailable("no factors")
        log.record("get_factors", {"start": start}, {"n_days": len(frame), "latest_mkt_rf": 0.001},
                   source="ken_french", as_of_date="2026-03-20")
        return frame
    monkeypatch.setattr(factors, "get_factors", get_factors)
    save(log, tmp_path, {"AAPL": 10})


def test_beta_is_stated_when_asked_and_survives_the_fact_checker(log, tmp_path, monkeypatch):
    _beta_setup(monkeypatch, log, tmp_path)
    f = risk_manager(req("What is my portfolio's beta against the market?"), log)
    assert "beta against the market was 1.50" in f.summary
    assert clean(f.summary, log) == []
    out = [e for e in log.for_run("r1") if e["tool"] == "portfolio_weights"][0]["output"]
    assert out["beta"] == pytest.approx(1.5, abs=1e-4)


def test_beta_is_left_out_unless_asked(log, tmp_path, monkeypatch):
    _beta_setup(monkeypatch, log, tmp_path)
    f = risk_manager(req(), log)
    assert "beta" not in f.summary
    assert not [e for e in log.for_run("r1") if e["tool"] == "get_factors"]


def test_beta_says_so_when_factors_are_unavailable(log, tmp_path, monkeypatch):
    _beta_setup(monkeypatch, log, tmp_path, factors_ok=False)
    f = risk_manager(req("What is my beta?"), log)
    assert "I could not compute the portfolio's beta" in f.summary
    assert "Annualized volatility" in f.summary


def test_a_private_portfolio_id_never_appears_in_the_answer():
    import inspect
    import risk_manager as rm
    assert rm._owner("p-ffbe25028743d4bb548104f3a6288d2f") == "Your portfolio"
    assert rm._owner("demo") == "The demo portfolio"
    src = inspect.getsource(rm)
    assert "{portfolio} portfolio" not in src and "{out['portfolio']} portfolio" not in src


def _save_with_cost(log, tmp_path, text, portfolio="mine1"):
    path = tmp_path / f"{portfolio}.csv"
    path.write_text(text)
    import_holdings(str(path), portfolio, log)


def test_the_answer_quotes_the_users_own_position_in_the_stock_asked_about(log, tmp_path, fake_prices):
    _save_with_cost(log, tmp_path, "ticker,shares,cost_basis\nAMD,60,105\nKO,110,59\n")
    fake_prices({"AMD": 484.17, "KO": 94.93})
    f = risk_manager(Request("Should I sell AMD?", "r1", tickers=["AMD"], portfolio="mine1"), log)
    assert f.summary.startswith("Your portfolio of 2 holdings is worth")
    assert ("You hold 60 AMD shares worth $29,050.20 at $484.17" in f.summary
            and "you paid $105.00 a share ($6,300.00 in all), so the position shows a gain of $22,750.20" in f.summary)
    row = log.for_run("r1")[-1]["output"]
    pos = row["your_positions"][0]
    assert pos["gain_usd"] == 22750.2 and pos["cost_basis"] == 105.0 and row["n_holdings"] == 2
    import factcheck
    assert not factcheck.check(f.summary, log.for_run("r1"), "r1").dropped     # every quoted figure is in the log


def test_a_stock_not_held_and_a_holding_without_a_price_paid_are_said_plainly(log, tmp_path, fake_prices):
    _save_with_cost(log, tmp_path, "ticker,shares\nAMD,60\n")
    fake_prices({"AMD": 100.0, "NVDA": 100.0})
    f = risk_manager(Request("Should I sell AMD or NVDA?", "r1", tickers=["AMD", "NVDA"], portfolio="mine1"), log)
    assert "no purchase price is saved for it" in f.summary and "You hold no NVDA in this portfolio." in f.summary
