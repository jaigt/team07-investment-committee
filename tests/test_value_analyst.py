import json

import pandas as pd
import pytest

import factcheck
import lead_graph
import value_analyst as va
from common.contract import Request
from common.sqlite_log import SqliteToolLog, new_run
from datalayer import edgar, prices

CIKS = {"AAA": 1, "BBB": 2, "CCC": 3, "DDD": 4, "LLL": 5, "SSS": 6, "PPP": 7, "FFF": 8,
        "TTT": 9, "TSP": 10, "TNL": 11, "DIV": 12, "BNK": 13, "TSMX": 14, "CANX": 15,
        "MIXD": 16, "SWCH": 17, "OLD": 18}
SIC = {"AAA": "7372", "BNK": "6021"}     # SEC submissions JSON; the rest have none on file
TITLES = {"FFF": "SPDR FAKE INDEX ETF TRUST"}
TAGS = {"revenue": "Revenues", "net_income": "NetIncomeLoss", "operating_income": "OperatingIncomeLoss",
        "ocf": "NetCashProvidedByUsedInOperatingActivities", "capex": "PaymentsToAcquirePropertyPlantAndEquipment",
        "equity": "StockholdersEquity", "eps": "EarningsPerShareDiluted",
        "shares_out": "CommonStockSharesOutstanding", "ltd": "LongTermDebtNoncurrent",
        "std": "LongTermDebtCurrent", "cash": "CashAndCashEquivalentsAtCarryingValue",
        "da": "DepreciationDepletionAndAmortization", "tax": "IncomeTaxExpenseBenefit",
        "pretax": "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"}
INSTANT = {"equity", "shares_out", "ltd", "std", "cash"}
UNITS = {"eps": "USD/shares", "shares_out": "shares"}
# fiscal year -> figures (calendar fiscal years)
FIN = {
    "AAA": {2022: dict(revenue=800, net_income=80, eps=4.0),
            2023: dict(revenue=900, net_income=100, eps=4.5),
            2024: dict(revenue=1000, net_income=120, eps=5.0, ocf=250, capex=100),
            2025: dict(revenue=1200, net_income=150, eps=5.0, ocf=300, capex=100,
                       operating_income=240, equity=1000, shares_out=30, ltd=500, std=100, cash=200,
                       da=60, pretax=200, tax=50)},
    "BBB": {2025: dict(revenue=500, net_income=50, eps=10.0)},
    "CCC": {2025: dict(revenue=500, net_income=50, eps=5.0)},
    "DDD": {2025: dict(revenue=500, net_income=50, eps=2.5)},
    "LLL": {2024: dict(revenue=400, net_income=40, eps=1.0),
            2025: dict(revenue=380, net_income=-60, eps=-1.5)},
    # SSS split 10-for-1 on 2024-06-10. Its 2023 figures were filed before that and are still per old share.
    "SSS": {2023: dict(revenue=900, net_income=200, eps=20.0, shares_out=10),
            2024: dict(revenue=1000, net_income=250, eps=2.5, shares_out=100)},
    # PPP filed its 2025 10-K on 2026-02-01 and split 4-for-1 on 2026-03-02, months before the last price.
    "PPP": {2025: dict(revenue=500, net_income=50, eps=8.0)},
    "TTT": {2024: dict(revenue=800, net_income=80, eps=3.0),
            2025: dict(revenue=1000, net_income=100, eps=4.0)},
    "TSP": {2025: dict(revenue=1000, net_income=100, eps=8.0)},
    "TNL": {2024: dict(revenue=800, net_income=80, eps=1.0),
            2025: dict(revenue=1000, net_income=100, eps=1.0)},
    "DIV": {2024: dict(revenue=800, net_income=80, eps=5.0),
            2025: dict(revenue=1000, net_income=100, eps=5.0)},
    # OLD's last 10-K is for 2023: too old to price against a November 2026 close
    "OLD": {2022: dict(revenue=800, net_income=80, eps=4.0),
            2023: dict(revenue=1000, net_income=100, eps=5.0, ocf=200, capex=50, equity=900, shares_out=20,
                       operating_income=150, ltd=100, cash=50)},
    # a bank: it has the inputs for FCF, EV/EBITDA and ROIC, which must still be left out
    "BNK": {2024: dict(revenue=1000, net_income=200, eps=2.0),
            2025: dict(revenue=1100, net_income=220, eps=2.2, ocf=500, capex=50, operating_income=300,
                       equity=2000, shares_out=100, ltd=5000, cash=300, da=20, pretax=280, tax=60)},
}
# DIV trades at 100 throughout and pays 2.0 on each ex-date; its fake frame carries yfinance's dividend-adjusted close.
DIVIDENDS = {"DIV": {"2025-06-02": 2.0, "2026-06-01": 2.0}}
# 10-Q diluted EPS: (start, end, value, filed). Each 10-Q repeats the year-earlier period as a comparative.
QUARTERS = {
    "TTT": [("2026-01-01", "2026-03-31", 1.4, "2026-05-01"), ("2025-01-01", "2025-03-31", 0.7, "2026-05-01"),
            ("2026-01-01", "2026-06-30", 3.0, "2026-08-01"), ("2025-01-01", "2025-06-30", 1.5, "2026-08-01"),
            ("2026-04-01", "2026-06-30", 1.6, "2026-08-01"), ("2025-04-01", "2025-06-30", 0.8, "2026-08-01")],
    # TSP split 2-for-1 on 2026-06-15: its 10-K and Q1 10-Q are per old share, its Q2 10-Q per new share.
    "TSP": [("2026-01-01", "2026-03-31", 2.4, "2026-05-01"), ("2025-01-01", "2025-03-31", 2.0, "2026-05-01"),
            ("2026-01-01", "2026-06-30", 2.6, "2026-08-01"), ("2025-01-01", "2025-06-30", 2.2, "2026-08-01")],
    "TNL": [("2026-01-01", "2026-06-30", -2.0, "2026-08-01"), ("2025-01-01", "2025-06-30", 0.5, "2026-08-01")],
}
SPLITS = {"SSS": {"2024-06-10": 10.0}, "PPP": {"2026-03-02": 4.0}, "TSP": {"2026-06-15": 2.0}}
# close during each calendar year
PRICE = {"AAA": {2022: 80, 2023: 90, 2024: 100, 2025: 110, 2026: 120},
         "BBB": {2026: 150}, "CCC": {2026: 100}, "DDD": {2026: 40}, "LLL": {2024: 30, 2025: 20, 2026: 12},
         "SSS": {2023: 30, 2024: 40, 2026: 50},       # split-adjusted, as yfinance returns them
         "PPP": {2026: 40}, "TTT": {2024: 60, 2025: 80, 2026: 120}, "TSP": {2026: 88},
         "TNL": {2024: 20, 2025: 20, 2026: 20}, "DIV": {2024: 100, 2025: 100, 2026: 100},
         "BNK": {2024: 20, 2025: 22, 2026: 30}, "OLD": {2022: 40, 2023: 50, 2024: 60, 2025: 70, 2026: 80},
         "MIXD": {2026: 50}, "SWCH": {2026: 50}}
