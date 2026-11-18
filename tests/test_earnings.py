import pandas as pd
import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import earnings


class FakeTicker:
    def __init__(self, t):
        self.t = t

    def get_earnings_dates(self, limit):
        if self.t == "ZZZZ":
            return pd.DataFrame()
        idx = pd.to_datetime(["2020-01-01", "2999-01-01"]).tz_localize("America/New_York")
        return pd.DataFrame({"EPS Estimate": [1.0, 1.0]}, index=idx)


def test_splits_past_and_upcoming(tmp_path, monkeypatch):
    monkeypatch.setattr(earnings.yf, "Ticker", FakeTicker)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    out = earnings.get_earnings_dates("AAA", log=log)
    assert out["next_earnings_date"] == "2999-01-01"
    assert out["last_earnings_date"] == "2020-01-01"
    assert log.for_run(rid)[0]["status"] == "ok"


def test_empty_logs_error(tmp_path, monkeypatch):
    monkeypatch.setattr(earnings.yf, "Ticker", FakeTicker)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(earnings.DataUnavailable):
        earnings.get_earnings_dates("ZZZZ", log=log)
    assert log.for_run(rid)[0]["status"] == "error"