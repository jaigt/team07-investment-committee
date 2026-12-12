import pandas as pd
import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import prices


class FakeTicker:
    def __init__(self, t):
        self.t = t

    def history(self, period, auto_adjust):
        if self.t == "ZZZZ":
            return pd.DataFrame()
        idx = pd.date_range("2026-01-01", periods=3, freq="D", tz="America/New_York")
        return pd.DataFrame({"Open": [1.0, 2.0, 3.0], "High": [1.0, 2.0, 3.0],
                             "Low": [1.0, 2.0, 3.0], "Close": [100.0, 110.0, 121.0],
                             "Volume": [1, 1, 1]}, index=idx)


def test_ok_logs_raw_and_derived(tmp_path, monkeypatch):
    monkeypatch.setattr(prices.yf, "Ticker", FakeTicker)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    prices.get_prices("AAA", log=log, cache_dir=str(tmp_path))
    rows = log.for_run(rid)
    assert rows[0]["tool"] == "get_prices" and rows[0]["derived"] is False
    assert rows[0]["output"]["last_close"] == 121.0
    assert rows[1]["derived"] is True
    assert rows[1]["output"]["period_return"] == pytest.approx(0.21)


def test_empty_ticker_logs_error(tmp_path, monkeypatch):
    monkeypatch.setattr(prices.yf, "Ticker", FakeTicker)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(prices.DataUnavailable):
        prices.get_prices("ZZZZ", log=log, cache_dir=str(tmp_path))
    rows = log.for_run(rid)
    assert rows[0]["status"] == "error"
    assert "ZZZZ" in rows[0]["error"]


def test_dividend_adjustment_is_undone_exactly():
    days = pd.bdate_range("2025-01-01", periods=6)
    raw = pd.Series([100.0, 101.0, 99.0, 98.0, 97.0, 96.0], index=days)
    divs = pd.Series([0.0, 0.0, 2.0, 0.0, 1.0, 0.0], index=days)   # ex-dates on days 2 and 4
    adj, factor = raw.copy(), 1.0
    for i in range(len(days) - 1, -1, -1):   # yfinance: each day before an ex-date times 1 - D / raw close that day
        adj.iloc[i] = raw.iloc[i] * factor
        if i and divs.iloc[i]:
            factor *= 1 - divs.iloc[i] / raw.iloc[i - 1]
    df = pd.DataFrame({"Close": adj, "Dividends": divs})
    assert adj.iloc[0] < raw.iloc[0]
    assert prices.unadjusted_closes(df).tolist() == pytest.approx(raw.tolist())
    assert prices.unadjusted_closes(df[["Close"]]) is None          # no dividend column: cannot undo it


def _adjusted(raw, divs):
    adj, factor = list(raw), 1.0
    for i in range(len(raw) - 1, -1, -1):
        adj[i] = raw[i] * factor
        if i and divs[i]:
            factor *= 1 - divs[i] / raw[i - 1]
    return adj


def test_a_missing_ex_date_close_keeps_its_dividend():
    days = pd.bdate_range("2025-01-01", periods=4)
    adj = _adjusted([100.0, 200.0, 190.0, 195.0], [0, 0, 10.0, 0])
    adj[2] = float("nan")
    df = pd.DataFrame({"Close": adj, "Dividends": [0, 0, 10.0, 0]}, index=days)
    out = prices.unadjusted_closes(df)
    assert out.index.tolist() == [days[0], days[1], days[3]]
    assert out.tolist() == pytest.approx([100.0, 200.0, 195.0])


def test_a_missing_close_before_an_ex_date_cannot_be_inverted():
    days = pd.bdate_range("2025-01-01", periods=4)
    adj = _adjusted([100.0, 200.0, 190.0, 195.0], [0, 0, 10.0, 0])
    adj[1] = float("nan")
    df = pd.DataFrame({"Close": adj, "Dividends": [0, 0, 10.0, 0]}, index=days)
    assert prices.unadjusted_closes(df) is None


def test_dividends_are_kept_in_the_cached_frame(tmp_path, monkeypatch):
    class WithDividends(FakeTicker):
        def history(self, period, auto_adjust):
            df = super().history(period, auto_adjust)
            df["Dividends"], df["Stock Splits"] = 0.0, 0.0
            return df
    monkeypatch.setattr(prices.yf, "Ticker", WithDividends)
    df = prices.get_prices("AAA", log=SqliteToolLog(str(tmp_path / "t.db")), cache_dir=str(tmp_path))
    assert {"Dividends", "Stock Splits"} <= set(df.columns)
