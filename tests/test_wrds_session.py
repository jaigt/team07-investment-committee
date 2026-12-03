"""WRDS login, refresh and price-source switch. A fake database stands in for WRDS; no network, no real login."""
import importlib.util
import json
import pathlib
import time

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import api
from common.sqlite_log import SqliteToolLog
from datalayer import prices, source, wrds_session as ws

SECRET = "hunter2-very-secret"


class FakeDb:
    """What the extractor needs from a connection; answers the comp.secd query with a fixed frame."""

    def __init__(self, fail=None):
        self.fail, self.closed, self.queries = fail, False, []

    def _clean(self, e):
        return str(e).replace(SECRET, "***")

    def describe_table(self, library, table):
        return pd.DataFrame({"name": ["gvkey", "iid", "datadate", "prccd", "ajexdi", "trfd", "cshtrd", "prcod", "prchd", "prcld"]})

    def raw_sql(self, sql):
        self.queries.append(sql)
        if self.fail:
            raise RuntimeError(self.fail)
        return pd.DataFrame({"ticker": ["AAA"] * 3, "gvkey": ["000001"] * 3, "iid": ["01"] * 3,
                             "datadate": ["2026-01-06", "2026-01-07", "2026-01-08"],
                             "prccd": [99.0, 108.9, 110.0], "ajexdi": [1.0] * 3, "trfd": [1.0] * 3,
                             "cshtrd": [1000.0] * 3, "prcod": [98.0] * 3, "prchd": [101.0] * 3, "prcld": [97.0] * 3})

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setattr(ws, "_login", None)
    monkeypatch.setattr(ws, "_refresh", {"running": False, "started": None, "finished": None, "ok": None, "message": None, "full": None})
    monkeypatch.delenv("WRDS_USERNAME", raising=False)
    monkeypatch.delenv("WRDS_PASSWORD", raising=False)
    monkeypatch.setattr(source, "_prices", "yahoo")


@pytest.fixture
def extract_dir(tmp_path):
    d = tmp_path / "wrds"
    d.mkdir()
    pd.DataFrame({"ticker": ["AAA"], "permno": [1], "issuernm": ["Aaa"], "gvkey": ["000001"]}).to_csv(d / "mapping.csv", index=False)
    pd.DataFrame({"permno": [1, 1, 1], "date": ["2026-01-02", "2026-01-05", "2026-01-06"], "price": [100.0, 110.0, 99.0],
                  "ret": [0.1, 0.1, -0.1], "ret_ex_div": [0.1, 0.1, -0.1], "open": [99.0, 109.0, 98.0],
                  "high": [101.0, 111.0, 100.0], "low": [98.0, 108.0, 97.0]}).to_csv(d / "returns.csv", index=False)
    (d / "manifest.json").write_text(json.dumps({"extract_date": "2026-01-06", "returns_last_date": "2026-01-06",
                                                 "start": "2025-01-01", "end": "2026-01-06", "tickers_requested": ["AAA"],
                                                 "tables": ["crspq.dsf_v2"], "secd": None}))
    return str(d)


def opener_for(db):
    return lambda creds: db


# ---- login ----

def test_connect_checks_the_login_and_keeps_it_in_memory_only(monkeypatch):
    db = FakeDb()
    monkeypatch.setattr(ws, "_open", opener_for(db))
    out = ws.connect("me", SECRET)
    assert out["connected"] and out["username"] == "me" and db.closed
    assert SECRET not in json.dumps(out)


def test_a_failed_login_says_why_without_the_password(monkeypatch):
    class Bad(FakeDb):
        def raw_sql(self, sql):
            raise RuntimeError(f"password authentication failed for user me ({SECRET})")
    monkeypatch.setattr(ws, "_open", opener_for(Bad()))
    with pytest.raises(ws.WrdsError) as e:
        ws.connect("me", SECRET)
    assert SECRET not in str(e.value) and "authentication failed" in str(e.value) and not ws.status()["connected"]


def test_disconnect_forgets_the_login(monkeypatch):
    monkeypatch.setattr(ws, "_open", opener_for(FakeDb()))
    ws.connect("me", SECRET)
    assert ws.disconnect()["connected"] is False


def test_environment_variables_count_as_a_login(monkeypatch):
    monkeypatch.setenv("WRDS_USERNAME", "me"); monkeypatch.setenv("WRDS_PASSWORD", SECRET)
    s = ws.status()
    assert s["connected"] and s["from_environment"] and SECRET not in json.dumps(s)


# ---- refresh ----

def test_refresh_without_a_login_is_refused(extract_dir):
    with pytest.raises(ws.WrdsError, match="Connect to WRDS first"):
        ws.start_refresh(data_dir=extract_dir)


def test_a_quick_refresh_adds_the_secd_days_and_updates_the_manifest(monkeypatch, extract_dir):
    monkeypatch.setattr(ws, "_login", ("me", SECRET))
    out = ws.start_refresh(data_dir=extract_dir, opener=opener_for(FakeDb()), background=False)
    assert out["refresh"]["ok"] and "2026-01-08" in out["refresh"]["message"]
    assert out["extract"]["secd_last"] == "2026-01-08" and out["extract"]["prices_through"] == "2026-01-08"
    secd = pd.read_csv(f"{extract_dir}/prices_comp_secd.csv")
    assert {"adj_open", "adj_high", "adj_low"} <= set(secd.columns) and len(secd) == 3


