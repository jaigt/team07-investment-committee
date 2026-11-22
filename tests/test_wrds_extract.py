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