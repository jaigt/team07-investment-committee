import json

import pandas as pd
import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import wrds_extract as wx


def make_extract(tmp_path):
    d = tmp_path / "wrds"
    d.mkdir()
    pd.DataFrame({"ticker": ["AAA", "ETF"], "permno": [1, 2],
                  "issuernm": ["Aaa Inc", "Some Etf"],
                  "gvkey": ["000001", None]}).to_csv(d / "mapping.csv", index=False)
    pd.DataFrame({"permno": [1, 1, 1, 2],
                  "date": ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-02"],
                  "price": [100.0, 110.0, 99.0, 50.0],
                  "ret": [0.10, 0.10, -0.10, 0.01],
                  "ret_ex_div": [0.10, 0.10, -0.10, 0.01]}).to_csv(d / "returns.csv", index=False)
    pd.DataFrame({"gvkey": ["000001", "000001"],
                  "datadate": ["2024-09-30", "2025-09-30"],
                  "fyear": [2024, 2025], "curcd": ["USD", "USD"], "conm": ["AAA", "AAA"],
                  "sale": [1000e6, 1200e6], "revt": [1000e6, 1200e6],
                  "ni": [100e6, 150e6], "oiadp": [None, None],
                  "oancf": [180e6, 200e6], "capx": [40e6, 50e6],
                  "at": [4000e6, 5000e6], "seq": [1000e6, 1100e6],
                  "epsfx": [1.0, 1.5]}).to_csv(d / "fundamentals.csv", index=False)
    (d / "manifest.json").write_text(json.dumps({"extract_date": "2026-11-20"}))
    return str(d)


