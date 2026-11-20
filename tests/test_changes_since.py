"""'What has changed in my portfolio since I last looked?' (Q33): compares with the last saved briefing."""
import copy
import pathlib

import briefer
import briefing_store
import factcheck
from common.sqlite_log import SqliteToolLog
from interface import Request, brief

MOCK = pathlib.Path(__file__).parents[1] / "data" / "mock"
ASK = "What has changed in my portfolio since I last looked?"


def _log(tmp_path):
    return SqliteToolLog(str(tmp_path / "t.db"))


def _later_market():
    """A week later: AAPL up, MSFT down, NVDA flat, one new 8-K, MSFT earnings now inside the window."""
    m = briefer.load_json(MOCK / "market.json")
    m = copy.deepcopy(m)
    m["as_of"] = "2026-11-19"
    m["prices"]["AAPL"][-1] = 240.0
    m["prices"]["MSFT"][-1] = 440.0
    m["filings_8k"].append({"ticker": "MSFT", "date": "2026-11-17", "headline": "Announces share buyback"})
    m["earnings"]["MSFT"] = "2026-11-25"
    return m


def _check(res, log, run_id):
    return factcheck.check(res["text"], log.for_run(run_id), run_id)


def test_first_time_says_there_is_nothing_to_compare_and_saves_a_snapshot(tmp_path):
    log = _log(tmp_path)
    res = brief(Request(ASK, "r1", portfolio="demo"), log)
    assert "no earlier briefing" in res["text"]
    assert [r["tool"] for r in log.for_run("r1")] == ["portfolio_brief"]       # no changes_since row
    assert briefing_store.last_briefing(log.db_path, "demo")["as_of"] == "2026-11-12"
    assert not _check(res, log, "r1").dropped


def test_second_look_reports_what_changed(tmp_path):
    log = _log(tmp_path)
    brief(Request("What moved in my portfolio?", "r1", portfolio="demo"), log)   # any portfolio briefing counts as a look
    res = brief(Request(ASK, "r2", portfolio="demo"), log, market=_later_market())
    t = res["text"]
    assert "Since your last briefing on 2026-11-12 (7 days ago)" in t
    assert "worth $61,940.00" in t and "up $771.00 (1.26%)" in t
    assert "AAPL is up 5.06% since then" in t and "MSFT is down 2.14% since then" in t
    assert "NVDA is unchanged since then" in t
    assert "New 8-K for MSFT on 2026-11-17: Announces share buyback." in t
    assert "MSFT now reports earnings on 2026-11-25" in t
    assert "Appoints new chief accounting officer" not in t            # old 8-K is not repeated
    assert [r["tool"] for r in log.for_run("r2")] == ["portfolio_brief", "changes_since"]
    assert not _check(res, log, "r2").dropped


def test_biggest_mover_comes_first(tmp_path):
    log = _log(tmp_path)
    brief(Request("What moved in my portfolio?", "r1", portfolio="demo"), log)
    res = brief(Request(ASK, "r2", portfolio="demo"), log, market=_later_market())
    assert res["text"].index("AAPL is up") < res["text"].index("MSFT is down") < res["text"].index("NVDA is unchanged")


def test_same_data_twice_says_nothing_newer(tmp_path):
    log = _log(tmp_path)
    brief(Request("What moved in my portfolio?", "r1", portfolio="demo"), log)
    res = brief(Request(ASK, "r2", portfolio="demo"), log)
    assert "nothing newer to compare" in res["text"]
    assert "changes_since" not in [r["tool"] for r in log.for_run("r2")]
    assert not _check(res, log, "r2").dropped


def test_each_portfolio_has_its_own_last_look(tmp_path):
    log = _log(tmp_path)
    brief(Request("What moved in my portfolio?", "r1", portfolio="demo"), log)
    res = brief(Request(ASK, "r2", portfolio="retirement"), log, market=_later_market())
    assert "no earlier briefing" in res["text"]


def test_looking_again_moves_the_comparison_point(tmp_path):
    log = _log(tmp_path)
    brief(Request("What moved in my portfolio?", "r1", portfolio="demo"), log)
    brief(Request(ASK, "r2", portfolio="demo"), log, market=_later_market())
    res = brief(Request(ASK, "r3", portfolio="demo"), log, market=_later_market())
    assert "nothing newer to compare" in res["text"]                   # r2 already saved 2026-11-19


def test_questions_that_do_not_ask_for_changes_still_get_the_normal_briefing(tmp_path):
    log = _log(tmp_path)
    res = brief(Request("What moved in my portfolio this week, and why?", "r1", portfolio="demo"), log)
    assert "Your portfolio is worth" in res["text"] and "Since your last briefing" not in res["text"]
    assert len(res["row_ids"]) == 2


def test_older_plain_text_row_is_ignored_not_guessed_at(tmp_path):
    log = _log(tmp_path)
    import sqlite3
    with sqlite3.connect(log.db_path) as conn:
        conn.execute("INSERT INTO briefings (portfolio, created_at, text) VALUES ('demo', '2026-11-01T00:00:00Z', 'plain words')")
    assert briefing_store.last_briefing(log.db_path, "demo") is None
