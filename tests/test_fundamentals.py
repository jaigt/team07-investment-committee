import pytest

from datalayer import edgar
from datalayer.fundamentals import get_fundamentals, ttm_parts, ttm_value


def eps(start, end, val, form, filed):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed}


FY = eps("2025-01-01", "2025-12-31", 4.0, "10-K", "2026-02-01")
FY_A = eps("2025-01-01", "2025-12-31", 8.0, "10-K/A", "2026-02-01")        # same-day correction
YTD = eps("2026-01-01", "2026-06-30", 3.0, "10-Q", "2026-08-01")
YTD_A = eps("2026-01-01", "2026-06-30", 3.5, "10-Q/A", "2026-08-01")
PRIOR = eps("2025-01-01", "2025-06-30", 1.5, "10-Q", "2026-08-01")


@pytest.mark.parametrize("annual", [[FY, FY_A], [FY_A, FY]])
def test_a_same_day_10k_amendment_wins_in_both_ttm_and_the_annual_series(annual):
    entries = [*annual, YTD, PRIOR]
    assert ttm_value(ttm_parts(entries, "2025-12-31")) == pytest.approx(9.5)       # 8 + 3 - 1.5
    _, series = edgar._annual_filed({"EPS": {"units": {"USD/shares": entries}}}, ["EPS"], "USD/shares", True)
    assert series["2025-12-31"] == ("2026-02-01", 8.0)


@pytest.mark.parametrize("quarters", [[YTD, YTD_A], [YTD_A, YTD]])
def test_a_same_day_10q_amendment_wins(quarters):
    assert ttm_value(ttm_parts([FY, *quarters, PRIOR], "2025-12-31")) == pytest.approx(4.0 + 3.5 - 1.5)


def test_reporting_currency_counts_distinct_full_years_only():
    from datalayer.fundamentals import IFRS_TAXONOMY, reporting_currency

    def fact(start, end, val):
        return {"start": start, "end": end, "val": val, "form": "20-F", "filed": "2026-04-15"}
    twd = [fact(f"{y}-01-01", f"{y}-12-31", 1e12) for y in (2024, 2025)]
    usd_quarters = [fact("2025-10-01", "2025-12-31", 1e10)] * 5        # one quarter repeated in five filings
    ns = {"Revenue": {"units": {"TWD": twd, "USD": usd_quarters}},
          "ProfitLossAttributableToOwnersOfParent": {"units": {"TWD": twd, "USD": usd_quarters}}}
    assert reporting_currency(ns, IFRS_TAXONOMY) == ("TWD", "20-F")
    usd_year = [fact("2025-01-01", "2025-12-31", 3e10)] * 4              # a convenience translation, repeated
    ns["Revenue"]["units"]["USD"] = usd_year
    ns["ProfitLossAttributableToOwnersOfParent"]["units"]["USD"] = usd_year
    assert reporting_currency(ns, IFRS_TAXONOMY)[0] == "TWD"


def test_a_later_filing_still_beats_a_same_day_amendment():
    later = eps("2025-01-01", "2025-12-31", 5.0, "10-K", "2026-03-01")
    assert ttm_value(ttm_parts([FY_A, later, YTD, PRIOR], "2025-12-31")) == pytest.approx(6.5)


def test_a_redomiciled_company_reads_annual_figures_from_its_predecessor(monkeypatch, tmp_path):
    def fact(start, end, val, form, filed):
        return {"start": start, "end": end, "val": val, "form": form, "filed": filed}

    def gaap(revenue, eps_entries):
        return {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": revenue}},
            "EarningsPerShareDiluted": {"units": {"USD/shares": eps_entries}}}}}

    new, old = "0002115436", edgar.ANNUAL_PREDECESSORS["0002115436"]
    pages = {
        "sec_tickers": {"0": {"ticker": "XOM", "cik_str": int(new), "title": "ExxonMobil Holdings Corp"}},
        f"sec_facts_{old}": gaap([fact("2025-01-01", "2025-12-31", 300.0, "10-K", "2026-02-20")],
                                 [fact("2025-01-01", "2025-12-31", 6.0, "10-K", "2026-02-20")]),
        f"sec_facts_{new}": gaap([fact("2026-01-01", "2026-09-30", 240.0, "10-Q", "2026-11-02")],
                                 [fact("2026-01-01", "2026-09-30", 5.0, "10-Q", "2026-11-02"),
                                  fact("2025-01-01", "2025-09-30", 4.0, "10-Q", "2026-11-02")]),
        f"sec_submissions_{new}": {"sic": "2911"},
    }
    monkeypatch.setattr(edgar, "_sec_json", lambda url, name, cache_dir=None: pages[name])
    from common.sqlite_log import SqliteToolLog
    fin = get_fundamentals("XOM", log=SqliteToolLog(str(tmp_path / "t.db")))
    assert fin["metrics"]["revenue"][0] == {"period_end": "2025-12-31", "value": 300.0, "source_concept": "Revenues"}
    assert ttm_value(fin["ttm"]["eps_diluted"]) == 7.0
    assert pages[f"sec_facts_{new}"]["facts"]["us-gaap"]["Revenues"]["units"]["USD"][0]["form"] == "10-Q"