def test_a_failed_refresh_reports_the_error_and_closes_the_connection(monkeypatch, extract_dir):
    monkeypatch.setattr(ws, "_login", ("me", SECRET))
    db = FakeDb(fail=f"server closed the connection ({SECRET})")
    out = ws.start_refresh(data_dir=extract_dir, opener=opener_for(db), background=False)
    assert out["refresh"]["ok"] is False and SECRET not in json.dumps(out) and db.closed and not out["refresh"]["running"]


def test_only_one_refresh_runs_at_a_time(monkeypatch, extract_dir):
    monkeypatch.setattr(ws, "_login", ("me", SECRET))
    ws._refresh["running"] = True
    with pytest.raises(ws.WrdsError, match="already running"):
        ws.start_refresh(data_dir=extract_dir, opener=opener_for(FakeDb()), background=False)


# ---- the price source ----

def test_wrds_prices_come_back_in_yahoos_shape_and_are_logged_as_wrds(monkeypatch, extract_dir, tmp_path):
    from datalayer import wrds_extract as wx
    monkeypatch.setattr(wx, "DATA_DIR", extract_dir)
    real = wx.get_wrds_prices
    monkeypatch.setattr(wx, "get_wrds_prices", lambda t, **k: real(t, data_dir=extract_dir, **k))
    from common.sqlite_log import use_run
    use_run("r1")
    log = SqliteToolLog(str(tmp_path / "t.db"))
    df = prices.get_prices("AAA", "1y", log, source="wrds")
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"] and len(df) == 3
    row = [r for r in log.for_run("r1") if r["tool"] == "get_prices"][-1]
    assert row["source"] == "wrds_extract" and row["output"]["end_date"] == "2026-01-06"


def test_an_unknown_ticker_falls_back_to_yahoo(monkeypatch, extract_dir, tmp_path):
    from datalayer import wrds_extract as wx
    real = wx.get_wrds_prices
    monkeypatch.setattr(wx, "get_wrds_prices", lambda t, **k: real(t, data_dir=extract_dir, **k))
    monkeypatch.setattr(prices, "_download", lambda t, p, c: pd.DataFrame({"Close": [1.0, 2.0]}, index=pd.bdate_range("2026-01-01", periods=2)))
    df = prices.get_prices("ZZZ", "1y", SqliteToolLog(str(tmp_path / "t.db")), source="wrds")
    assert list(df["Close"]) == [1.0, 2.0]


def test_period_starts_count_back_from_the_last_day():
    last = pd.Timestamp("2026-11-30")
    assert prices._period_start("1y", last) == last - pd.DateOffset(days=366)
    assert prices._period_start("5d", last) == last - pd.DateOffset(days=5)
    assert prices._period_start("ytd", last) == pd.Timestamp("2026-01-01") and prices._period_start("max", last) is None


def test_the_source_setting_rejects_anything_but_yahoo_or_wrds():
    assert source.set_price_source("WRDS") == "wrds"
    with pytest.raises(ValueError):
        source.set_price_source("bloomberg")


# ---- the API ----

@pytest.fixture
def client(tmp_path):
    return TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "t.db"))))


def test_api_connect_status_source_and_disconnect(client, monkeypatch):
    monkeypatch.setattr(ws, "_open", opener_for(FakeDb()))
    assert client.get("/wrds/status").json()["connected"] is False
    r = client.post("/wrds/connect", json={"username": "me", "password": SECRET})
    assert r.status_code == 200 and r.json()["connected"] and SECRET not in r.text
    assert client.post("/settings/price-source", json={"source": "wrds"}).json()["price_source"] == "wrds"
    assert client.post("/wrds/disconnect").json()["connected"] is False


def test_api_bad_login_is_a_400_that_does_not_echo_the_password(client, monkeypatch):
    class Bad(FakeDb):
        def raw_sql(self, sql):
            raise RuntimeError("password authentication failed")
    monkeypatch.setattr(ws, "_open", opener_for(Bad()))
    r = client.post("/wrds/connect", json={"username": "me", "password": SECRET})
    assert r.status_code == 400 and SECRET not in r.text


def test_api_validation_errors_do_not_echo_the_password(client):
    r = client.post("/wrds/connect", json={"username": "", "password": SECRET, "extra": 1})
    assert r.status_code == 422 and SECRET not in r.text


def test_api_refuses_wrds_changes_from_another_machine_without_an_api_key(tmp_path):
    c = TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "t.db"))), client=("203.0.113.9", 5000))
    assert c.post("/wrds/connect", json={"username": "me", "password": SECRET}).status_code == 403
    assert c.post("/settings/price-source", json={"source": "wrds"}).status_code == 403
    assert c.get("/wrds/status").status_code == 200       # reading the status is fine


def test_api_refresh_without_a_login_is_a_400(client):
    assert client.post("/wrds/refresh", json={}).status_code == 400


def test_api_conflict_check_toggle_status_and_guard(client, tmp_path):
    import statcheck
    try:
        r = client.get("/settings/conflict-check").json()
        assert r["enabled"] is False and r["source"] == "off" and r["factor"] == 0.5
        assert {h["horizon"] for h in r["evidence"]["horizons"]} == {"short", "medium", "long"}
        assert client.post("/settings/conflict-check", json={"enabled": True}).json()["enabled"] is True
        assert statcheck.enabled() and client.get("/settings/conflict-check").json()["source"] == "app"
        assert client.post("/settings/conflict-check", json={"enabled": False}).json()["enabled"] is False
        assert client.post("/settings/conflict-check", json={"enabled": "maybe"}).status_code == 422
        other = TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "o.db"))), client=("203.0.113.9", 5000))
        assert other.post("/settings/conflict-check", json={"enabled": True}).status_code == 403
        assert other.get("/settings/conflict-check").status_code == 200
    finally:
        statcheck.set_override(None)