PERIOD_START = {"1mo": "2026-10-13", "1y": "2025-11-13", "2y": "2024-11-13"}


def _facts(ticker):
    gaap = {}
    for year, vals in FIN[ticker].items():
        for name, v in vals.items():
            e = {"end": f"{year}-12-31", "val": v, "form": "10-K", "filed": f"{year + 1}-02-01"}
            if name not in INSTANT:
                e["start"] = f"{year}-01-01"
            unit = UNITS.get(name, "USD")
            gaap.setdefault(TAGS[name], {"units": {unit: []}})["units"][unit].append(e)
    for start, end, v, filed in QUARTERS.get(ticker, []):
        gaap[TAGS["eps"]]["units"]["USD/shares"].append(
            {"start": start, "end": end, "val": v, "form": "10-Q", "filed": filed})
    return {"facts": {"us-gaap": gaap}}


def _fake_sec(url, cache_name, cache_dir=None):
    if "company_tickers" in url:
        return {str(c): {"cik_str": c, "ticker": t, "title": TITLES.get(t, t)} for t, c in CIKS.items()}
    for t, c in CIKS.items():
        if f"CIK{c:010d}" in url:
            if "submissions" in url:
                return {"sic": SIC.get(t, "")}
            return RAW_FACTS[t] if t in RAW_FACTS else _facts(t)
    raise AssertionError(url)


def _fact(year, val, form="20-F", instant=False):
    e = {"end": f"{year}-12-31", "val": val, "form": form, "filed": f"{year + 1}-04-15", "fy": year, "fp": "FY"}
    if not instant:
        e["start"] = f"{year}-01-01"
    return e


# Synthetic companyfacts in the SEC's schema for foreign private issuers (no real IFRS file is cached).
# TSMX: IFRS in TWD on Form 20-F, with a one-year US-dollar convenience translation of revenue.
# CANX: US GAAP in CAD on Form 40-F.
RAW_FACTS = {
    "TSMX": {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
                 _fact(2025, 25_900_000_000, instant=True)]}}},
             "ifrs-full": {
        "Revenue": {"units": {"TWD": [_fact(2024, 2.9e12), _fact(2025, 3.8e12)],
                              # plus one US-dollar quarter repeated across five 20-F/6-K-era filings
                              "USD": [_fact(2025, 1.2e11)] + [{**_fact(2025, 3e10), "start": "2025-10-01"}] * 5}},
        "ProfitLossAttributableToOwnersOfParent": {"units": {"TWD": [_fact(2024, 1.17e12), _fact(2025, 1.71e12)]}},
        "ProfitLoss": {"units": {"TWD": [_fact(2024, 1.18e12), _fact(2025, 1.72e12)]}},
        "ProfitLossFromOperatingActivities": {"units": {"TWD": [_fact(2025, 1.9e12)]}},
        "DilutedEarningsLossPerShare": {"units": {"TWD/shares": [_fact(2024, 45.25), _fact(2025, 66.0)]}},
        "EquityAttributableToOwnersOfParent": {"units": {"TWD": [_fact(2025, 4.5e12, instant=True)]}},
        "CashFlowsFromUsedInOperatingActivities": {"units": {"TWD": [_fact(2024, 1.82e12), _fact(2025, 2.3e12)]}},
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities": {"units": {"TWD": [
            _fact(2024, 0.98e12), _fact(2025, 1.2e12)]}},
    }}},
    "CANX": {"facts": {"us-gaap": {
        "Revenues": {"units": {"CAD": [_fact(2024, 9e9, "40-F"), _fact(2025, 1e10, "40-F")]}},
        "NetIncomeLoss": {"units": {"CAD": [_fact(2024, 1e9, "40-F"), _fact(2025, 1.3e9, "40-F")]}},
        "EarningsPerShareDiluted": {"units": {"CAD/shares": [_fact(2025, 6.0, "40-F")]}},
    }}},
    # MIXD filed 10-Ks to 2022, then moved to 20-F (IFRS, EUR); SWCH did the reverse.
    "MIXD": {"facts": {
        "us-gaap": {"Revenues": {"units": {"USD": [_fact(2021, 5e9, "10-K"), _fact(2022, 6e9, "10-K")]}},
                    "NetIncomeLoss": {"units": {"USD": [_fact(2022, 1e9, "10-K")]}},
                    "EarningsPerShareDiluted": {"units": {"USD/shares": [_fact(2022, 2.0, "10-K")]}}},
        "ifrs-full": {"Revenue": {"units": {"EUR": [_fact(2024, 7e9), _fact(2025, 8e9)]}},
                      "ProfitLossAttributableToOwnersOfParent": {"units": {"EUR": [_fact(2025, 1.5e9)]}}}}},
    "SWCH": {"facts": {
        "us-gaap": {"Revenues": {"units": {"USD": [_fact(2024, 5e9, "10-K"), _fact(2025, 6e9, "10-K")]}},
                    "NetIncomeLoss": {"units": {"USD": [_fact(2025, 1e9, "10-K")]}}},
        "ifrs-full": {"Revenue": {"units": {"EUR": [_fact(2020, 4e9), _fact(2021, 4.5e9)]}}}}},
}


