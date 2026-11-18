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