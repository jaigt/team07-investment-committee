import pathlib
import briefer, factcheck
from common.sqlite_log import SqliteToolLog

D = pathlib.Path(__file__).parents[1] / "data/mock"
M = briefer.load_json(D / "market.json")
H = briefer.load_json(D / "holdings.json")


def run(tmp_path):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    return log, briefer.market_brief(M, log, "r1"), briefer.portfolio_brief(M, H, log, "r1")


def test_numbers_computed_and_logged(tmp_path):
    log, mkt, pf = run(tmp_path)
    assert [e["tool"] for e in log.for_run("r1")] == ["market_brief", "portfolio_brief"]
    assert mkt["indices"]["SPY"]["day_return"] == 0.00399   # 603.90 vs 601.50, as a fraction
    assert mkt["ten_year_change_bp"] == 5
    assert round(sum(r["weight"] for r in pf["positions"]), 3) == 1.0
    assert pf["biggest_mover"] == "NVDA"


def test_earnings_window_and_filings_filtered_to_holdings(tmp_path):
    _, _, pf = run(tmp_path)
    assert {e["ticker"] for e in pf["upcoming_earnings"]} == {"AAPL", "NVDA"}  # MSFT is Jan
    assert len(pf["filings_8k"]) == 3


def test_rendered_brief_passes_fact_checker(tmp_path):
    log, mkt, pf = run(tmp_path)
    r = factcheck.check(briefer.render_text(mkt, pf), log.for_run("r1"), "r1")
    assert not r.dropped, [c.text for c in r.dropped]


def test_tampered_number_is_dropped(tmp_path):
    log, mkt, pf = run(tmp_path)
    text = briefer.render_text(mkt, pf).replace("0.40%", "4.00%")
    assert factcheck.check(text, log.for_run("r1"), "r1").dropped