def _fake_download(ticker, period, cache_dir):
    days = pd.bdate_range("2022-01-03", "2026-11-13")
    by_year = PRICE[ticker]
    close = [float(by_year.get(d.year, min(by_year.values()))) for d in days]
    df = pd.DataFrame({"Close": close}, index=days)
    if ticker in SPLITS:
        df["Stock Splits"] = 0.0
        for day, ratio in SPLITS[ticker].items():
            df.loc[pd.Timestamp(day), "Stock Splits"] = ratio
    if ticker in DIVIDENDS:
        df["Dividends"] = 0.0
        for day, amount in DIVIDENDS[ticker].items():
            df.loc[pd.Timestamp(day), "Dividends"] = amount
            before = df.index < pd.Timestamp(day)
            df.loc[before, "Close"] *= 1 - amount / 100.0     # 100 = the raw close the day before
    return df[df.index >= PERIOD_START.get(period, "2000-01-01")]


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json", _fake_sec)
    monkeypatch.setattr(prices, "_download", _fake_download)
    peers = tmp_path / "peers.json"
    peers.write_text(json.dumps({"groups": {"g": ["AAA", "BBB", "CCC", "DDD"]}}))
    monkeypatch.setattr(va, "_PEER_FILE", peers)
    return SqliteToolLog(str(tmp_path / "t.db"))


def test_metrics_match_a_hand_computation(log):
    s = va.value_snapshot("AAA", log, "r1")
    assert s["pe"] == pytest.approx(24.0)                      # 120 / 5.0
    assert s["pe_history_median"] == pytest.approx(20.0)       # FY-end P/Es 20, 20, 20, 22
    assert s["pe_vs_history"] == pytest.approx(0.20)
    assert s["peer_pes"] == pytest.approx({"BBB": 15.0, "CCC": 20.0, "DDD": 16.0})
    assert s["peer_median_pe"] == pytest.approx(16.0)
    assert s["pe_vs_peers"] == pytest.approx(0.50)
    assert s["market_cap"] == pytest.approx(3600.0)            # 120 x (150 / 5.0) shares
    assert s["fcf_yield"] == pytest.approx(200 / 3600)
    last = s["latest"]
    assert last["revenue_growth"] == pytest.approx(0.20)
    assert last["net_income_growth"] == pytest.approx(0.25)
    assert last["net_margin"] == pytest.approx(0.125)
    assert last["operating_margin"] == pytest.approx(0.20)
    assert last["free_cash_flow"] == pytest.approx(200.0)
    assert last["fcf_growth"] == pytest.approx(200 / 150 - 1)
    assert last["capex_coverage"] == pytest.approx(3.0)
    assert last["roe"] == pytest.approx(0.15)
    assert s["revenue_growth_change"] == pytest.approx(0.20 - (1000 / 900 - 1))
    assert s["net_margin_change"] == pytest.approx(0.125 - 0.10)
    assert (s["quality_passed"], s["quality_checks"]) == (5, 5)


def test_mosaic_engine_multiples_match_a_hand_computation(log):
    s = va.value_snapshot("AAA", log, "r1")
    assert (s["shares"], s["shares_estimated"]) == (30.0, False)   # tagged share count, not the EPS estimate
    assert s["enterprise_value"] == pytest.approx(4000.0)          # 3600 + net debt (500 + 100 - 200)
    assert s["ev_ebitda"] == pytest.approx(4000 / 300)             # EBITDA = 240 + 60
    assert s["p_fcf"] == pytest.approx(18.0)
    assert s["p_s"] == pytest.approx(3.0)
    assert s["latest"]["net_debt_to_ebitda"] == pytest.approx(400 / 300)
    assert s["latest"]["roic"] == pytest.approx(240 * 0.75 / 1400)  # NOPAT / (equity + net debt)
    assert s["revenue_cagr"] == pytest.approx((1200 / 800) ** (1 / 3) - 1)
    f = va.value_analyst(Request("Is AAA cheap?", "r2", tickers=["AAA"]), log)
    assert "13.3x EV/EBITDA, 18.0x free cash flow, 3.0x sales" in f.summary
    assert "Return on invested capital is about 12.9%." in f.summary
    assert "Net debt is 1.3 times EBITDA." in f.summary


def test_share_count_is_estimated_only_when_untagged(log):
    s = va.value_snapshot("BBB", log, "r1", with_peers=False)       # fixture has no shares tag for BBB
    assert s["shares_estimated"] is True and s["shares"] == pytest.approx(50 / 10.0)
    assert s["ev_ebitda"] is None and s["latest"]["net_debt"] is None   # no debt or EBITDA inputs: no figure


def test_get_fundamentals_shape_and_log(log):
    from datalayer.fundamentals import get_fundamentals
    rid = new_run()
    fin = get_fundamentals("AAA", years=2, log=log)
    assert [r["period_end"] for r in fin["metrics"]["revenue"]] == ["2025-12-31", "2024-12-31"]   # newest first
    assert fin["metrics"]["long_term_debt"] == [{"period_end": "2025-12-31", "value": 500.0,
                                                 "source_concept": "LongTermDebtNoncurrent"}]
    row = log.for_run(rid)[-1]
    assert row["tool"] == "get_fundamentals" and row["source"] == "sec_edgar" and row["derived"] is False
    assert row["output"]["by_fiscal_year"]["2025-12-31"]["cash_and_equivalents"] == 200.0
    assert row["output"]["concepts_used"]["revenue"] == "Revenues"


