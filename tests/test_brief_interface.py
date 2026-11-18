import threading
import factcheck
from common.sqlite_log import SqliteToolLog
from interface import Request, brief


def _log(tmp_path):
    return SqliteToolLog(str(tmp_path / "t.db"))


def _check(res, log, run_id):
    return factcheck.check(res["text"], log.for_run(run_id), run_id)


def test_market_request(tmp_path):
    log = _log(tmp_path)
    res = brief(Request("What happened in the market?", "r1"), log)
    assert res["kind"] == "market" and len(res["row_ids"]) == 1
    assert [r["tool"] for r in log.for_run("r1")] == ["market_brief"]
    assert not _check(res, log, "r1").dropped


def test_portfolio_request(tmp_path):
    log = _log(tmp_path)
    res = brief(Request("What moved in my portfolio?", "r1", portfolio="demo"), log)
    assert res["kind"] == "portfolio" and len(res["row_ids"]) == 2
    assert not _check(res, log, "r1").dropped


def test_ticker_request_earnings_and_8k(tmp_path):
    log = _log(tmp_path)
    res = brief(Request("When does Apple report, any 8-Ks?", "r1", tickers=["AAPL"]), log)
    assert res["kind"] == "ticker"
    assert "expected to report earnings on 2026-11-20" in res["text"]
    assert "8-K" in res["text"] and not _check(res, log, "r1").dropped


def test_unknown_ticker_declines_without_numbers(tmp_path):
    log = _log(tmp_path)
    res = brief(Request("Is ZZZZ Corp a good buy?", "r1", tickers=["ZZZZ"]), log)
    assert "could not find data for ZZZZ" in res["text"]
    assert factcheck.extract_claims(res["text"]) == []
    row = log.for_run("r1")[0]
    assert row["status"] == "error" and row["id"] in res["row_ids"]


def test_row_ids_are_only_this_calls_rows_when_run_in_parallel(tmp_path):
    log = _log(tmp_path)
    out = {}

    def go(run_id, tickers):
        out[run_id] = brief(Request("q", run_id, tickers=tickers), log)

    ts = [threading.Thread(target=go, args=(f"r{i}", ["AAPL", "MSFT"])) for i in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    for run_id, res in out.items():
        mine = {r["id"] for r in log.for_run(run_id)}
        assert set(res["row_ids"]) == mine and len(mine) == 2
