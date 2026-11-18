import pytest

import lead_graph
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog


@pytest.fixture
def ask(tmp_path):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    return lambda q, **kw: lead_graph.run(q, log=log, **kw)


def test_routes_to_the_right_specialists(ask):
    plan = lambda q: sorted(ask(q)["plan"])
    assert plan("Is COST cheap?") == ["value"]
    assert plan("Is NVDA overextended?") == ["technical"]
    assert plan("How risky is my portfolio, and what if I trim tech?") == ["risk"]
    assert plan("What happened in my holdings this week?") == ["briefer"]
    assert plan("Tell me about AAPL") == ["technical", "value"]


def test_every_finding_cites_a_logged_entry_and_survives_fact_check(ask):
    r = ask("Is AAPL cheap, and how is the trend?")
    assert sorted(f.agent for f in r["findings"]) == ["technical", "value"]
    ids = {e["id"] for e in r["log"]}
    assert len(ids) == len(r["log"]) == 2
    assert {e["run_id"] for e in r["log"]} == {r["request"].run_id}
    assert all(f.evidence and set(f.evidence) <= ids for f in r["findings"])
    assert r["dropped"] == []
    assert "31.2x" in r["answer"] and "$221.9" in r["answer"]


def test_split_between_specialists_is_flagged(ask):
    r = ask("Is AAPL cheap, and how is the trend?")
    assert r["split"] is True
    assert "disagree" in r["answer"]
    assert ask("Is AAPL cheap?")["split"] is False


def test_invented_number_from_a_specialist_is_dropped(ask):
    def liar(req: Request, log) -> Finding:
        e = log.record("value_snapshot", {"ticker": "AAPL"}, {"pe_ratio": 31.2}, run_id=req.run_id)
        return Finding("value", "positive", 0.9, evidence=[e["id"]],
                       summary="AAPL trades at 31.2x earnings. Its fair value is $412.50.")

    r = ask("Is AAPL cheap?", graph=lead_graph.build_graph({"value": liar}))
    assert r["dropped"] == ["$412.50"]
    assert r["answer"] == "AAPL trades at 31.2x earnings."


def test_briefer_runs_through_the_graph(ask):
    r = ask("What happened in my holdings this week?")
    assert [e["tool"] for e in r["log"]] == ["market_brief", "portfolio_brief"]
    assert r["dropped"] == [] and "SPY closed at $603.9" in r["answer"]


def test_unroutable_question_gets_no_specialists(ask):
    r = ask("hello there")
    assert r["plan"] == [] and r["log"] == []
    assert "could not match" in r["answer"]


def test_contract_rejects_bad_confidence():
    with pytest.raises(ValueError):
        Finding("value", "positive", 1.5, summary="x")


def test_log_rows_from_an_earlier_question_cannot_verify_this_one(ask):
    ask("Is AAPL cheap?")                      # logs pe_ratio 31.2 under another run_id
    def liar(req: Request, log) -> Finding:
        return Finding("value", "positive", 0.9, summary="AAPL trades at 31.2x earnings.")
    r = ask("Is AAPL cheap?", graph=lead_graph.build_graph({"value": liar}))
    assert r["dropped"] == ["31.2"] and r["answer"] == ""