def test_finding_is_bearish_when_pricier_than_history_and_peers(log):
    f = va.value_analyst(Request("Is AAA cheap?", "r1", tickers=["AAA"]), log)
    assert (f.stance, f.confidence) == ("bearish", 0.8)
    assert "24.0x" in f.summary and "median of 20.0x" in f.summary and "16.0x" in f.summary
    assert "On P/E that reads as expensive against both its own history and its peers." in f.summary


def test_every_number_in_the_summary_is_logged_under_the_run(log):
    f = va.value_analyst(Request("Is AAA cheap?", "r1", tickers=["AAA"]), log)
    rows = log.for_run("r1")
    res = factcheck.check(f.summary, rows, "r1")
    assert res.dropped == [] and len(res.verified) >= 12
    assert {r["tool"] for r in rows} == {"get_fundamentals", "get_prices", "price_return", "value_snapshot"}
    snap = [r for r in rows if r["tool"] == "value_snapshot"]
    assert len(snap) == 1 and snap[0]["derived"] is True and snap[0]["id"] in f.evidence
    assert set(f.evidence) <= {r["id"] for r in rows}


def test_net_loss_means_no_pe_and_no_view(log):
    f = va.value_analyst(Request("Is LLL cheap?", "r1", tickers=["LLL"]), log)
    assert f.stance == "neutral" and f.confidence == 0.3
    assert "lost money" in f.summary and "not meaningful" in f.summary and "-$1.50" in f.summary
    assert "Revenue fell 5.0% in the latest fiscal year and the company made a net loss of $60." in f.summary
    assert "Net margin is -15.8%, down from 10.0% 1 fiscal year earlier." in f.summary
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def test_unknown_ticker_gives_a_neutral_finding_and_an_error_row(log):
    f = va.value_analyst(Request("Is ZZZ cheap?", "r1", tickers=["ZZZ"]), log)
    assert (f.stance, f.confidence, f.evidence) == ("neutral", 0.0, [])
    assert "could not get SEC financials for ZZZ" in f.summary
    assert [r["status"] for r in log.for_run("r1")] == ["error"]


@pytest.mark.parametrize("ticker", ["SPY", "FFF"])     # a known fund ticker; a fund by its SEC name
def test_a_fund_is_named_as_a_fund_without_raw_error_text(log, ticker):
    f = va.value_analyst(Request(f"Is {ticker} cheap?", "r1", tickers=[ticker]), log)
    assert (f.stance, f.confidence, f.evidence) == ("neutral", 0.0, [])
    assert f.summary == (f"{ticker} is a fund, not a company: it files no company financial statements, "
                         f"so there is no valuation of it here.")
    rows = log.for_run("r1")
    assert [(r["tool"], r["status"]) for r in rows] == [("get_fundamentals", "error")]   # no price pull either


def test_ticker_without_a_peer_group_says_so(log):
    f = va.value_analyst(Request("Is LLL cheap?", "r1", tickers=["LLL"]), log)
    assert va.peers_of("LLL") == [] and "peer" not in f.summary      # loss: no P/E sentence at all
    FIN["LLL"][2025].update(net_income=60, eps=1.5)
    try:
        f = va.value_analyst(Request("Is LLL cheap?", "r2", tickers=["LLL"]), log)
    finally:
        FIN["LLL"][2025].update(net_income=-60, eps=-1.5)
    assert "no peer group for LLL" in f.summary


def test_two_tickers_are_compared_without_a_buy_or_sell_view(log):
    f = va.value_analyst(Request("Which is cheaper, AAA or BBB?", "r1", tickers=["AAA", "BBB"]), log)
    assert f.stance == "neutral"
    assert f.summary.endswith("On earnings, BBB looks cheaper than AAA.")
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def test_value_analyst_runs_through_the_graph(log):
    r = lead_graph.run("Is AAA cheap?", log=log, graph=lead_graph.build_graph({"value": va.value_analyst}))
    assert r["plan"] == ["value"] and r["dropped"] == []
    assert "AAA trades at 24.0x" in r["answer"]
    assert r["resolution"]["stance"] == "bearish"
    assert {e["run_id"] for e in r["log"]} == {r["request"].run_id}    # data-layer rows too


def test_per_share_figures_filed_before_a_split_are_put_on_todays_share_basis(log):
    s = va.value_snapshot("SSS", log, "r1", with_peers=False)
    by_year = {y["fiscal_year_end"]: y for y in s["years"]}
    assert by_year["2023-12-31"]["eps_diluted"] == pytest.approx(2.0)      # 20.0 / 10
    assert by_year["2023-12-31"]["pe"] == pytest.approx(15.0)              # 30 / 2.0, not 30 / 20.0
    assert by_year["2024-12-31"]["eps_diluted"] == pytest.approx(2.5)      # filed after the split: untouched
    assert s["pe_history_median"] == pytest.approx(15.5)
    assert s["split_adjusted_years"] == ["2023-12-31"]
    raw = [r for r in log.for_run("r1") if r["tool"] == "get_fundamentals"][0]["output"]["by_fiscal_year"]
    assert raw["2023-12-31"]["eps_diluted"] == 20.0                        # the logged SEC row stays as filed


def test_a_peer_split_after_its_last_filing_is_caught_even_months_back(log):
    rid = new_run()
    assert va._peer_pe("PPP", log) == (pytest.approx(20.0), "fiscal_year")   # 40 / (8.0 / 4), not 40 / 8.0
    assert [r["args"]["period"] for r in log.for_run(rid) if r["tool"] == "get_prices"] == ["5y"]


def test_no_split_column_means_no_adjustment(log):
    s = va.value_snapshot("AAA", log, "r1", with_peers=False)
    assert s["split_adjusted_years"] == [] and s["pe"] == pytest.approx(24.0)


