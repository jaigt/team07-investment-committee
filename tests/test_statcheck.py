"""The statistical check on the conflict vote: on by default, technical only, evidence from signal_check."""
import json
import pytest
import statcheck
from common.contract import Finding
from resolver import resolve


def F(agent, stance, conf=0.7):
    return Finding(agent=agent, stance=stance, confidence=conf, summary="x")


def ev(spread=-0.01, low=-0.01, horizon="medium"):
    return {"rows": [{"horizon": horizon, "stance": "bullish", "bull_minus_bear": spread, "edge_low": low}]}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("CONFLICT_STAT_CHECK", raising=False)
    monkeypatch.delenv("CONFLICT_STAT_FACTOR", raising=False)


def test_on_by_default_and_off_when_asked(monkeypatch):
    split = [F("technical", "bullish", 0.5), F("value", "bearish", 0.8)]
    assert statcheck.enabled() and "stat_check" in resolve(split, "medium")
    base = resolve(split, "medium", stat_check=False)
    assert "stat_check" not in base
    for off in ("0", "false", "no", "off"):
        monkeypatch.setenv("CONFLICT_STAT_CHECK", off)
        assert not statcheck.enabled() and resolve(split, "medium") == base


def test_the_argument_beats_the_environment(monkeypatch):
    assert statcheck.enabled() and statcheck.enabled(True) and not statcheck.enabled(False)
    monkeypatch.setenv("CONFLICT_STAT_CHECK", "0")
    assert not statcheck.enabled() and statcheck.enabled(True)


def test_a_technical_signal_that_failed_loses_weight_and_the_trace_says_why():
    w, note = statcheck.adjust({"technical": 1.5, "value": 1.5, "risk": 2.0}, "medium", True, ev())
    assert w == {"technical": 0.75, "value": 1.5, "risk": 2.0}
    assert note["agent"] == "technical" and note["factor"] == 0.5 and note["unchecked"] == ["risk", "value"]
    assert "bullish minus bearish -1.00%" in note["why"]


def test_a_signal_that_beat_chance_keeps_its_weight():
    w, note = statcheck.adjust({"technical": 3.0, "value": 1.0}, "short", True, ev(0.02, 0.01, "short"))
    assert w["technical"] == 3.0 and note["factor"] == 1.0
    w, _ = statcheck.adjust({"technical": 3.0, "value": 1.0}, "short", True, ev(0.02, -0.01, "short"))   # interval spans zero
    assert w["technical"] == 1.5


def test_no_horizon_or_no_evidence_changes_nothing():
    base = {"technical": 3.0, "value": 1.0}
    assert statcheck.adjust(base, None, True, ev()) == (base, {})
    assert statcheck.adjust(base, "long", True, ev()) == (base, {"agent": "technical", "factor": 1.0,
        "why": "no signal-check rows for the long horizon", "unchecked": ["value"]})
    w, note = statcheck.adjust(base, "short", True, {})
    assert w == base and "missing" in note["why"]


def test_the_vote_moves_when_the_check_is_on(monkeypatch):
    monkeypatch.setattr(statcheck, "load", lambda *a: ev(-0.01, -0.02, "medium"))
    # medium: 1.5 x 0.8 each side is a dead heat, so both sides are shown; with technical halved, bullish 0.60 vs 1.20
    split = [F("technical", "bullish", 0.8), F("value", "bearish", 0.8)]
    off = resolve(split, "medium", stat_check=False)
    on = resolve(split, "medium")
    assert off["rule"] == 4 and off["show_both_sides"] and "stat_check" not in off
    assert on["stat_check"]["factor"] == 0.5 and "stat check" in on["trace"]
    assert (on["rule"], on["stance"], on["show_both_sides"]) == (3, "bearish", False)


def test_risk_limits_and_agreement_ignore_the_check(monkeypatch):
    monkeypatch.setattr(statcheck, "load", lambda *a: ev())
    assert resolve([F("technical", "bullish"), F("value", "bullish")], "medium", stat_check=True)["trace"] == "agents agree"
    risk = Finding(agent="risk", stance="bearish", confidence=0.9, summary="x", risk_flags=["1_breach_recorded"])
    assert resolve([risk, F("technical", "bullish")], "medium", stat_check=True)["rule"] == 1


def test_factor_env_is_bounded(monkeypatch):
    monkeypatch.setenv("CONFLICT_STAT_FACTOR", "0.25")
    assert statcheck.factor() == 0.25
    monkeypatch.setenv("CONFLICT_STAT_FACTOR", "7")
    assert statcheck.factor() == 0.5
    monkeypatch.setenv("CONFLICT_STAT_FACTOR", "abc")
    assert statcheck.factor() == 0.5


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
