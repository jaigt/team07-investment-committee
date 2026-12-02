"""The briefer on live data. The data layer is replaced by fakes, so no network is used."""
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from types import SimpleNamespace

import pandas as pd
import pytest

import briefer
import factcheck
import live_market
from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable
from interface import Request, brief

DAYS = ["2026-11-13", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19"]
CLOSES = {"AAPL": [226.114, 227.0, 225.4, 227.35, 228.449],
          "MSFT": [441.2, 440.1, 443.8, 446.0, 449.6],
          "SPY": [598.1, 599.4, 600.2, 601.5, 603.9],
          "QQQ": [512.3, 513.8, 514.1, 516.2, 518.0]}


def frame(values, days=DAYS):
    return pd.DataFrame({"Close": values}, index=pd.to_datetime(days))


def fake(prices=None, rates=True, filings=None, earnings=None, log=None):
    """A stand-in for the data layer. A ticker missing from `prices` raises DataUnavailable."""
    prices = CLOSES if prices is None else prices
    filings = {"MSFT": [{"form": "8-K", "filing_date": "2026-11-17", "report_date": None, "url": "u"},
                        {"form": "8-K", "filing_date": "2026-06-01", "report_date": None, "url": "u"}]} \
        if filings is None else filings
    earnings = {"AAPL": "2026-11-27"} if earnings is None else earnings

    def get_prices(t, period, log_=None):
        if t not in prices:
            raise DataUnavailable(f"No data returned for ticker {t}")
        if log:
            log.record("get_prices", {"ticker": t, "period": period}, {"last_close": prices[t][-1]},
                       source="yfinance", as_of_date=DAYS[-1])
        return frame(prices[t])

    def get_rates(series_id, start=None, log_=None):
        if not rates:
            raise DataUnavailable("FRED_API_KEY is not set")
        return pd.DataFrame({"rate": [0.0431, 0.0433, 0.0436, 0.0434, 0.0439]}, index=pd.to_datetime(DAYS))

    def get_filings(t, forms=(), limit=10, log=None):
        if t not in filings:
            raise DataUnavailable(f"No 8-K filings found for {t}")
        return filings[t]

    def get_earnings_dates(t, limit=8, log=None):
        if t not in earnings:
            raise DataUnavailable(f"No earnings dates returned for ticker {t}")
        return {"ticker": t, "next_earnings_date": earnings[t], "last_earnings_date": None, "dates": [earnings[t]]}

    return SimpleNamespace(get_prices=get_prices, get_rates=get_rates,
                           get_filings=get_filings, get_earnings_dates=get_earnings_dates)


@pytest.fixture
def log(tmp_path):
    return SqliteToolLog(str(tmp_path / "t.db"))


@pytest.fixture
def live(monkeypatch, log):
    """Switch the briefer to live data with fake fetchers; call live(**changes) to alter the fakes."""
    monkeypatch.setenv("BRIEFER_DATA", "live")
    monkeypatch.setenv("EVALUATION_AS_OF", "2026-11-21")   # the 14-day filing window is measured from this date, not from today
    monkeypatch.setattr(live_market, "is_intraday", lambda *a, **k: False)   # the real clock must not change the wording

    def set_fake(**kw):
        monkeypatch.setattr(live_market, "default_fetch", lambda: fake(log=log, **kw))
    set_fake()
    return set_fake


def save_holdings(log, portfolio, rows):
    with sqlite3.connect(log.db_path) as conn:
        conn.executemany("INSERT INTO holdings (portfolio, ticker, shares, cost_basis) VALUES (?,?,?,?)",
                         [(portfolio, t, s, 1.0) for t, s in rows])


# ---- build_market -------------------------------------------------------------------------------

def test_build_market_has_the_shape_the_briefer_expects(log, monkeypatch):
    monkeypatch.setenv("EVALUATION_AS_OF", "2026-11-21")
    m = live_market.build_market(["AAPL", "MSFT"], log, fetch=fake())
    assert m["as_of"] == "2026-11-19" and m["source"] == "datalayer" and m["missing"] == []
    assert m["prices"]["AAPL"] == [226.11, 227.0, 225.4, 227.35, 228.45]      # rounded to cents
    assert set(m["prices"]) == {"AAPL", "MSFT", "SPY", "QQQ"}
    assert m["rates"] == {"DGS10": [4.31, 4.33, 4.36, 4.34, 4.39]}            # fractions -> percent, the mock's unit
    assert m["earnings"] == {"AAPL": "2026-11-27"}                              # MSFT had none: absent, not guessed
    assert m["filings_8k"] == [{"ticker": "MSFT", "date": "2026-11-17", "form": "8-K", "headline": None, "url": "u"}]


def test_a_ticker_without_prices_is_left_out_and_named(log):
    m = live_market.build_market(["AAPL", "ZZZZ"], log, fetch=fake())
    assert "ZZZZ" not in m["prices"] and m["missing"] == ["ZZZZ"]


def test_nothing_fetched_at_all_raises(log):
    with pytest.raises(DataUnavailable):
        live_market.build_market(["AAPL"], log, fetch=fake(prices={}))


def test_missing_rates_just_leave_the_rates_out(log):
    assert live_market.build_market(["AAPL"], log, fetch=fake(rates=False))["rates"] == {}


def test_intraday_is_true_only_while_the_market_is_open_on_the_last_bar_day():
    ny = ZoneInfo("America/New_York")
    at = lambda h, m, d=19: datetime(2026, 11, d, h, m, tzinfo=ny)         # 19 Nov 2026 is a Thursday
    assert live_market.is_intraday("2026-11-19", at(15, 20))
    assert not live_market.is_intraday("2026-11-19", at(16, 0))            # closed
    assert not live_market.is_intraday("2026-11-19", at(9, 0))             # not yet open
    assert not live_market.is_intraday("2026-11-19", at(15, 20, d=21))     # Saturday
    assert not live_market.is_intraday("2026-11-18", at(15, 20))           # last bar is yesterday's


def test_open_market_is_worded_is_at_not_closed_at(log):
    m = live_market.build_market(["AAPL"], log, fetch=fake(), now=datetime(2026, 11, 19, 15, 20, tzinfo=ZoneInfo("America/New_York")))
    assert m["intraday"] is True
    mkt = briefer.market_brief(m, log, "r1")
    assert briefer.render_market(mkt).startswith("SPY is at $603.9")
    assert briefer.render_ticker(briefer.ticker_brief(m, "AAPL", log, "r1")).startswith("AAPL is at $228.45")


# ---- the briefer on live data -------------------------------------------------------------------

def test_portfolio_briefing_on_live_data_passes_the_fact_checker(log, live):
    save_holdings(log, "mine", [("AAPL", 100), ("MSFT", 40)])
    res = brief(Request("How is my portfolio?", "r1", portfolio="mine"), log)
    # 100 x 228.45 + 40 x 449.6 = 40,829.00
    assert "Your portfolio is worth $40,829.00." in res["text"]
    assert "MSFT filed an 8-K on 2026-11-17." in res["text"]                    # no headline, no colon
    assert "AAPL reports earnings on 2026-11-27." in res["text"]
    rows = log.for_run("r1")
    assert {r["source"] for r in rows if r["derived"]} == {"datalayer"}
    assert not factcheck.check(res["text"], rows, "r1").dropped


def test_evidence_includes_the_fetch_rows_as_well_as_the_briefer_rows(log, live):
    save_holdings(log, "mine", [("AAPL", 100)])
    res = brief(Request("How is my portfolio?", "r1", portfolio="mine"), log)
    tools = {r["id"]: r["tool"] for r in log.for_run("r1")}
    assert {tools[i] for i in res["row_ids"]} >= {"get_prices", "market_brief", "portfolio_brief"}


def test_a_holding_without_prices_is_left_out_with_a_plain_sentence(log, live):
    save_holdings(log, "mine", [("AAPL", 100), ("ZZZZ", 10)])
    res = brief(Request("How is my portfolio?", "r1", portfolio="mine"), log)
    assert "I could not get prices for ZZZZ, so they are left out." in res["text"]
    assert "Your portfolio is worth $22,845.00." in res["text"]                  # ZZZZ is not counted
    assert not factcheck.check(res["text"], log.for_run("r1"), "r1").dropped


def test_portfolio_with_no_saved_holdings_says_so(log, live):
    res = brief(Request("How is my portfolio?", "r1", portfolio="nobody"), log)
    assert res["text"] == "I have no holdings saved for portfolio nobody, so I cannot brief on it."


def test_no_market_data_says_so_instead_of_failing(log, live):
    live(prices={})
    res = brief(Request("What happened in the market?", "r1"), log)
    assert res["text"] == "I could not get market data right now, so I cannot brief you."


def test_market_briefing_without_rates_says_only_what_it_has(log, live):
    live(rates=False)
    res = brief(Request("What happened in the market?", "r1"), log)
    assert res["text"].startswith("SPY closed at $603.9") and "10-year" not in res["text"]


def test_ticker_briefing_on_live_data(log, live):
    res = brief(Request("Tell me about MSFT", "r1", tickers=["MSFT", "ZZZZ"]), log)
    assert "MSFT closed at $449.6" in res["text"] and "No earnings date for MSFT" in res["text"]
    assert "I could not find data for ZZZZ" in res["text"]


def test_since_last_look_works_on_live_data_and_logs_the_source(log, live, monkeypatch):
    save_holdings(log, "mine", [("AAPL", 100), ("MSFT", 40)])
    brief(Request("How is my portfolio?", "r1", portfolio="mine"), log)
    later = {t: v[:-1] + [v[-1] * 1.02] for t, v in CLOSES.items()}
    monkeypatch.setattr(live_market, "default_fetch", lambda: SimpleNamespace(
        **{**vars(fake(prices=later)), "get_prices": lambda t, p, l=None: frame(later[t], DAYS[:-1] + ["2026-11-20"])}))
    res = brief(Request("What has changed in my portfolio since I last looked?", "r2", portfolio="mine"), log)
    assert "Since your last briefing on 2026-11-19 (1 day ago)" in res["text"]
    assert {r["source"] for r in log.for_run("r2") if r["tool"] == "changes_since"} == {"datalayer"}
    assert not factcheck.check(res["text"], log.for_run("r2"), "r2").dropped


# ---- unchanged behaviour ------------------------------------------------------------------------

def test_the_default_is_still_the_mock_data(log, monkeypatch):
    monkeypatch.delenv("BRIEFER_DATA", raising=False)
    monkeypatch.setattr(live_market, "default_fetch", lambda: pytest.fail("the data layer must not be used"))
    assert "Your portfolio is worth $61,169.00." in brief(Request("How is it?", "r1", portfolio="demo"), log)["text"]


def test_falling_yield_is_worded_as_lower(log):
    m = briefer.load_json("data/mock/market.json")
    m["rates"]["DGS10"] = [4.39, 4.34]
    mkt = briefer.market_brief(m, log, "r1")
    assert "5 basis points lower compared with the previous observation" in briefer.render_market(mkt)


# ---- question-driven scope -----------------------------------------------------------------------

def test_a_longer_return_window_changes_the_price_period_and_is_reported(log, monkeypatch):
    monkeypatch.setenv("EVALUATION_AS_OF", "2026-11-21")
    periods = []
    f = fake()
    inner = f.get_prices
    f.get_prices = lambda t, period, log_=None: (periods.append(period), inner(t, period, log_))[1]
    from question_scope import Scope
    m = live_market.build_market(["AAPL"], log, fetch=f, scope=Scope(return_days=60))
    assert set(periods) == {"3mo"} and m["return_days"] == 60


def test_the_filing_window_and_forms_come_from_the_scope(log, monkeypatch):
    monkeypatch.setenv("EVALUATION_AS_OF", "2026-11-21")
    seen = {}
    f = fake()
    inner = f.get_filings

    def get_filings(t, forms=(), limit=10, log=None):
        seen["forms"], seen["limit"] = tuple(forms), limit
        return inner(t, forms=forms, limit=limit, log=log)
    f.get_filings = get_filings
    from question_scope import Scope
    m = live_market.build_market(["MSFT"], log, fetch=f, scope=Scope(filing_days=200, forms=("10-K",)))
    assert seen["forms"] == ("10-K",) and seen["limit"] == live_market.FILINGS_LIMIT
    assert m["filing_forms"] == ["10-K"] and len(m["filings_8k"]) == 2    # both fall inside 200 days


def test_default_scope_is_unchanged(log, monkeypatch):
    monkeypatch.setenv("EVALUATION_AS_OF", "2026-11-21")
    m = live_market.build_market(["MSFT"], log, fetch=fake())
    assert m["return_days"] == 7 and m["earnings_window_days"] == 14 and m["filing_forms"] == ["8-K"]
    assert [x["date"] for x in m["filings_8k"]] == ["2026-11-17"]