@pytest.mark.parametrize("question, ticker, sentence", [
    ("What is Costco's dividend yield?", "COST", "The valuation data does not provide dividend yield."),
    ("What is Nvidia's market share in AI chips?", "NVDA", "The valuation data does not provide market-share figures."),
])
def test_a_question_only_about_a_missing_figure_is_declined_without_data_pulls(log, question, ticker, sentence):
    f = va.value_analyst(Request(question, "r1", tickers=[ticker]), log)
    assert (f.stance, f.confidence, f.summary, f.evidence) == ("neutral", 0.0, sentence, [])
    assert log.for_run("r1") == []


def test_a_mixed_dividend_question_gets_the_valuation_and_the_decline(log):
    f = va.value_analyst(Request("Is AAA cheap and what is its dividend yield?", "r1", tickers=["AAA"]), log)
    assert f.summary.startswith("AAA trades at 24.0x") and (f.stance, f.confidence) == ("bearish", 0.8)
    assert f.summary.endswith("The valuation data does not provide dividend yield.")
    res = factcheck.check(f.summary, log.for_run("r1"), "r1")
    assert res.dropped == [] and len(res.verified) >= 12


@pytest.mark.parametrize("question", [
    "What are ABC price to book and dividend yield?",
    "What is ABC's P/B and dividend yield?",
    "What is ABC's book value and dividend yield?",
    "What are ABC's return on equity and dividend yield?",
    "What is ABC's ROIC and its dividend yield?",
    "How much debt does ABC have, and what is its dividend yield?",
    "What is ABC's free cash flow and dividend yield?",
    "What is ABC's EV/EBITDA and dividend yield?",
    "Does ABC pass your quality checks, and what is its dividend yield?",
    "What is ABC's trailing P/E and dividend yield?",
    "Which multiples does ABC trade at, and what is its dividend yield?",
    "What is ABC's FCF and market share?",
    "Is ABC losing market share and are its margins falling?",
])
def test_every_kind_of_answerable_statement_keeps_the_valuation(question):
    declines, only_those = va.not_provided(question)
    assert declines and not only_those


@pytest.mark.parametrize("question", [
    "What is Costco's dividend yield?",
    "What is Nvidia's market share in AI chips?",
    "What dividend yield and payout ratio does KO have?",
    "How much dividend income would KO's dividend yield give me?",
    "Is KO's dividend yield paid as a cash dividend?",
])
def test_dividend_or_market_share_only_questions_stay_declined(question):
    assert va.not_provided(question)[1] is True


def test_a_missing_figure_inside_a_valuation_question_keeps_the_valuation(log):
    f = va.value_analyst(Request("Does AAA's market share justify its valuation?", "r1", tickers=["AAA"]), log)
    assert "24.0x" in f.summary and f.summary.endswith("does not provide market-share figures.")


def test_three_tickers_are_all_valued_and_compared(log):
    f = va.value_analyst(Request("Compare AAA, BBB and CCC", "r1", tickers=["AAA", "BBB", "CCC"]), log)
    assert f.stance == "neutral"
    assert {r["args"]["ticker"] for r in log.for_run("r1") if r["tool"] == "value_snapshot"} == {"AAA", "BBB", "CCC"}
    assert f.summary.endswith("On earnings, BBB looks cheapest and AAA most expensive, with CCC in between.")
    res = factcheck.check(f.summary, log.for_run("r1"), "r1")
    assert res.dropped == [] and len(res.verified) >= 20


def test_tickers_past_the_limit_are_named_not_dropped_silently(log):
    f = va.value_analyst(Request("Compare them", "r1", tickers=["AAA", "BBB", "CCC", "DDD", "LLL"]), log)
    assert "I compare at most three companies at a time, so I left out DDD and LLL." in f.summary
    assert {r["args"]["ticker"] for r in log.for_run("r1") if r["tool"] == "value_snapshot"} == {"AAA", "BBB", "CCC"}
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def _ttm_peers(tmp_path, monkeypatch):
    peers = tmp_path / "ttm_peers.json"
    peers.write_text(json.dumps({"groups": {"g": ["TTT", "TSP", "BBB"]}}))
    monkeypatch.setattr(va, "_PEER_FILE", peers)


def test_ttm_eps_is_fiscal_year_plus_ytd_minus_the_year_earlier_ytd(log):
    s = va.value_snapshot("TTT", log, "r1", with_peers=False)
    assert (s["pe_basis"], s["ttm_period_end"]) == ("ttm", "2026-06-30")
    assert s["eps_ttm"] == pytest.approx(5.5)                   # 4.0 + 3.0 - 1.5; the Q1 and 3-month facts are ignored
    assert s["pe"] == pytest.approx(120 / 5.5)
    assert s["pe_fiscal_year"] == pytest.approx(30.0)           # 120 / 4.0, logged for comparison
    assert s["pe_history_median"] == pytest.approx(20.0)        # FY-end P/Es stay on fiscal-year EPS: 60/3, 80/4
    raw = [r for r in log.for_run("r1") if r["tool"] == "get_fundamentals"][0]["output"]["ttm"]["eps_diluted"]
    assert [(p["part"], p["value"]) for p in raw] == [("year_to_date", 3.0), ("prior_year_to_date", 1.5),
                                                      ("fiscal_year", 4.0)]


def test_each_ttm_part_is_split_adjusted_by_its_own_filing_date(log):
    s = va.value_snapshot("TSP", log, "r1", with_peers=False)
    assert s["eps_ttm"] == pytest.approx(8.0 / 2 + 2.6 - 2.2)   # the 10-K figure predates the split, the 10-Q ones do not
    assert s["pe"] == pytest.approx(20.0)


