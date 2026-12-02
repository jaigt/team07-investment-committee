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
    """A price path that moves in straight lines between the waypoints, `days` trading days per leg
    (one number for every leg, or a list with one entry per leg)."""
    legs = days if isinstance(days, list) else [days] * (len(waypoints) - 1)
    closes = [waypoints[0]]
    for (a, b), d in zip(zip(waypoints, waypoints[1:]), legs):
        closes += list(np.linspace(a, b, d + 1)[1:])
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


def pattern_score_of(log, run_id):
    return log.for_run(run_id)[0]["output"]["pattern_score"]


def test_a_confirmed_double_top_is_reported_and_scored_bearish_but_cannot_decide_alone(log):
    f = ask(log, chart(DOUBLE_TOP))
    assert pattern_score_of(log, "rp") < 0 and tech.PATTERN_WEIGHT <= 0.2
    assert f.stance in ("bearish", "neutral")        # patterns only nudge; the numbers lead
    assert "double top is confirmed" in f.summary and "$108.00" in f.summary
    assert "invalidate the double top" in f.would_change


def test_a_double_bottom_is_reported_and_scored_bullish(log):
    f = ask(log, chart(DOUBLE_BOTTOM))
    assert pattern_score_of(log, "rp") > 0 and "double bottom is confirmed" in f.summary
    assert f.stance in ("bullish", "neutral")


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


# --- round two: head and shoulders, triangles --------------------------------

HEAD_SHOULDERS = [100, 115, 105, 125, 106, 114, 103]        # shoulders 115 / 114, head 125, neckline ~105-106
INVERSE_HS = [100, 85, 95, 75, 94, 86, 97]                   # shoulders 85 / 86, head 75, neckline ~94-95
ASCENDING = [95, 110, 100, 110.5, 104, 115]                  # flat top ~110, rising lows 100 -> 104
DESCENDING = [115, 100, 110, 99.5, 106, 95]                  # flat floor ~100, falling highs 110 -> 106
SYMMETRICAL = ([100, 120, 103, 117, 106, 124], [20, 20, 20, 20, 8])   # highs 120 -> 117, lows 100 -> 103 -> 106


def find(found, name):
    return next(p for p in found["patterns"] if p["pattern"] == name)


def test_head_and_shoulders_confirms_below_the_neckline():
    found = pt.detect_patterns(chart(HEAD_SHOULDERS))
    hs = find(found, "head_and_shoulders")
    assert hs["status"] == "confirmed" and hs["direction"] == "bearish"
    assert 105 < hs["level"] < 107.5                                   # the neckline slopes up slightly
    assert hs["target"] == pytest.approx(hs["level"] - (125 - 105.5), abs=0.05)
    assert pt.pattern_score(found["patterns"]) < 0


def test_inverse_head_and_shoulders_confirms_above_the_neckline():
    found = pt.detect_patterns(chart(INVERSE_HS))
    ihs = find(found, "inverse_head_and_shoulders")
    assert ihs["status"] == "confirmed" and ihs["direction"] == "bullish"
    assert 92.5 < ihs["level"] < 95 and ihs["target"] > ihs["level"]   # neckline slopes down from 95 to 94
    assert pt.pattern_score(found["patterns"]) > 0


def test_head_and_shoulders_without_a_break_is_only_forming():
    found = pt.detect_patterns(chart([100, 115, 105, 125, 106, 114, 108]))
    assert "head_and_shoulders" in names(found, "forming") and "head_and_shoulders" not in names(found)


def test_head_and_shoulders_is_dropped_once_price_clears_the_head():
    found = pt.detect_patterns(chart([100, 115, 105, 125, 106, 114, 108, 130]))
    assert "head_and_shoulders" not in names(found) | names(found, "forming")


def test_lopsided_shoulders_are_not_a_head_and_shoulders():
    found = pt.detect_patterns(chart([100, 108, 98, 125, 99, 118, 90]))    # shoulders 108 vs 118: 8% apart
    assert "head_and_shoulders" not in names(found) | names(found, "forming")


def test_ascending_triangle_breaks_out_upward():
    found = pt.detect_patterns(chart(ASCENDING))
    tri = find(found, "ascending_triangle")
    assert tri["status"] == "confirmed" and tri["direction"] == "bullish"
    assert tri["level"] == pytest.approx(110.25, abs=0.01)
    assert tri["target"] > tri["level"]


def test_ascending_triangle_that_breaks_down_has_failed():
    found = pt.detect_patterns(chart([95, 110, 100, 110.5, 104, 90]))
    assert "ascending_triangle" not in names(found)


def test_descending_triangle_breaks_down():
    found = pt.detect_patterns(chart(DESCENDING))
    tri = find(found, "descending_triangle")
    assert tri["status"] == "confirmed" and tri["direction"] == "bearish"
    assert tri["level"] == pytest.approx(99.75, abs=0.01) and tri["target"] < tri["level"]


def test_symmetrical_triangle_takes_the_direction_of_its_break():
    found = pt.detect_patterns(chart(*SYMMETRICAL))
    tri = find(found, "symmetrical_triangle")
    assert tri["status"] == "confirmed" and tri["direction"] == "bullish"
    down = pt.detect_patterns(chart([100, 120, 103, 117, 106, 96], [20, 20, 20, 20, 8]))
    assert find(down, "symmetrical_triangle")["direction"] == "bearish"


