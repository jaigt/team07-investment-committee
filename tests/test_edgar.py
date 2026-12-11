import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import edgar

TICKERS = {"0": {"cik_str": 320193, "ticker": "AAA", "title": "Aaa Inc"},
           "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Brk"}}


def usd(start, end, val, form="10-K", filed="2025-11-01"):
    e = {"end": end, "val": val, "form": form, "filed": filed}
    if start:
        e["start"] = start
    return e


FACTS = {"facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [
        usd("2023-10-01", "2024-09-30", 990, filed="2024-11-01"),
        usd("2023-10-01", "2024-09-30", 1000, filed="2025-11-01"),   # restated
        usd("2024-10-01", "2025-09-30", 1200),
        usd("2025-07-01", "2025-09-30", 300),                        # quarter: skipped
        usd("2025-04-01", "2025-06-30", 280, form="10-Q")]}},        # 10-Q: skipped
    "NetIncomeLoss": {"units": {"USD": [
        usd("2023-10-01", "2024-09-30", 100, filed="2024-11-01"),
        usd("2024-10-01", "2025-09-30", 150)]}},
    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
        usd("2024-10-01", "2025-09-30", 200)]}},
    "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [
        usd("2024-10-01", "2025-09-30", 50)]}},
    "Assets": {"units": {"USD": [usd(None, "2025-09-30", 5000)]}},
}}}

SUBMISSIONS = {"filings": {"recent": {
    "form": ["8-K", "4", "10-Q", "10-K"],
    "filingDate": ["2026-11-02", "2026-10-30", "2026-08-01", "2025-11-01"],
    "reportDate": ["2026-11-02", "", "2026-06-30", "2025-09-30"],
    "accessionNumber": ["0000320193-26-000010", "0000320193-26-000009",
                        "0000320193-26-000008", "0000320193-25-000007"],
    "primaryDocument": ["a8k.htm", "form4.xml", "a10q.htm", "a10k.htm"]}}}


def fake_sec(extra):
    def _fake(url, cache_name, cache_dir=None):
        if "company_tickers" in url:
            return TICKERS
        for key, payload in extra.items():
            if key in url:
                return payload
        raise AssertionError(f"unexpected url {url}")
    return _fake


def test_cik_padded_and_dot_mapped(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({}))
    assert edgar.get_cik("aaa", str(tmp_path)) == "0000320193"
    assert edgar.get_cik("BRK.B", str(tmp_path)) == "0001067983"
    with pytest.raises(edgar.DataUnavailable):
        edgar.get_cik("7203.T", str(tmp_path))


def test_financials_raw_and_derived(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({"companyfacts": FACTS}))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    df = edgar.get_financials("AAA", log=log, cache_dir=str(tmp_path))
    assert len(df) == 2
    raw, derived = log.for_run(rid)
    assert raw["source"] == "sec_edgar" and raw["derived"] is False
    assert raw["output"]["fiscal_year_end"] == "2025-09-30"
    assert raw["output"]["revenue"] == 1200.0
    assert raw["output"]["prior_revenue"] == 1000.0      # restated value wins
    assert raw["output"]["operating_income"] is None
    assert derived["derived"] is True
    assert derived["output"]["revenue_growth"] == pytest.approx(0.2)
    assert derived["output"]["net_margin"] == pytest.approx(0.125)
    assert derived["output"]["free_cash_flow"] == pytest.approx(150.0)
    assert "operating_margin" not in derived["output"]


def test_foreign_filer_logged_error(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json",
                        fake_sec({"companyfacts": {"facts": {"ifrs-full": {}}}}))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(edgar.DataUnavailable):
        edgar.get_financials("AAA", log=log, cache_dir=str(tmp_path))
    row = log.for_run(rid)[0]
    assert row["status"] == "error" and "US-GAAP" in row["error"]


def test_unknown_ticker_logged_error(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({}))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(edgar.DataUnavailable):
        edgar.get_financials("7203.T", log=log, cache_dir=str(tmp_path))
    row = log.for_run(rid)[0]
    assert row["status"] == "error" and "7203.T" in row["error"]


def test_sic_read_from_submissions_and_unknown_when_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({"submissions": {**SUBMISSIONS, "sic": "6021"}}))
    assert edgar.get_sic("0000320193", str(tmp_path)) == 6021
    assert edgar.is_financial_sic(6021) and edgar.is_financial_sic(6799)
    assert not edgar.is_financial_sic(5999) and not edgar.is_financial_sic(6800) and not edgar.is_financial_sic(None)
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({"submissions": {**SUBMISSIONS, "sic": ""}}))
    assert edgar.get_sic("0000320193", str(tmp_path)) is None
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({}))               # fetch fails: unknown, not an error
    assert edgar.get_sic("0000320193", str(tmp_path)) is None


def test_filings_filtered_with_urls(tmp_path, monkeypatch):
    monkeypatch.setattr(edgar, "_sec_json", fake_sec({"submissions": SUBMISSIONS}))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    out = edgar.get_filings("AAA", log=log, cache_dir=str(tmp_path))
    assert [f["form"] for f in out] == ["8-K", "10-Q", "10-K"]
    assert out[0]["url"] == ("https://www.sec.gov/Archives/edgar/data/320193/"
                             "000032019326000010/a8k.htm")
    row = log.for_run(rid)[0]
    assert row["output"]["latest_10k_date"] == "2025-11-01"
    assert row["output"]["latest_8k_date"] == "2026-11-02"