def test_ttm_summary_says_so_and_every_number_is_logged(log, tmp_path, monkeypatch):
    _ttm_peers(tmp_path, monkeypatch)
    f = va.value_analyst(Request("Is TTT cheap?", "r1", tickers=["TTT"]), log)
    assert f.summary.startswith("TTT trades at 21.8x its trailing-twelve-month diluted EPS of $5.50 "
                                "(the four quarters to 2026-06-30).")
    assert "That is 9% above its own median of 20.0x over the last 2 fiscal years." in f.summary
    assert ("Its peers (TSP, BBB) have a median P/E of 17.5x (trailing twelve months for TSP, "
            "latest fiscal year for BBB), so TTT is 25% above them.") in f.summary
    rows = log.for_run("r1")
    res = factcheck.check(f.summary, rows, "r1")
    assert res.dropped == [] and len(res.verified) >= 8
    snap = [r for r in rows if r["tool"] == "value_snapshot"][0]
    assert snap["output"]["peer_pe_basis"] == {"TSP": "ttm", "BBB": "fiscal_year"}


def test_a_trailing_loss_is_worded_as_one_and_logged(log):
    f = va.value_analyst(Request("Is TNL cheap?", "r1", tickers=["TNL"]), log)
    assert f.summary.startswith("TNL lost money over the twelve months to 2026-06-30 (diluted EPS of -$1.50), "
                                "so a P/E ratio is not meaningful.")
    assert f.stance == "neutral"
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def test_past_pes_use_closes_as_traded_not_dividend_adjusted(log):
    s = va.value_snapshot("DIV", log, "r1", with_peers=False)
    assert [y["close"] for y in s["years"]] == pytest.approx([100.0, 100.0])   # adjusted: 96.04 and 98.0
    assert s["pe_history_median"] == pytest.approx(20.0) and s["pe"] == pytest.approx(20.0)
    assert s["history_closes_dividend_adjusted"] is False
    assert va.value_snapshot("AAA", log, "r2", with_peers=False)["history_closes_dividend_adjusted"] is True


def test_a_bank_is_valued_on_book_value_without_cash_flow_or_ev_items(log):
    f = va.value_analyst(Request("Is BNK cheap?", "r1", tickers=["BNK"]), log)
    s = [r for r in log.for_run("r1") if r["tool"] == "value_snapshot"][0]["output"]
    assert (s["financial"], s["sic"]) == (True, 6021)
    assert s["price_to_book"] == pytest.approx(1.5)                       # 30 x 100 shares / 2000 equity
    assert s["ev_ebitda"] is None and s["p_fcf"] is None and s["enterprise_value"] is None
    assert "positive_fcf" not in s["quality_detail"] and (s["quality_passed"], s["quality_checks"]) == (4, 4)
    assert "BNK trades at 13.6x its latest fiscal-year earnings." in f.summary
    assert "it trades at 1.5x book value. Return on equity is 11.0%." in f.summary
    for absent in ("Free cash flow was", "x EV/EBITDA", "x sales", "invested capital", "times EBITDA", "more cash than debt",
                   "capital spending", "positive free cash flow"):
        assert absent not in f.summary
    assert f.summary.endswith("It passes 4 of 4 quality checks (profitable, return on equity, revenue growth, margin trend).")
    res = factcheck.check(f.summary, log.for_run("r1"), "r1")
    assert res.dropped == [] and len(res.verified) >= 8


@pytest.mark.parametrize("equity, word", [(-100, "negative"), (0, "zero")])
def test_a_bank_with_no_positive_book_value_says_price_to_book_is_not_meaningful(log, equity, word):
    FIN["BNK"][2025]["equity"] = equity
    try:
        f = va.value_analyst(Request("Is BNK cheap?", "r1", tickers=["BNK"]), log)
    finally:
        FIN["BNK"][2025]["equity"] = 2000
    assert (f"BNK is a financial company, valued on book value, but its book value is {word}, "
            f"so price-to-book is not meaningful.") in f.summary
    assert "do not give" not in f.summary and "Return on equity is" not in f.summary
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def test_sic_is_logged_and_a_non_financial_sic_changes_nothing(log):
    s = va.value_snapshot("AAA", log, "r1", with_peers=False)
    assert (s["financial"], s["sic"], s["ev_ebitda"] is not None) == (False, 7372, True)
    raw = [r for r in log.for_run("r1") if r["tool"] == "get_fundamentals"][0]["output"]
    assert (raw["sic"], raw["financial"]) == (7372, False)


def test_an_ifrs_filer_gets_currency_free_figures_and_no_price_multiples(log, tmp_path, monkeypatch):
    peers = tmp_path / "foreign_peers.json"
    peers.write_text(json.dumps({"groups": {"foundries": ["TSMX", "AAA"]}}))
    monkeypatch.setattr(va, "_PEER_FILE", peers)
    f = va.value_analyst(Request("Is TSMX cheap?", "r1", tickers=["TSMX"]), log)
    rows = log.for_run("r1")
    assert [r["tool"] for r in rows] == ["get_fundamentals", "value_snapshot"]     # no price, no peers
    s = rows[-1]["output"]
    assert (s["foreign_filer"], s["accounting_standard"], s["reporting_currency"], s["annual_form"]) == \
        (True, "ifrs-full", "TWD", "20-F")
    for k in ("price", "pe", "market_cap", "enterprise_value", "ev_ebitda", "p_fcf", "p_s", "fcf_yield",
              "pe_history_median", "pe_vs_peers"):
        assert s[k] is None, k
    assert all(y["pe"] is None and y["close"] is None for y in s["years"])
    assert (f.stance, f.confidence) == ("neutral", 0.3)
    assert f.summary.startswith(
        "TSMX is a foreign filer (Form 20-F, IFRS): its accounts are in TWD while its US listing is priced in "
        "dollars and may stand for a different number of ordinary shares (an ADR), so I do not compute P/E, "
        "EV/EBITDA, P/S, P/FCF or market cap, and give no cheap-or-expensive view.")
    assert "Revenue grew 31.0% in the latest fiscal year and net income grew 46.2% to TWD 1.71 trillion." in f.summary
    assert "Net margin is 45.0%, up from 40.3% 1 fiscal year earlier; operating margin is 50.0%." in f.summary
    assert "Return on equity is 38.0%." in f.summary
    assert ("Free cash flow was TWD 1.10 trillion, up 31.0% from TWD 840.00 billion the year before, and operating "
            "cash flow of TWD 2.30 trillion covers capital spending of TWD 1.20 trillion 1.9 times.") in f.summary
    assert "$" not in f.summary
    assert f.summary.endswith("It passes 5 of 5 quality checks (profitable, positive free cash flow, "
                              "return on equity, revenue growth, margin trend).")
    res = factcheck.check(f.summary, rows, "r1")
    assert res.dropped == [] and len(res.verified) >= 9


