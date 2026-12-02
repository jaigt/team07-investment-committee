import pytest
from fastapi.testclient import TestClient

import api
from common.sqlite_log import SqliteToolLog
from datalayer import broker

CSV = "ticker,shares,cost_basis\nAAPL,10,150\nmsft,5,\n"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEFER_DATA", "mock")
    for k in ("ALPACA_KEY_ID", "ALPACA_SECRET_KEY"):
        monkeypatch.delenv(k, raising=False)
    return TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "t.db"))))


def test_a_csv_is_saved_and_read_back(client):
    r = client.post("/portfolio", json={"name": "p-abc123", "csv": CSV})
    assert r.status_code == 200
    assert [(p["ticker"], p["shares"], p["cost_basis"]) for p in r.json()["positions"]] == [("AAPL", 10.0, 150.0), ("MSFT", 5.0, None)]
    assert client.get("/portfolio/p-abc123").json()["positions"][1]["ticker"] == "MSFT"


def test_saving_again_replaces_the_old_positions(client):
    client.post("/portfolio", json={"name": "p-abc123", "csv": CSV})
    client.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares\nKO,3\n"})
    assert [p["ticker"] for p in client.get("/portfolio/p-abc123").json()["positions"]] == ["KO"]


@pytest.mark.parametrize("name", ["demo", "default", "ab", "has space", "x" * 41, "a/b"])
def test_bad_or_reserved_names_are_refused_on_save(client, name):
    assert client.post("/portfolio", json={"name": name, "csv": CSV}).status_code in (404, 422)


def test_a_csv_with_problems_is_a_422_that_says_why(client):
    r = client.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares\nAAPL,-2\n"})
    assert r.status_code == 422 and "AAPL" in r.json()["detail"]
    assert client.post("/portfolio", json={"name": "p-abc123", "csv": "a,b\n1,2\n"}).status_code == 422


def test_a_ticker_that_is_not_one_is_refused(client):
    r = client.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares\nAAPL,1\nhttp://x/y?z,2\n"})
    assert r.status_code == 422 and "row 3" in r.json()["detail"]
    assert client.get("/portfolio/p-abc123").status_code == 404


def test_a_portfolio_is_capped_at_200_positions(client):
    rows = "".join(f"T{i},1\n" for i in range(201))
    r = client.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares\n" + rows})
    assert r.status_code == 422 and "200" in r.json()["detail"]
    assert client.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares\n" + rows[:-len("T200,1\n")]}).status_code == 200


@pytest.mark.parametrize("typed", [
    "AAPL,10,150\nMSFT,5\n",                       # no header row
    "AAPL 10 150\nMSFT 5\n",                       # spaces
    "AAPL\t10\t$150\nMSFT\t5\n",                   # pasted from a spreadsheet
    "Symbol,Quantity,Cost\nAAPL,10,$150\n\nMSFT,5,\n",
])
def test_holdings_typed_by_hand_are_accepted(client, typed):
    r = client.post("/portfolio", json={"name": "p-abc123", "csv": typed})
    assert r.status_code == 200, r.json()
    assert [(p["ticker"], p["shares"], p["cost_basis"]) for p in r.json()["positions"]] == [("AAPL", 10.0, 150.0), ("MSFT", 5.0, None)]


def test_tickers_typed_without_shares_say_what_is_missing(client):
    r = client.post("/portfolio", json={"name": "p-abc123", "csv": "AAPL\nMSFT\n"})
    assert r.status_code == 422 and "shares for AAPL" in r.json()["detail"]


def test_an_unknown_portfolio_is_a_404(client):
    assert client.get("/portfolio/p-nothing").status_code == 404


def test_sync_without_keys_is_refused_and_health_lists_no_brokers(client):
    assert client.get("/health").json()["brokers"] == []
    r = client.post("/portfolio/sync", json={"name": "p-abc123", "provider": "alpaca"})
    assert r.status_code == 502 and "not set up" in r.json()["detail"]


def test_sync_saves_broker_positions_and_never_echoes_the_keys(client, monkeypatch):
    monkeypatch.setenv("ALPACA_KEY_ID", "PKTESTSECRETKEY123456")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "shhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhh")
    monkeypatch.setattr(broker, "_alpaca", lambda *a: [{"ticker": "NVDA", "shares": 4.0, "cost_basis": 100.0}])
    assert client.get("/health").json()["brokers"] == ["alpaca"]
    r = client.post("/portfolio/sync", json={"name": "p-abc123", "provider": "alpaca"})
    assert r.status_code == 200 and r.json()["positions"][0]["ticker"] == "NVDA"
    assert "PKTEST" not in r.text