def test_returns_raw_and_derived(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    df = wx.get_wrds_returns("aaa", log=log, data_dir=d)
    assert len(df) == 3
    raw, derived = log.for_run(rid)
    assert raw["source"] == "wrds_extract" and raw["derived"] is False
    assert raw["output"]["last_price"] == 99.0
    assert raw["output"]["extract_date"] == "2026-11-20"
    assert derived["derived"] is True
    assert derived["output"]["cumulative_return"] == pytest.approx(1.1 * 1.1 * 0.9 - 1)


def test_fundamentals_raw_and_derived(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    df = wx.get_wrds_fundamentals("AAA", log=log, data_dir=d)
    assert len(df) == 2
    raw, derived = log.for_run(rid)
    assert raw["output"]["revenue"] == pytest.approx(1200e6)
    assert raw["output"]["prior_revenue"] == pytest.approx(1000e6)
    assert raw["output"]["operating_income"] is None
    assert derived["output"]["revenue_growth"] == pytest.approx(0.2)
    assert derived["output"]["net_margin"] == pytest.approx(0.125)
    assert derived["output"]["free_cash_flow"] == pytest.approx(150e6)
    assert "operating_margin" not in derived["output"]


def test_unknown_ticker_logged_error(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_returns("ZZZZ", log=log, data_dir=d)
    row = log.for_run(rid)[0]
    assert row["status"] == "error" and "ZZZZ" in row["error"]


def test_etf_has_no_fundamentals(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_fundamentals("ETF", log=log, data_dir=d)
    assert "No Compustat link" in log.for_run(rid)[0]["error"]


def test_missing_extract_logged_error(tmp_path):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_returns("AAA", log=log, data_dir=str(tmp_path / "nope"))
    row = log.for_run(rid)[0]
    assert row["status"] == "error" and "fetch_wrds_extract" in row["error"]

def add_volume_cap(d):
    r = pd.read_csv(f"{d}/returns.csv")
    r["volume"] = [1000, 2000, 3000, 4]
    r["cap_usd"] = [1e9, None, 3e9, 5e6]
    r.to_csv(f"{d}/returns.csv", index=False)


def test_prices_frame_shape_and_anchor(tmp_path):
    d = make_extract(tmp_path)
    add_volume_cap(d)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    df = wx.get_wrds_prices("AAA", log=log, data_dir=d)
    assert list(df.columns) == ["Close", "Price", "Volume", "Cap", "Open", "High", "Low"]
    assert df.index.is_monotonic_increasing and df.index.name == "Date"
    assert df["Close"].iloc[-1] == pytest.approx(99.0)               # last actual price
    assert df["Close"].pct_change().dropna().tolist() == pytest.approx([0.10, -0.10])
    assert df["Volume"].tolist() == [1000, 2000, 3000]
    assert pd.isna(df["Cap"].iloc[1]) and df["Cap"].iloc[2] == 3e9
    # slicing must not change values
    cut = wx.get_wrds_prices("AAA", start="2026-01-05", end="2026-01-06", log=log, data_dir=d)
    assert cut["Close"].tolist() == pytest.approx(df["Close"].iloc[1:].tolist())
    assert log.for_run(rid)[0]["source"] == "wrds_extract"


def test_prices_without_volume_columns_gives_nan(tmp_path):
    d = make_extract(tmp_path)
    df = wx.get_wrds_prices("AAA", log=SqliteToolLog(str(tmp_path / "t.db")), data_dir=d)
    assert df["Volume"].isna().all() and df["Cap"].isna().all()


def test_prices_unavailable(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_prices("ZZZZ", log=log, data_dir=d)
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_prices("AAA", log=log, data_dir=str(tmp_path / "nope"))
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_prices("AAA", start="2030-01-01", log=log, data_dir=d)


def test_missing_return_day_is_reported_not_dropped(tmp_path):
    d = make_extract(tmp_path)
    r = pd.read_csv(f"{d}/returns.csv")
    r.loc[1, "ret"] = None
    r.to_csv(f"{d}/returns.csv", index=False)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    wx.get_wrds_returns("AAA", log=log, data_dir=d)
    raw, derived = log.for_run(rid)
    assert raw["output"]["missing_return_dates"] == ["2026-01-05"]
    assert derived["output"]["cumulative_return"] is None and derived["output"]["complete"] is False


def test_annual_as_of_uses_filing_lag(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    # FY2025 ends 2025-09-30; with the 90-day lag it is available on 2025-12-29
    assert len(wx.get_wrds_fundamentals("AAA", log=log, data_dir=d, as_of="2025-12-28")) == 1
    assert len(wx.get_wrds_fundamentals("AAA", log=log, data_dir=d, as_of="2025-12-29")) == 2
    with pytest.raises(wx.DataUnavailable):
        wx.get_wrds_fundamentals("AAA", log=log, data_dir=d, as_of="2024-01-01")


def add_quarterly(d):
    pd.DataFrame({
        "gvkey": ["000001"] * 5,
        "datadate": ["2024-12-31", "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"],
        "fyearq": [2024, 2025, 2025, 2025, 2025], "fqtr": [4, 1, 2, 3, 4],
        "datafqtr": ["2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4"],
        "rdq": ["2025-02-10", "2025-05-05", None, "2025-11-04", None],
        "available_date": ["2025-02-10", "2025-05-05", "2025-08-29", "2025-11-04", "2026-03-01"],
        "available_basis": ["rdq", "rdq", "datadate+60d", "rdq", "datadate+60d"],
        "saleq": [10e6, 11e6, 12e6, 13e6, 14e6], "niq": [1e6] * 5, "oiadpq": [2e6] * 5,
        "oancfy": [40e6, 10e6, 25e6, 45e6, 70e6], "capxy": [8e6, 2e6, 4e6, 7e6, 9e6],
        "atq": [100e6] * 5, "seqq": [50e6] * 5, "epsfxq": [0.1] * 5, "cheq": [5e6] * 5,
        "dlcq": [1e6] * 5, "dlttq": [9e6] * 5, "cshoq": [100e6] * 5, "dvpsxq": [0.05] * 5,
    }).to_csv(f"{d}/fundamentals_q.csv", index=False)


def test_quarterly_as_of_hides_unreported_quarters(tmp_path):
    d = make_extract(tmp_path)
    add_quarterly(d)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    # Q2 2025 ended 6/30 but reported 8/29; on 8/1 only Q4 2024 and Q1 2025 were known
    df = wx.get_wrds_fundamentals_q("AAA", as_of="2025-08-01", log=log, data_dir=d)
    assert [x.strftime("%Y-%m-%d") for x in df.index] == ["2024-12-31", "2025-03-31"]
    full = wx.get_wrds_fundamentals_q("AAA", log=log, data_dir=d)
    assert len(full) == 5 and full["available_basis"].iloc[-1] == "datadate+60d"
    assert (pd.to_datetime(full["available_date"]) > full.index).all()
    for c in ("cash", "short_term_debt", "long_term_debt", "shares_outstanding", "dividends_per_share"):
        assert full[c].notna().all()
    # year-to-date cash flow becomes single quarters; first quarter of a year is as stored
    assert full["operating_cash_flow"].iloc[1:].tolist() == [10e6, 15e6, 20e6, 25e6]
    assert full["capex"].iloc[1:].tolist() == [2e6, 2e6, 3e6, 2e6]
    assert pd.isna(full["operating_cash_flow"].iloc[0])   # 2024 Q4 with no Q3 row cannot be undone


def add_secd(d, rows, ticker="AAA"):
    """rows: [(date, adj_price, price_raw)] -- the first is the shared day with CRSP."""
    pd.DataFrame({"ticker": ticker, "date": [r[0] for r in rows], "adj_price": [r[1] for r in rows],
                  "price_raw": [r[2] for r in rows], "volume": 1000.0,
                  "adj_open": [r[1] * 0.99 for r in rows], "adj_high": [r[1] * 1.02 for r in rows],
                  "adj_low": [r[1] * 0.97 for r in rows]}).to_csv(f"{d}/prices_comp_secd.csv", index=False)


def test_secd_days_continue_the_crsp_series_without_a_jump(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    before = wx.get_wrds_prices("AAA", log=log, data_dir=d)
    # secd lives on its own scale (here 10x): the shared day is CRSP's last day, 2026-01-06
    add_secd(d, [("2026-01-06", 990.0, 99.0), ("2026-01-07", 1089.0, 108.9), ("2026-01-08", 1089.0, 108.9)])
    after = wx.get_wrds_prices("AAA", log=log, data_dir=d)
    assert list(after.index[-2:].strftime("%Y-%m-%d")) == ["2026-01-07", "2026-01-08"]
    assert after["Close"].iloc[:len(before)].tolist() == before["Close"].tolist()
    last = before["Close"].iloc[-1]
    assert after["Close"].iloc[-2] == pytest.approx(last * 1.10) and after["Price"].iloc[-1] == pytest.approx(108.9)
    assert after["Low"].iloc[-1] == pytest.approx(after["Close"].iloc[-1] * 0.97)


def test_secd_days_carry_the_last_crsp_market_cap(tmp_path):
    d = make_extract(tmp_path)
    add_volume_cap(d)                                                  # CRSP cap is 3e9 on its last day
    log = SqliteToolLog(str(tmp_path / "t.db"))
    add_secd(d, [("2026-01-06", 990.0, 99.0), ("2026-01-07", 1089.0, 108.9), ("2026-01-08", 1089.0, 108.9)])
    after = wx.get_wrds_prices("AAA", log=log, data_dir=d)
    assert after["Cap"].iloc[-3:].tolist() == [3e9, 3e9, 3e9]
    (tmp_path / "nocap").mkdir()
    d2 = make_extract(tmp_path / "nocap")                              # no cap anywhere: stays empty, no error
    add_secd(d2, [("2026-01-06", 990.0, 99.0), ("2026-01-07", 1089.0, 108.9)])
    assert wx.get_wrds_prices("AAA", log=log, data_dir=d2)["Cap"].isna().all()


def test_secd_without_the_shared_day_or_the_ticker_is_not_joined(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    n = len(wx.get_wrds_prices("AAA", log=log, data_dir=d))
    add_secd(d, [("2026-01-07", 1089.0, 108.9)])                       # no 2026-01-06 row to link on
    assert len(wx.get_wrds_prices("AAA", log=log, data_dir=d)) == n
    add_secd(d, [("2026-01-06", 990.0, 99.0), ("2026-01-07", 1089.0, 108.9)], ticker="ZZZ")
    assert len(wx.get_wrds_prices("AAA", log=log, data_dir=d)) == n


def test_open_high_low_are_scaled_like_the_close_and_empty_when_the_extract_has_none(tmp_path):
    d = make_extract(tmp_path)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    assert wx.get_wrds_prices("AAA", log=log, data_dir=d)[["Open", "High", "Low"]].isna().all().all()
    r = pd.read_csv(f"{d}/returns.csv")
    r["open"], r["high"], r["low"] = r["price"] * 0.98, r["price"] * 1.03, r["price"] * 0.95
    r.to_csv(f"{d}/returns.csv", index=False)
    out = wx.get_wrds_prices("AAA", log=log, data_dir=d)
    assert (out["High"] / out["Close"]).round(6).eq(1.03).all() and (out["Low"] / out["Close"]).round(6).eq(0.95).all()
