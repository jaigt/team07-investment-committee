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
    assert client.get("/health").json() == {"status": "ok", "mock": True, "llm": False, "brokers": []}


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


# --- price chart ------------------------------------------------------------

def _closes(n=300):
    import numpy as np
    import pandas as pd
    idx = pd.bdate_range("2024-01-01", periods=n)
    return pd.DataFrame({"Close": np.linspace(100, 160, n)}, index=idx)


@pytest.fixture
def live_client(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEFER_DATA", "mock")
    return TestClient(api.create_app(mock=False, log=SqliteToolLog(str(tmp_path / "t.db"))))


def test_chart_is_refused_on_mock_data(client):
    r = client.get("/chart/AAPL")
    assert r.status_code == 409 and "mock" in r.json()["detail"]


def test_chart_returns_a_year_of_closes_with_averages(live_client, monkeypatch):
    calls = []

    def fake(ticker, period, log):
        calls.append((ticker, period, log.record("get_prices", {}, {})))
        return _closes()
    monkeypatch.setattr(api.prices, "get_prices", fake)
    d = live_client.get("/chart/aapl").json()
    assert d["ticker"] == "AAPL" and d["source"] == "yfinance"
    assert len(d["dates"]) == len(d["close"]) == len(d["sma_50"]) == len(d["sma_200"]) == api.CHART_DAYS
    assert calls == [("AAPL", "2y", {"id": 0})]          # the pull is not written to the tool log
    assert d["close"][-1] == 160.0
    assert d["sma_50"][-1] == pytest.approx(sum(_closes()["Close"].iloc[-50:]) / 50, abs=0.01)
    assert d["sma_200"][0] is None and d["sma_200"][-1] is not None


def test_chart_for_an_unknown_ticker_is_a_404(live_client, monkeypatch):
    def none(*a, **k):
        raise api.prices.DataUnavailable("no data")
    monkeypatch.setattr(api.prices, "get_prices", none)
    assert live_client.get("/chart/ZZZZ").status_code == 404


def test_chart_rejects_text_that_is_not_a_ticker(live_client):
    assert live_client.get("/chart/not a ticker!").status_code == 422


@pytest.mark.parametrize("question,asks", [
    ("Should I buy Apple?", True),                       # company names count too
    ("Should I buy a house?", False),                    # no stock named
    ("Should I buy AAPL?", True),
    ("Is NVDA worth buying right now?", True),
    ("Should I hold AAPL for 10 years?", False),         # already says how long
    ("Should I buy AAPL as a long-term investment?", False),
    ("Is AAPL cheap, and how is the trend?", False),     # not a buy or sell decision
    ("How risky is my portfolio?", False),
])
def test_clarify_asks_for_a_time_frame_only_on_a_buy_sell_hold_question_without_one(client, question, asks):
    body = client.post("/clarify", json={"question": question}).json()
    assert body["needs_horizon"] is asks
    assert [o["value"] for o in body["options"]] == (["short", "medium", "long"] if asks else [])


def test_weekly_chart_uses_week_ending_bars_and_week_averages(live_client, monkeypatch):
    import pandas as pd
    def fake_prices(ticker, period, log=None):
        assert period == "5y"
        idx = pd.bdate_range("2021-01-04", periods=1300)
        return pd.DataFrame({"Close": [100.0 + i * 0.1 for i in range(1300)]}, index=idx)
    monkeypatch.setattr(api.prices, "get_prices", fake_prices)
    d = live_client.get("/chart/AAPL", params={"frame": "weekly"}).json()
    assert (d["frame"], d["fast_label"], d["slow_label"]) == ("weekly", "10-week", "40-week")
    assert len(d["dates"]) == len(d["close"]) == 260
    assert all(pd.Timestamp(day).day_of_week == 4 for day in d["dates"])   # every bar is a week ending Friday
    assert d["sma_200"][-1] == pytest.approx(sum(d["close"][-40:]) / 40, abs=0.02)
    assert live_client.get("/chart/AAPL", params={"frame": "monthly"}).status_code == 422


# --- briefing history ---------------------------------------------------------

def test_briefings_are_listed_newest_first(client):
    assert client.get("/portfolio/demo/briefings").json() == []
    for _ in range(2):
        client.post("/ask", json={"question": "What happened in my holdings this week?", "portfolio": "demo"})
    found = client.get("/portfolio/demo/briefings").json()
    assert len(found) == 2 and found[0]["id"] > found[1]["id"]
    assert found[0]["text"].startswith(f"Your portfolio is worth ${found[0]['portfolio_value']:,.2f}.")


def test_ask_reports_who_owns_the_answer_and_both_kinds_of_confidence(client):
    body = client.post("/ask", json={"question": "Is AAPL cheap?"}).json()
    assert body["ownership"]["numbers"] == body["ownership"]["stance"] == "model"
    assert body["ownership"]["wording"] == "model" and body["ownership"]["agrees"] is None   # mock mode never uses the LLM
    assert body["confidence"] == {"llm": None, "statistical": []}


def test_confidence_models_carry_the_row_ids_and_levels():
    c = api.Confidence.model_validate({
        "llm": {"stance": "neutral", "confidence": "medium", "reason": None},
        "statistical": [{"measure": "typical_month_move", "value": 0.083, "ticker": "AAPL", "basis": "x", "row": 3},
                        {"measure": "var_95", "value": 0.021, "usd": 1234.5, "portfolio": "demo", "basis": "y", "row": 4}]})
    assert c.llm.confidence == "medium" and [s.row for s in c.statistical] == [3, 4]
    with pytest.raises(Exception):
        api.LlmConfidence.model_validate({"stance": "bullish", "confidence": 0.9, "reason": None})


def _save_portfolio(client, name="mine1", csv="ticker,shares,cost_basis\nAMD,60,105\nKO,10,59\n"):
    r = client.post("/portfolio", json={"name": name, "csv": csv})
    assert r.status_code == 200, r.text
    return name


@pytest.mark.parametrize("question, asks", [
    ("Should I sell AMD?", False),                # held: answered from the position
    ("Should I keep holding AMD?", False),
    ("Should I buy more AMD?", True),             # buying more: the horizon still weighs the views
    ("Should I sell NVDA?", True),                # not held
])
def test_selling_or_keeping_a_held_stock_does_not_ask_for_a_time_frame(client, question, asks):
    name = _save_portfolio(client)
    body = client.post("/clarify", json={"question": question, "portfolio": name}).json()
    assert body["needs_horizon"] is asks


def test_without_a_portfolio_a_sell_question_still_asks(client):
    assert client.post("/clarify", json={"question": "Should I sell AMD?"}).json()["needs_horizon"] is True