def test_alpaca_positions_are_read_long_only_and_errors_hide_the_url(monkeypatch):
    class Res:
        status_code, ok = 200, True
        def json(self): return [{"symbol": "aapl", "qty": "2", "avg_entry_price": "10.5", "side": "long"},
                                {"symbol": "TSLA", "qty": "-1", "avg_entry_price": "5", "side": "short"}]
    monkeypatch.setattr(broker.requests, "get", lambda *a, **k: Res())
    monkeypatch.setenv("ALPACA_KEY_ID", "k"); monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    assert broker.fetch_positions("alpaca") == [{"ticker": "AAPL", "shares": 2.0, "cost_basis": 10.5}]

    def boom(*a, **k): raise broker.requests.ConnectionError("https://paper-api.alpaca.markets/v2/positions?secret")
    monkeypatch.setattr(broker.requests, "get", boom)
    with pytest.raises(broker.BrokerError) as e:
        broker.fetch_positions("alpaca")
    assert "http" not in str(e.value)


def _fake_alpaca(monkeypatch, seen):
    class Res:
        status_code, ok = 200, True
        def json(self): return [{"symbol": "KO", "qty": "7", "avg_entry_price": "60", "side": "long"}]
    def get(url, **kw):
        seen.append((url, kw["headers"]))
        return Res()
    monkeypatch.setattr(broker.requests, "get", get)


KEY, SECRET = "PKUSERKEY1234567890", "usersecretusersecretusersecret123456"


def test_a_users_own_keys_are_used_once_and_never_stored_logged_or_echoed(client, tmp_path, monkeypatch):
    seen = []
    _fake_alpaca(monkeypatch, seen)
    monkeypatch.setenv("ALPACA_BASE_URL", "https://evil.example.com")      # must not be used with a caller's keys
    r = client.post("/portfolio/sync", json={"name": "p-abc123", "provider": "alpaca", "key_id": KEY, "secret": SECRET})
    assert r.status_code == 200 and r.json()["positions"][0]["ticker"] == "KO"
    assert seen[0][0] == "https://paper-api.alpaca.markets/v2/positions"
    assert seen[0][1]["APCA-API-KEY-ID"] == KEY
    assert KEY not in r.text and SECRET not in r.text
    dump = b"".join(f.read_bytes() for f in tmp_path.iterdir())
    assert KEY.encode() not in dump and SECRET.encode() not in dump


def test_a_bad_request_does_not_echo_pasted_keys(client):
    r = client.post("/portfolio/sync", json={"name": "p-abc123", "provider": "nope", "key_id": KEY, "secret": SECRET})
    assert r.status_code == 422 and KEY not in r.text and SECRET not in r.text
    r = client.post("/portfolio/sync", json={"name": "p-abc123", "provider": "alpaca", "key_id": KEY, "extra": SECRET})
    assert r.status_code == 422 and KEY not in r.text and SECRET not in r.text


def test_one_key_without_the_other_is_refused(client):
    r = client.post("/portfolio/sync", json={"name": "p-abc123", "provider": "alpaca", "key_id": KEY})
    assert r.status_code == 502 and "both" in r.json()["detail"] and KEY not in r.text


def test_reading_a_portfolio_on_a_live_server_adds_prices_value_weight_and_gain(tmp_path, monkeypatch):
    import pandas as pd
    monkeypatch.setenv("BRIEFER_DATA", "mock")
    live = TestClient(api.create_app(mock=False, log=SqliteToolLog(str(tmp_path / "live.db"))))
    live.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares,cost_basis\nAAPL,10,100\nKO,10,\n"})
    fake = {"AAPL": 150.0, "KO": 50.0}
    monkeypatch.setattr(api.prices, "get_prices",
                        lambda t, period, log=None: pd.DataFrame({"Close": [fake[t] - 1, fake[t]]}))
    got = {p["ticker"]: p for p in live.get("/portfolio/p-abc123").json()["positions"]}
    assert got["AAPL"]["last_price"] == 150.0 and got["AAPL"]["market_value"] == 1500.0
    assert got["AAPL"]["gain_pct"] == 0.5 and got["KO"]["gain_pct"] is None
    assert abs(got["AAPL"]["weight"] - 0.75) < 1e-9 and abs(got["KO"]["weight"] - 0.25) < 1e-9


def test_a_ticker_without_a_price_still_shows(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEFER_DATA", "mock")
    live = TestClient(api.create_app(mock=False, log=SqliteToolLog(str(tmp_path / "live.db"))))
    live.post("/portfolio", json={"name": "p-abc123", "csv": "ticker,shares\nZZZZ,3\n"})
    def boom(*a, **k): raise api.prices.DataUnavailable("no")
    monkeypatch.setattr(api.prices, "get_prices", boom)
    p = live.get("/portfolio/p-abc123").json()["positions"][0]
    assert p["ticker"] == "ZZZZ" and p["last_price"] is None and p["weight"] is None
