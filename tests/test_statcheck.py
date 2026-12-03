"""The statistical check on the conflict vote: always on, technical (signal_check) and value (value_check)."""
import json
import pytest
import statcheck
from common.contract import Finding
from resolver import resolve


def F(agent, stance, conf=0.7):
    return Finding(agent=agent, stance=stance, confidence=conf, summary="x")


def ev(spread=-0.01, low=-0.01, horizon="medium"):
    return {"rows": [{"horizon": horizon, "stance": "bullish", "bull_minus_bear": spread, "edge_low": low}]}


def vev(spread=-0.01, low=-0.05, window="12m"):
    return {"rows": [{"window": window, "stance": "bullish", "bull_minus_bear": spread, "edge_low": low}]}


NO_VALUE = {}      # tests of the technical check alone leave the value evidence out


def test_part_of_the_vote_with_no_setting():
    split = [F("technical", "bullish", 0.5), F("value", "bearish", 0.8)]
    assert statcheck.enabled() and "stat_check" in resolve(split, "medium")
    assert "stat_check" not in resolve(split, "medium", stat_check=False)       # the argument is for tests and measuring


def test_a_technical_signal_that_failed_loses_weight_and_the_trace_says_why():
    w, note = statcheck.adjust({"technical": 1.5, "value": 1.5, "risk": 2.0}, "medium", True, ev(), NO_VALUE)
    assert w == {"technical": 0.75, "value": 1.5, "risk": 2.0}
    assert note["checks"][0]["agent"] == "technical" and note["checks"][0]["factor"] == 0.5
    assert note["unchecked"] == ["risk", "value"]
    assert "bullish minus bearish -1.00%" in note["checks"][0]["why"]


def test_a_signal_that_beat_chance_keeps_its_weight():
    w, note = statcheck.adjust({"technical": 3.0, "value": 1.0}, "short", True, ev(0.02, 0.01, "short"), NO_VALUE)
    assert w["technical"] == 3.0 and note["checks"][0]["factor"] == 1.0
    w, _ = statcheck.adjust({"technical": 3.0, "value": 1.0}, "short", True, ev(0.02, -0.01, "short"), NO_VALUE)   # spans zero
    assert w["technical"] == 1.5


def test_no_horizon_or_no_evidence_changes_nothing():
    base = {"technical": 3.0, "value": 1.0}
    assert statcheck.adjust(base, None, True, ev(), vev()) == (base, {})
    assert statcheck.adjust(base, "long", True, ev(), NO_VALUE) == (base, {"checks": [], "unchecked": ["technical", "value"]})
    w, note = statcheck.adjust(base, "short", True, {}, {})
    assert w == base and "missing" in note["why"]


def test_the_vote_moves_when_the_check_is_on(monkeypatch):
    monkeypatch.setattr(statcheck, "load", lambda p, *a: ev(-0.01, -0.02, "medium") if p == statcheck.EVIDENCE else {})
    # medium: 1.5 x 0.8 each side is a dead heat, so both sides are shown; with technical halved, bullish 0.60 vs 1.20
    split = [F("technical", "bullish", 0.8), F("value", "bearish", 0.8)]
    off = resolve(split, "medium", stat_check=False)
    on = resolve(split, "medium")
    assert off["rule"] == 4 and off["show_both_sides"] and "stat_check" not in off
    assert on["stat_check"]["checks"][0]["factor"] == 0.5 and "stat check" in on["trace"]
    assert (on["rule"], on["stance"], on["show_both_sides"]) == (3, "bearish", False)


def test_risk_limits_and_agreement_ignore_the_check(monkeypatch):
    monkeypatch.setattr(statcheck, "load", lambda p, *a: ev() if p == statcheck.EVIDENCE else vev())
    assert resolve([F("technical", "bullish"), F("value", "bullish")], "medium", stat_check=True)["trace"] == "agents agree"
    risk = Finding(agent="risk", stance="bearish", confidence=0.9, summary="x", risk_flags=["1_breach_recorded"])
    assert resolve([risk, F("technical", "bullish")], "medium", stat_check=True)["rule"] == 1


