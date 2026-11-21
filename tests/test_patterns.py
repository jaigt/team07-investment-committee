import importlib.util, pathlib, sys

import numpy as np
import pandas as pd
import pytest

import patterns as pt
import technical as tech
from common.contract import Request
from common.sqlite_log import SqliteToolLog

_p = pathlib.Path(__file__).parents[1] / "agents/fact-checker/factcheck.py"
_spec = importlib.util.spec_from_file_location("factcheck", _p)
fc = importlib.util.module_from_spec(_spec); sys.modules["factcheck"] = fc; _spec.loader.exec_module(fc)


def chart(waypoints, days=20, volume=None) -> pd.DataFrame:
    """A price path that moves in straight lines between the waypoints, `days` trading days per leg."""
    closes = [waypoints[0]]
    for a, b in zip(waypoints, waypoints[1:]):
        closes += list(np.linspace(a, b, days + 1)[1:])
    df = pd.DataFrame({"Close": closes}, index=pd.bdate_range("2025-01-01", periods=len(closes)))
    if volume is not None:
        df["Volume"] = volume(len(closes))
    return df


def names(found, status="confirmed"):
    return {p["pattern"] for p in found["patterns"] if p["status"] == status}


DOUBLE_TOP = [100, 120, 108, 119.5, 104]
DOUBLE_BOTTOM = [120, 100, 115, 100.5, 118]
RESISTANCE = [100, 110, 100, 110.5, 100, 109.8, 100, 118]


def test_pivots_ignore_small_wiggles_and_mark_the_big_swings():
    wiggly = chart([100, 102, 99, 103, 100, 102], days=5)       # every move under 5%
    assert pt.find_pivots(wiggly["Close"]) == []
    swings = pt.find_pivots(chart([100, 120, 108, 119.5, 104])["Close"])
    assert [p["kind"] for p in swings] == ["L", "H", "L", "H"]
    assert [round(p["price"], 1) for p in swings] == [100.0, 120.0, 108.0, 119.5]


def test_double_top_confirms_on_a_close_below_the_neckline():
    found = pt.detect_patterns(chart(DOUBLE_TOP))
    top = next(p for p in found["patterns"] if p["pattern"] == "double_top")
    assert top["status"] == "confirmed" and top["direction"] == "bearish"
    assert top["level"] == 108.0
    assert top["target"] == pytest.approx(108 - (119.75 - 108), abs=0.01)
    assert pt.pattern_score(found["patterns"]) < 0


def test_double_bottom_confirms_on_a_close_above_the_neckline():
    found = pt.detect_patterns(chart(DOUBLE_BOTTOM))
    bot = next(p for p in found["patterns"] if p["pattern"] == "double_bottom")
    assert bot["status"] == "confirmed" and bot["direction"] == "bullish"
    assert bot["level"] == 115.0
    assert bot["target"] == pytest.approx(115 + (115 - 100.25), abs=0.01)
    assert pt.pattern_score(found["patterns"]) > 0


def test_pattern_that_has_not_broken_out_is_only_forming_and_scores_zero():
    found = pt.detect_patterns(chart([100, 120, 108, 119.5, 112]))
    assert names(found, "forming") == {"double_top"} and names(found) == set()
    assert pt.pattern_score(found["patterns"]) == 0


def test_failed_double_top_is_ignored():
    found = pt.detect_patterns(chart([100, 120, 108, 119.5, 112, 130]))   # price runs through the tops
    assert "double_top" not in names(found) | names(found, "forming")


def test_breakdown_that_has_recovered_is_not_reported():
    found = pt.detect_patterns(chart([100, 120, 108, 119.5, 104, 112]))   # back above the neckline
    assert "double_top" not in names(found)


def test_old_breakdown_is_not_news():
    found = pt.detect_patterns(chart([100, 120, 108, 119.5, 100, 99, 98, 97], days=20))
    assert "double_top" not in names(found)


def test_repeated_rejections_form_resistance_and_a_recent_breakout_is_flagged():
    found = pt.detect_patterns(chart(RESISTANCE))
    res = [lv for lv in found["levels"] if lv["kind"] == "resistance"]
    assert len(res) == 1 and res[0]["touches"] == 3 and res[0]["price"] == pytest.approx(110.1, abs=0.01)
    assert "resistance_breakout" in names(found)


def test_repeated_floor_that_gives_way_is_a_support_breakdown():
    found = pt.detect_patterns(chart([200 - x for x in RESISTANCE]))   # floor near 90, then a drop to 82
    sup = [lv for lv in found["levels"] if lv["kind"] == "support"]
    assert len(sup) == 1 and sup[0]["touches"] == 3
    assert "support_breakdown" in names(found)
    assert pt.pattern_score(found["patterns"]) < 0


def test_volume_on_the_breakout_raises_the_signal():
    quiet = chart(RESISTANCE, volume=lambda n: np.full(n, 1_000.0))
    loud = chart(RESISTANCE, volume=lambda n: np.r_[np.full(n - 8, 1_000.0), np.full(8, 3_000.0)])
    assert pt.pattern_score(pt.detect_patterns(quiet)["patterns"]) == pytest.approx(0.6)
    assert pt.pattern_score(pt.detect_patterns(loud)["patterns"]) == pytest.approx(0.8)


def test_overlapping_patterns_on_one_breakout_are_not_double_counted():
    found = pt.detect_patterns(chart(RESISTANCE))
    assert len(names(found)) >= 2 and pt.pattern_score(found["patterns"]) == pytest.approx(0.6)


def test_nearest_levels_bracket_the_price():
    found = pt.detect_patterns(chart([100, 110, 100, 110.5, 100, 109.8, 104]))
    assert found["nearest_support"]["price"] == 100.0
    assert found["nearest_resistance"]["price"] == pytest.approx(110.1, abs=0.01)


# --- through the analyst ---------------------------------------------------

@pytest.fixture
def log(tmp_path):
    return SqliteToolLog(str(tmp_path / "t.db"))


def ask(log, prices, horizon="medium", run_id="rp"):
    req = Request(question="trend?", run_id=run_id, tickers=["TEST"], horizon=horizon)
    return tech.technical(req, log, prices=prices)


def test_analyst_turns_a_confirmed_double_top_into_a_bearish_finding(log):
    f = ask(log, chart(DOUBLE_TOP))
    assert f.stance == "bearish"
    assert "double top is confirmed" in f.summary and "$108.00" in f.summary
    assert "invalidate the double top" in f.would_change


def test_analyst_turns_a_double_bottom_into_a_bullish_finding(log):
    f = ask(log, chart(DOUBLE_BOTTOM))
    assert f.stance == "bullish" and "double bottom is confirmed" in f.summary


def test_pattern_summaries_survive_the_fact_checker(log):
    for i, wp in enumerate((DOUBLE_TOP, DOUBLE_BOTTOM, RESISTANCE, [100, 120, 108, 119.5, 112])):
        rid = f"fc{i}"
        f = ask(log, chart(wp), run_id=rid)
        res = fc.check(f.summary, log.for_run(rid), run_id=rid)
        assert res.dropped == [], (wp, res.report())


def test_patterns_are_logged_with_their_levels(log):
    ask(log, chart(DOUBLE_TOP), run_id="lg")
    out = log.for_run("lg")[0]["output"]
    assert out["patterns"][0]["level"] == 108.0 and out["pattern_score"] < 0
    assert isinstance(out["levels"], list)