def test_a_us_gaap_40f_filer_is_read_in_its_reporting_currency(log):
    s = va.value_snapshot("CANX", log, "r1", with_peers=False)
    assert (s["foreign_filer"], s["accounting_standard"], s["reporting_currency"], s["annual_form"]) == \
        (True, "us-gaap", "CAD", "40-F")
    assert s["pe"] is None and s["latest"]["revenue_growth"] == pytest.approx(1e10 / 9e9 - 1)
    assert "(Form 40-F, US GAAP): its accounts are in CAD" in va.summarize(s)


@pytest.mark.parametrize("ticker, foreign, currency, latest", [
    ("MIXD", True, "EUR", "2025-12-31"),       # newer 20-F accounts beat old 10-K facts
    ("SWCH", False, "USD", "2025-12-31"),      # newer 10-K accounts beat old 20-F facts
])
def test_domestic_or_foreign_is_chosen_by_the_latest_annual_period(log, ticker, foreign, currency, latest):
    s = va.value_snapshot(ticker, log, "r1", with_peers=False)
    assert (s["foreign_filer"], s["reporting_currency"], s["latest"]["fiscal_year_end"]) == (foreign, currency, latest)
    if foreign:
        assert s["pe"] is None and s["price"] is None


def test_stale_financials_get_no_price_multiples_and_say_why(log, tmp_path, monkeypatch):
    peers = tmp_path / "old_peers.json"
    peers.write_text(json.dumps({"groups": {"g": ["OLD", "BBB", "CCC"]}}))
    monkeypatch.setattr(va, "_PEER_FILE", peers)
    f = va.value_analyst(Request("Is OLD cheap?", "r1", tickers=["OLD"]), log)
    rows = log.for_run("r1")
    s = rows[-1]["output"]
    assert s["stale_financials"] is True and s["financials_age_days"] > va.STALE_DAYS
    for k in ("pe", "pe_fiscal_year", "market_cap", "enterprise_value", "ev_ebitda", "p_fcf", "p_s", "pe_vs_history"):
        assert s[k] is None, k
    assert {r["args"]["ticker"] for r in rows} == {"OLD"}                     # peers not fetched
    assert f.summary.startswith("OLD's latest reported period ended 2023-12-31, more than 18 months before the "
                                "latest price (2026-11-13), so I do not compute a P/E or other price multiples")
    assert "x its" not in f.summary and "On other multiples" not in f.summary
    assert (f.stance, f.confidence) == ("neutral", 0.3)
    assert factcheck.check(f.summary, rows, "r1").dropped == []


def test_a_peer_with_stale_financials_is_left_out(log):
    assert va._peer_pe("OLD", log) is None


def test_a_domestic_filer_keeps_its_us_dollar_profile(log):
    s = va.value_snapshot("AAA", log, "r1", with_peers=False)
    assert (s["foreign_filer"], s["reporting_currency"], s["annual_form"]) == (False, "USD", "10-K")


def test_a_dividend_that_cannot_be_undone_falls_back_to_adjusted_closes_and_says_so(log, monkeypatch):
    def gappy(ticker, period, cache_dir):
        df = _fake_download(ticker, period, cache_dir)
        df.loc[pd.Timestamp("2025-05-30"), "Close"] = float("nan")     # the day before an ex-date
        return df
    monkeypatch.setattr(prices, "_download", gappy)
    s = va.value_snapshot("DIV", log, "r1", with_peers=False)
    assert s["history_closes_dividend_adjusted"] is True
    assert s["years"][0]["close"] == pytest.approx(100 * 0.98 * 0.98)   # the adjusted close, flagged as such


def test_zero_trailing_eps_is_break_even_not_a_loss(log, monkeypatch):
    monkeypatch.setitem(QUARTERS, "TNL", [("2026-01-01", "2026-06-30", -0.5, "2026-08-01"),
                                          ("2025-01-01", "2025-06-30", 0.5, "2026-08-01")])   # 1.0 - 0.5 - 0.5
    f = va.value_analyst(Request("Is TNL cheap?", "r1", tickers=["TNL"]), log)
    assert f.summary.startswith("TNL broke even over the twelve months to 2026-06-30 (diluted EPS rounds to zero), "
                                "so a P/E ratio is not meaningful.")
    assert "lost money" not in f.summary and "$0.00" not in f.summary
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def test_zero_fiscal_year_eps_is_break_even_not_a_loss(log, monkeypatch):
    monkeypatch.setitem(FIN, "LLL", {2024: dict(revenue=400, net_income=40, eps=1.0),
                                     2025: dict(revenue=380, net_income=0, eps=0.0)})
    f = va.value_analyst(Request("Is LLL cheap?", "r1", tickers=["LLL"]), log)
    assert f.summary.startswith("LLL broke even in its latest fiscal year (diluted EPS rounds to zero), "
                                "so a P/E ratio is not meaningful.")
    assert factcheck.check(f.summary, log.for_run("r1"), "r1").dropped == []


