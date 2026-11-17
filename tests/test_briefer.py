import pathlib
import briefer, factcheck
from toollog import ToolLog

D = pathlib.Path(__file__).parents[1] / "data/mock"
M = briefer.load_json(D / "market.json")
H = briefer.load_json(D / "holdings.json")


def run():
    log = ToolLog()
    return log, briefer.market_brief(M, log, "r1"), briefer.portfolio_brief(M, H, log, "r1")


def test_numbers_computed_and_logged():
    log, mkt, pf = run()
    assert [e["tool"] for e in log.entries] == ["market_brief", "portfolio_brief"]
    assert mkt["indices"]["SPY"]["day_pct"] == 0.4          # 603.90 vs 601.50
    assert mkt["ten_year_change_bp"] == 5
    assert round(sum(r["weight_pct"] for r in pf["positions"]), 1) == 100.0
    assert pf["biggest_mover"] == "NVDA"


def test_earnings_window_and_filings_filtered_to_holdings():
    _, _, pf = run()
    assert {e["ticker"] for e in pf["upcoming_earnings"]} == {"AAPL", "NVDA"}  # MSFT is Jan
    assert len(pf["filings_8k"]) == 3


def test_rendered_brief_passes_fact_checker():
    log, mkt, pf = run()
    r = factcheck.check(briefer.render_text(mkt, pf), log.entries, "r1")
    assert not r.dropped, [c.text for c in r.dropped]


def test_tampered_number_is_dropped():
    log, mkt, pf = run()
    text = briefer.render_text(mkt, pf).replace("0.4%", "4.0%")
    assert factcheck.check(text, log.entries, "r1").dropped