def test_the_saved_evidence_file_is_readable_and_covers_all_horizons():
    d = statcheck.load()
    assert {r["horizon"] for r in d["rows"]} == {"short", "medium", "long"}
    for h in ("short", "medium", "long"):
        ok, _ = statcheck.technical_passes(h, d)
        assert ok is False        # the committed result: the trend call has not beaten chance at any horizon


@pytest.mark.parametrize("conf", [0.3, 0.5, 0.7, 0.9])
def test_a_margin_of_exactly_the_threshold_wins_whatever_the_float_rounding(conf):
    # short horizon with technical halved: 1.5 x c against 1.0 x c is exactly a 20% margin for every c
    r = resolve([F("technical", "bullish", conf), F("value", "bearish", conf)], "short")
    assert (r["rule"], r["stance"]) == (3, "bullish")


# --- the value analyst's check

def test_value_is_judged_on_a_year_at_the_medium_and_long_horizons_and_not_at_all_at_the_short_one():
    base = {"technical": 1.5, "value": 1.5, "risk": 2.0}
    w, note = statcheck.adjust(base, "medium", True, {}, vev())
    assert w == {"technical": 1.5, "value": 0.75, "risk": 2.0} and note["checks"][0]["agent"] == "value"
    assert "12m bullish minus bearish -1.00%" in note["checks"][0]["why"]
    w, _ = statcheck.adjust({"technical": 1.0, "value": 3.0, "risk": 2.0}, "long", True, {}, vev())
    assert w["value"] == 1.5
    w, note = statcheck.adjust({"technical": 3.0, "value": 1.0, "risk": 2.0}, "short", True, ev(0.02, 0.01, "short"), vev())
    assert w["value"] == 1.0 and note["unchecked"] == ["risk", "value"]          # no test at the short horizon


def test_a_value_signal_that_beat_chance_keeps_its_weight():
    w, note = statcheck.adjust({"value": 3.0, "technical": 1.0}, "long", True, {}, vev(0.03, 0.01))
    assert w["value"] == 3.0 and note["checks"][0]["factor"] == 1.0
    w, _ = statcheck.adjust({"value": 3.0, "technical": 1.0}, "long", True, {}, vev(0.03, -0.01))      # interval spans zero
    assert w["value"] == 1.5
    w, _ = statcheck.adjust({"value": 3.0, "technical": 1.0}, "long", True, {}, vev(-0.01, 0.01))     # wrong way round
    assert w["value"] == 1.5


def test_both_agents_are_checked_together_and_the_trace_names_each(monkeypatch):
    monkeypatch.setattr(statcheck, "load", lambda p, *a: ev(-0.01, -0.02, "long") if p == statcheck.EVIDENCE else vev())
    r = resolve([F("technical", "bullish", 0.9), F("value", "bearish", 0.5), F("risk", "bullish", 0.5)], "long")
    assert [c["agent"] for c in r["stat_check"]["checks"]] == ["technical", "value"]
    assert "technical weight x0.5" in r["trace"] and "value weight x0.5" in r["trace"]
    assert r["stat_check"]["unchecked"] == ["risk"]


def test_a_missing_value_file_leaves_value_alone(monkeypatch):
    monkeypatch.setattr(statcheck, "load", lambda p, *a: ev() if p == statcheck.EVIDENCE else {})
    w, note = statcheck.adjust({"technical": 1.5, "value": 1.5}, "medium", True)
    assert w == {"technical": 0.75, "value": 1.5} and note["unchecked"] == ["value"]


def test_the_saved_value_evidence_is_readable_and_fails_at_the_horizons_it_covers():
    d = statcheck.load(statcheck.VALUE_EVIDENCE)
    assert {r["window"] for r in d["rows"]} == {"12m", "36m"}
    assert statcheck.value_passes("short", d)[0] is None
    for h in ("medium", "long"):
        assert statcheck.value_passes(h, d)[0] is False      # the committed result: the call has not beaten chance


def test_with_both_agents_halved_a_value_technical_clash_keeps_its_verdict():
    # medium: both weights go 1.5 -> 0.75, so a clash between just these two has the same shares as before
    split = [F("technical", "bullish", 0.5), F("value", "bearish", 0.9)]
    off = resolve(split, "medium", stat_check=False)
    on = resolve(split, "medium")
    assert (on["rule"], on["stance"]) == (off["rule"], off["stance"])
