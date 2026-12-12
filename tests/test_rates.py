import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import rates


class FakeResp:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_percent_to_fraction_and_missing_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "k" * 32)
    payload = {"observations": [
        {"date": "2026-11-11", "value": "5.00"},
        {"date": "2026-11-12", "value": "."},
        {"date": "2026-11-13", "value": "5.15"}]}
    monkeypatch.setattr(rates.requests, "get", lambda *a, **k: FakeResp(payload))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    df = rates.get_rates("DGS10", log=log, cache_dir=tmp_path)
    assert len(df) == 2
    out = log.for_run(rid)[0]["output"]
    assert out["latest_value"] == pytest.approx(0.0515)
    assert out["end_date"] == "2026-11-13"


def test_key_never_logged_on_error(tmp_path, monkeypatch):
    key = "k" * 32
    monkeypatch.setenv("FRED_API_KEY", key)

    def boom(*a, **k):
        raise RuntimeError(f"failed: https://x?api_key={key}")

    monkeypatch.setattr(rates.requests, "get", boom)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(rates.DataUnavailable):
        rates.get_rates("DGS10", log=log, cache_dir=tmp_path)
    row = log.for_run(rid)[0]
    assert row["status"] == "error"
    assert key not in row["error"]
    assert key not in str(row["args"])
