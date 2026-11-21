import importlib.util, pathlib

p = pathlib.Path(__file__).parents[1] / "agents/fact-checker/factcheck.py"
spec = importlib.util.spec_from_file_location("factcheck", p)
import sys
fc = importlib.util.module_from_spec(spec); sys.modules["factcheck"] = fc; spec.loader.exec_module(fc)
LOG = fc.load_log(str(pathlib.Path(__file__).parents[1] / "data/mock/tool_log.json"))


def test_verified_numbers_kept():
    r = fc.check("AAPL trades at $228.45 with a P/E of 31.2.", LOG)
    assert not r.dropped and "228.45" in r.clean_text


def test_wrong_number_dropped():
    r = fc.check("AAPL trades at $230.10. The trend is up.", LOG)
    assert [c.text for c in r.dropped] == ["$230.10"]
    assert r.clean_text == "The trend is up."


def test_magnitude_and_percent_forms():
    r = fc.check("Market cap is $3.45 trillion. Volatility is 18.4%. VaR is 2.7%.", LOG)
    assert not r.dropped


def test_rounding_at_claimed_precision():
    assert not fc.check("Revenue grew 6.2%.", LOG).dropped
    assert fc.check("Revenue grew 7.2%.", LOG).dropped


def test_bare_integers_and_years_ignored():
    assert not fc.check("Six agents reviewed 3 filings in 2026.", LOG).dropped


def test_sign_ignored():
    log = [{"id": 1, "tool": "t", "args": {}, "output": {"x": -0.016}, "ts": ""}]
    assert not fc.check("It fell 1.6%.", log).dropped


def _row(run_id, out, status="ok"):
    return {"id": 1, "run_id": run_id, "tool": "t", "args": {}, "output": out, "status": status}


def test_other_run_cannot_verify():
    log = [_row("old", {"price": 99.5})]
    assert fc.check("It trades at $99.5.", log, "new").dropped
    assert not fc.check("It trades at $99.5.", log, "old").dropped


def test_error_rows_do_not_verify():
    log = [_row("r", {"price": 99.5}, status="error")]
    assert fc.check("It trades at $99.5.", log, "r").dropped


def test_sqlite_roundtrip(tmp_path):
    from common.sqlite_log import SqliteToolLog
    db = str(tmp_path / "t.db")
    log = SqliteToolLog(db)
    log.record("get_prices", {"ticker": "AAPL"}, {"ret_1d": -0.0312}, run_id="r", source="yfinance",
               as_of_date="2026-11-12")
    rows = fc.load_log_sqlite(db, "r")
    assert rows[0]["source"] == "yfinance" and rows[0]["derived"] is False
    assert not fc.check("AAPL fell 3%.", rows, "r").dropped
    assert fc.check("AAPL fell 5%.", rows, "r").dropped


PE_ROW = [{"id": 7, "run_id": "r", "tool": "value_snapshot", "args": {}, "status": "ok",
           "output": {"pe_ratio": 31.2, "peer_median_pe": 27.8}}]


def test_derived_off_by_default():
    assert fc.check("AAPL trades at a 12.2% premium to peers.", PE_ROW, "r").dropped


def test_derived_percent_change_when_enabled():
    r = fc.check("AAPL trades at a 12.2% premium to peers.", PE_ROW, "r", allow_derived=True)
    assert not r.dropped
    assert "(pe_ratio - peer_median_pe) / peer_median_pe" in r.verified[0].match


def test_derived_needs_three_significant_digits():
    assert fc.check("AAPL trades at a 12% premium.", PE_ROW, "r", allow_derived=True).dropped
    assert fc.check("AAPL trades at a 7.2% premium.", PE_ROW, "r", allow_derived=True).dropped


def test_report_and_dropped_sentences():
    r = fc.check("The price is $228.45. It rose 9.9%.", LOG)
    assert r.dropped_sentences == ["It rose 9.9%."]
    assert "OK   $228.45" in r.report() and "DROP 9.9%" in r.report()


def test_percent_claim_does_not_match_raw_numbers_or_counts():
    log = [{"id": 1, "run_id": "r", "tool": "get_prices", "args": {}, "status": "ok",
            "output": {"n_days": 5, "last_close": 228.45, "period_return": 0.0104}}]
    assert fc.check("It returned 5.0%.", log, "r").dropped       # n_days must not verify
    assert fc.check("It returned 228.45%.", log, "r").dropped    # raw price is not a percent
    assert not fc.check("It returned 1.04%.", log, "r").dropped  # fraction 0.0104 does
