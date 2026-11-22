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
    assert body["plan"] == ["value", "technical"] and body["tickers"] == ["AAPL"]   # the router's order, not sorted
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


@pytest.mark.parametrize("raw, clean", [
    ("HTTPError: 403 Client Error: Forbidden for url: https://api.example.test/v1/obs?series=DGS10&api_key=abc123",
     "HTTPError: 403 Client Error: Forbidden for url: [url]"),
    ("FileNotFoundError: [Errno 2] No such file: '/Users/someone/project/db/committee.db'",
     "FileNotFoundError: [Errno 2] No such file: '[path]'"),
    ("AuthenticationError: Incorrect API key provided: sk-proj-abcdefgh12345678", "AuthenticationError: Incorrect API key provided: [redacted]"),
    ("No data returned for ticker BRK.B", "No data returned for ticker BRK.B"),
    ("P/E is undefined: EPS was -0.42 on 2026-09-30", "P/E is undefined: EPS was -0.42 on 2026-09-30"),
])
def test_error_text_is_redacted(raw, clean):
    assert api.redact(raw) == clean


def test_long_error_text_is_capped():
    assert len(api.redact("x " * 500)) <= 203


@pytest.mark.parametrize("raw, clean", [
    ("keyword (llm failed: RateLimitError: Error code: 429 - {'org': 'org-abc'} https://x.test/y)", "keyword (llm failed: RateLimitError)"),
    ("plain (llm failed: OPENAI_API_KEY is not set)", "plain (llm failed)"),
    ("plain (llm failed: reply was not JSON: Expecting value\nline 2)", "plain (llm failed)"),
    ("plain (llm draft failed the fact check)", "plain (llm draft failed the fact check)"),
    ("llm", "llm"), ("keyword", "keyword"),
])
def test_llm_failure_reasons_keep_only_the_error_type(raw, clean):
    assert api.redact_source(raw) == clean


def test_a_failed_tool_call_and_llm_call_reach_the_browser_redacted(tmp_path, monkeypatch):
    from common.contract import Finding
    from specialists import STUBS
    monkeypatch.setenv("BRIEFER_DATA", "mock")
    secret = "https://api.example.test/prices?apikey=SECRETVALUE"

    def failing_value(req, log):
        log.record("get_prices", {"ticker": "AAPL"}, None, run_id=req.run_id, status="error",
                   error=f"HTTPError: 500 Server Error for url: {secret}")
        return STUBS["value"](req, log)

    real_run = lead_graph.run
    def run(*a, **kw):
        r = real_run(*a, **{**kw, "graph": lead_graph.build_graph({**STUBS, "value": failing_value})})
        return {**r, "plan_source": f"keyword (llm failed: APIConnectionError: could not reach {secret})"}
    monkeypatch.setattr(lead_graph, "run", run)

    client = TestClient(api.create_app(mock=True, log=SqliteToolLog(str(tmp_path / "t.db"))))
    r = client.post("/ask", json={"question": "Is AAPL cheap?"})
    assert r.status_code == 200 and "SECRETVALUE" not in r.text and "example.test" not in r.text
    body = r.json()
    assert body["plan_source"] == "keyword (llm failed: APIConnectionError)"
    assert [row["error"] for row in body["trace"] if row["status"] == "error"] == ["HTTPError: 500 Server Error for url: [url]"]
