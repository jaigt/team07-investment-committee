import pytest
from fastapi.testclient import TestClient

import api
import lead_graph
from common.sqlite_log import SqliteToolLog


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEFER_DATA", "mock")
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    return TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "t.db"))))


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "mock": True, "llm": False}


def test_ask_returns_the_answer_with_its_trace(client):
    r = client.post("/ask", json={"question": "Is AAPL cheap, and how is the trend?"})
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] == ["technical", "value"] and body["tickers"] == ["AAPL"]
    assert "31.2x" in body["answer"] and body["dropped"] == []
    assert [f["agent"] for f in body["findings"]] == ["technical", "value"]
    ids = {row["id"] for row in body["trace"]}
    assert len(ids) == 2 and {row["run_id"] for row in body["trace"]} == {body["run_id"]}
    assert all(f["evidence"] and set(f["evidence"]) <= ids for f in body["findings"])
    assert (body["resolution"]["rule"], body["horizon"]) == (4, None)   # split, no horizon given


def test_horizon_and_portfolio_reach_the_graph(client):
    q = "Is AAPL cheap, and how is the trend?"
    short = client.post("/ask", json={"question": q, "horizon": "short"}).json()
    assert (short["horizon"], short["resolution"]["rule"], short["resolution"]["stance"]) == ("short", 3, "bullish")
    risk = client.post("/ask", json={"question": "How risky is my portfolio?", "portfolio": "demo"}).json()
    assert risk["plan"] == ["risk"] and risk["portfolio"] == "demo"
    assert risk["findings"][0]["risk_flags"] == ["single_stock_limit"]


def test_each_request_gets_its_own_run(client):
    a, b = (client.post("/ask", json={"question": "Is COST cheap?"}).json() for _ in range(2))
    assert a["run_id"] != b["run_id"]
    assert {row["id"] for row in a["trace"]}.isdisjoint(row["id"] for row in b["trace"])


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "   "},
                                  {"question": "Is AAPL cheap?", "horizon": "forever"}])
def test_bad_requests_are_rejected(client, body):
    assert client.post("/ask", json=body).status_code == 422


def test_a_failed_run_does_not_leak_the_error_text(client, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("GET https://example.test/?api_key=secret failed")
    monkeypatch.setattr(lead_graph, "run", boom)
    r = client.post("/ask", json={"question": "Is AAPL cheap?"})
    assert r.status_code == 500
    assert "RuntimeError" in r.json()["detail"] and "secret" not in r.text


def test_cors_allows_the_dev_server_only(client):
    ok = client.options("/ask", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    other = client.options("/ask", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in other.headers


def test_an_open_split_reports_the_vote(client):
    res = client.post("/ask", json={"question": "Is AAPL cheap, and how is the trend?"}).json()["resolution"]
    assert res["show_both_sides"] is True and set(res["votes"]) == {"bullish", "bearish"}
    assert res["lean"] in ("bullish", "bearish", None)


def test_every_body_is_a_typed_schema(client):
    spec = client.get("/openapi.json").json()
    ref = lambda node: node["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    ask, health = spec["paths"]["/ask"]["post"], spec["paths"]["/health"]["get"]
    assert ref(ask["requestBody"]) == "AskRequest"
    assert (ref(ask["responses"]["200"]), ref(ask["responses"]["500"])) == ("AskResponse", "Error")
    assert ref(health["responses"]["200"]) == "Health"
    schemas = spec["components"]["schemas"]
    assert {"FindingOut", "Resolution", "TraceRow", "Votes"} <= set(schemas)
    # The response fields are exactly the documented ones, each with a type.
    assert set(schemas["AskResponse"]["required"]) == set(schemas["AskResponse"]["properties"]) == set(api.AskResponse.model_fields)
    assert client.get("/docs").status_code == 200


def test_the_response_matches_its_own_schema(client):
    body = client.post("/ask", json={"question": "How risky is my portfolio?", "portfolio": "demo"}).json()
    assert api.AskResponse.model_validate(body).model_dump() == body