def test_no_ttm_when_the_latest_filing_is_the_10k_or_a_comparative_is_missing():
    from datalayer.fundamentals import ttm_parts
    fy = {"start": "2025-01-01", "end": "2025-12-31", "val": 4.0, "form": "10-K", "filed": "2026-02-01"}
    ytd = {"start": "2026-01-01", "end": "2026-06-30", "val": 3.0, "form": "10-Q", "filed": "2026-08-01"}
    assert ttm_parts([fy], "2025-12-31") is None
    assert ttm_parts([fy, ytd], "2025-12-31") is None
    # 52-53 week years: the comparative ends 364 days earlier, not on the same calendar date
    fy53 = {"start": "2024-09-29", "end": "2025-09-27", "val": 7.46, "form": "10-K", "filed": "2025-10-31"}
    cur = {"start": "2025-09-28", "end": "2026-03-28", "val": 4.85, "form": "10-Q", "filed": "2026-05-01"}
    prev = {"start": "2024-09-29", "end": "2025-03-29", "val": 4.05, "form": "10-Q", "filed": "2026-05-01"}
    parts = ttm_parts([fy53, cur, prev], "2025-09-27")
    assert [p["value"] for p in parts] == [4.85, 4.05, 7.46]


def test_summary_states_the_earlier_figures_behind_each_comparison(log):
    f = va.value_analyst(Request("Is AAA cheap?", "r1", tickers=["AAA"]), log)
    assert "net income grew 25.0% to $150." in f.summary                      # growth: the level it grew to
    assert "Net margin is 12.5% (12.0% the year before), up from 10.0% 3 fiscal years earlier" in f.summary
    assert "operating margin is 20.0%." in f.summary                          # AAA has no operating income in earlier years
    assert ("Free cash flow was $200, up 33.3% from $150 the year before, and operating cash flow of $300 "
            "covers capital spending of $100 3.0 times.") in f.summary       # growth and coverage: both inputs
    rows = log.for_run("r1")
    last = [r for r in rows if r["tool"] == "value_snapshot"][0]["output"]["latest"]
    assert (last["operating_cash_flow"], last["capex"]) == (300.0, 100.0)
    res = factcheck.check(f.summary, rows, "r1")
    assert res.dropped == []                                                 # every new figure is in the logged row


def test_money_gives_two_decimals_so_rounding_stays_inside_the_checker_tolerance():
    assert va._money(4_741_000_000) == "$4.74 billion"
    assert va._money(28_358_000_000) == "$28.36 billion"
    assert va._money(45_725_000) == "$45.73 million"


# --- "which of my stocks are cheap?": the saved portfolio's holdings are valued when no ticker is named

def _snap(t, pe, vs_hist, vs_peers=None, med=20.0, peer_med=None):
    return {"ticker": t, "pe": pe, "pe_vs_history": vs_hist, "pe_history_median": med, "pe_vs_peers": vs_peers,
            "peer_median_pe": peer_med, "peers": [], "row_id": 1}


def test_a_question_about_my_stocks_values_the_saved_portfolio(monkeypatch):
    import datalayer.holdings as dh
    monkeypatch.setattr(dh, "get_holdings", lambda name, log=None: [
        {"ticker": "AAA", "shares": 10}, {"ticker": "BBB", "shares": 50}, {"ticker": "FUND", "shares": 5},
        {"ticker": "LOSS", "shares": 1}])
    snaps = {"AAA": _snap("AAA", 12.0, -0.4), "BBB": _snap("BBB", 40.0, 0.5, 0.3, peer_med=30.8),
             "LOSS": _snap("LOSS", None, None)}

    def fake(t, log, run_id, with_peers=True, peer_cache=None):
        if t == "FUND":
            raise va.NotACompany(t)
        return snaps[t]
    monkeypatch.setattr(va, "value_snapshot", fake)
    monkeypatch.setattr(va, "_evidence", lambda *a: [])
    f = va.value_analyst(Request("Which of my stocks are cheap right now?", "r1", portfolio="p-abc"), None)
    assert f.stance == "neutral" and f.confidence == 0.5
    assert "Cheap: AAA at 12.0x, 40% below its own median of 20.0x." in f.summary
    assert "Expensive: BBB at 40.0x, 50% above its own median of 20.0x, 30% above its peers' 30.8x." in f.summary
    assert "No P/E for LOSS" in f.summary and "FUND (a fund)" in f.summary
    assert "p-abc" not in f.summary


def test_without_my_holdings_in_the_question_a_missing_ticker_is_still_asked_for():
    f = va.value_analyst(Request("Which stocks are cheap right now?", "r1", portfolio="p-abc"), None)
    assert f.confidence == 0.0 and "I need a ticker" in f.summary
    f = va.value_analyst(Request("Which of my stocks are cheap?", "r1"), None)        # no portfolio saved
    assert "I need a ticker" in f.summary



# --- WRDS mode: the value analyst's Yahoo prices stop at the extract's last day

def test_in_wrds_mode_yahoo_prices_are_cut_at_the_extracts_last_day(monkeypatch):
    import pandas as pd
    from datalayer import prices as dp, wrds_extract, wrds_session
    df = pd.DataFrame({"Close": [1.0, 2.0, 3.0]}, index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"]))
    monkeypatch.setattr(dp, "price_source", lambda: "wrds")
    monkeypatch.setattr(wrds_session, "coverage", lambda *a, **k: {"prices_through": "2026-12-02"})
    monkeypatch.setattr(wrds_extract, "_mapping_row", lambda d, t: {"ticker": t})
    assert list(dp.as_of_wrds_day(df, "AAPL").index.strftime("%Y-%m-%d")) == ["2026-12-01", "2026-12-02"]

    def not_in_extract(d, t):
        raise dp.DataUnavailable(t)
    monkeypatch.setattr(wrds_extract, "_mapping_row", not_in_extract)
    assert len(dp.as_of_wrds_day(df, "PLTR")) == 3          # every agent reads Yahoo for it, so no cut
    monkeypatch.setattr(dp, "price_source", lambda: "yahoo")
    monkeypatch.setattr(wrds_extract, "_mapping_row", lambda d, t: {"ticker": t})
    assert len(dp.as_of_wrds_day(df, "AAPL")) == 3          # Yahoo mode: unchanged