def test_a_forming_symmetrical_triangle_has_no_direction_and_scores_zero():
    found = pt.detect_patterns(chart([100, 120, 103, 117, 106, 110], [20, 20, 20, 20, 8]))
    tri = find(found, "symmetrical_triangle")
    assert tri["status"] == "forming" and tri["direction"] == "neutral"
    assert tri["level_low"] < tri["level"]
    assert pt.pattern_score([tri]) == 0


@pytest.mark.parametrize("path,phrase,stance", [
    ((HEAD_SHOULDERS,), "head and shoulders is confirmed", "bearish"),
    ((INVERSE_HS,), "inverse head and shoulders is confirmed", "bullish"),
    ((ASCENDING,), "ascending triangle broke above its upper line", "bullish"),
    ((DESCENDING,), "descending triangle broke below its lower line", "bearish"),
    (SYMMETRICAL, "symmetrical triangle broke above", "bullish"),
])
def test_round_two_patterns_reach_the_finding_and_pass_the_fact_checker(log, path, phrase, stance):
    rid = "r2-" + phrase.split()[0]
    f = ask(log, chart(*path), run_id=rid)
    assert phrase in f.summary
    score = pattern_score_of(log, rid)
    assert score < 0 if stance == "bearish" else score > 0
    res = fc.check(f.summary, log.for_run(rid), run_id=rid)
    assert res.dropped == [], res.report()


def test_forming_symmetrical_triangle_sentence_passes_the_fact_checker(log):
    f = ask(log, chart([100, 120, 103, 117, 106, 110], [20, 20, 20, 20, 8]), run_id="sym-forming")
    assert "symmetrical triangle may be forming between" in f.summary
    assert fc.check(f.summary, log.for_run("sym-forming"), run_id="sym-forming").dropped == []


# Real charts are full of small ranges and long drifting bases. They are not patterns a trader would draw.
def test_a_small_range_is_not_a_double_bottom():
    tiny = [106, 100, 106, 100.3, 108]                           # 6% tall: the swings are big enough, the pattern is not
    assert "double_bottom" not in names(pt.detect_patterns(chart(tiny)))
    assert "double_bottom" in names(pt.detect_patterns(chart(DOUBLE_BOTTOM)))   # 15% tall still counts


def test_tops_a_week_apart_are_not_a_double_top():
    close_together = [100, 120, 108, 119.5, 104]
    assert "double_top" not in names(pt.detect_patterns(chart(close_together, days=[20, 5, 5, 20])))
    assert "double_top" in names(pt.detect_patterns(chart(close_together)))


def test_a_triangle_that_takes_longer_than_six_months_is_a_base_not_a_triangle():
    assert "ascending_triangle" in names(pt.detect_patterns(chart(ASCENDING)))
    assert "ascending_triangle" not in names(pt.detect_patterns(chart(ASCENDING, days=[20, 45, 45, 45, 20])))


def test_a_wider_swing_threshold_demands_a_taller_pattern():
    # 15% tall passes at the daily 5% setting (needs 8%) but not at the weekly 10% setting (needs 16%)
    assert "double_bottom" in names(pt.detect_patterns(chart(DOUBLE_BOTTOM), 0.05))
    assert "double_bottom" not in names(pt.detect_patterns(chart(DOUBLE_BOTTOM), 0.10))


def seen(found):
    return {p["pattern"] for p in found["patterns"]}


def test_a_hump_that_starts_at_the_edge_of_the_chart_is_not_a_double_bottom():
    # low, big rise, low, big rise: the first low has nothing before it, so there was no decline into it
    twin_humps = chart([100, 200, 100.5, 200, 101], days=40)
    assert "double_bottom" not in seen(pt.detect_patterns(twin_humps))
    assert "double_top" in seen(pt.detect_patterns(twin_humps))              # the same shape is two humps
    # with a decline into the first low it is a real double bottom
    assert "double_bottom" in seen(pt.detect_patterns(chart([160, 100, 130, 100.5, 128], days=40)))


def test_a_noisy_chart_is_read_through_its_noise():
    rng = np.random.default_rng(3)
    base = chart([100, 200, 150, 200, 140], days=[45, 45, 45, 10])
    noisy = base.assign(Close=base["Close"] * (1 + rng.normal(0, 0.03, len(base))))     # about 3% of noise every day
    assert "double_top" in names(pt.detect_patterns(noisy))                              # confirmed through the noise


def test_the_swing_threshold_grows_with_how_jumpy_the_chart_is(monkeypatch):
    calm = chart([100, 120, 108, 119.5, 104], days=20)
    jumpy = calm.assign(Close=calm["Close"] * (1 + np.where(np.arange(len(calm)) % 2, 0.04, -0.04)))
    seen_thresholds = []
    real = pt.find_pivots
    monkeypatch.setattr(pt, "find_pivots", lambda close, threshold=pt.PIVOT_THRESHOLD: (seen_thresholds.append(threshold), real(close, threshold))[1])
    pt.detect_patterns(calm)
    pt.detect_patterns(jumpy)
    assert seen_thresholds[0] == pt.PIVOT_THRESHOLD and seen_thresholds[1] > 0.25
