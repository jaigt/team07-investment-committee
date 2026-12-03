"""Conflict rules 1, 3, 4 on the shape of the 10 conflict questions (Q39-Q48)."""
import pytest
from common.contract import Finding
import resolver


def resolve(findings, horizon=None):
    """These tests are about rules 1, 3 and 4 and the hand-set horizon weights, so the statistical check stays out of them."""
    return resolver.resolve(findings, horizon, stat_check=False)


def F(agent, stance, conf=0.7, flags=()):
    return Finding(agent=agent, stance=stance, confidence=conf, summary="x",
                   risk_flags=list(flags))


# ---- rule 4: no horizon, agents split (Q39, Q45) ----
def test_q39_no_horizon_shows_both_sides():
    r = resolve([F("value", "bullish"), F("technical", "bearish")], None)
    assert r["rule"] == 4 and r["show_both_sides"] and r["stance"] == "neutral"

def test_q45_no_horizon_shows_both_sides():
    r = resolve([F("value", "bullish", 0.8), F("technical", "bearish", 0.6)], None)
    assert r["rule"] == 4 and r["show_both_sides"]


# ---- rule 3: horizon sets weights (Q40, Q41, Q44, Q48) ----
def test_q40_long_horizon_leans_on_value():
    r = resolve([F("value", "bullish"), F("technical", "bearish")], "long")
    assert (r["rule"], r["stance"], r["show_both_sides"]) == (3, "bullish", False)

def test_q41_short_horizon_leans_on_trend():
    r = resolve([F("value", "bearish"), F("technical", "bullish")], "short")
    assert (r["rule"], r["stance"]) == (3, "bullish")

def test_q44_long_horizon_leans_on_value_against_uptrend():
    r = resolve([F("value", "bearish"), F("technical", "bullish")], "long")
    assert (r["rule"], r["stance"]) == (3, "bearish")

def test_q48_short_horizon_trend_and_risk_beat_value():
    r = resolve([F("value", "bullish"), F("technical", "bearish"), F("risk", "bearish")], "short")
    assert (r["rule"], r["stance"]) == (3, "bearish")

def test_same_split_flips_with_horizon():
    fs = [F("value", "bullish"), F("technical", "bearish")]
    assert resolve(fs, "short")["stance"] == "bearish"
    assert resolve(fs, "long")["stance"] == "bullish"

def test_horizon_too_close_falls_to_rule_4():
    r = resolve([F("value", "bullish", 0.5), F("technical", "bearish", 0.5)], "medium")
    assert r["rule"] == 4 and r["show_both_sides"]

def test_low_confidence_can_lose_the_weighted_vote():
    r = resolve([F("value", "bullish", 0.1), F("technical", "bearish", 0.9)], "long")
    assert (r["rule"], r["stance"]) == (3, "bearish")


# ---- rule 1: risk limits win (Q42, Q43) ----
def test_q42_risk_limit_overrides_bullish_value():
    r = resolve([F("value", "bullish"), F("risk", "bearish", 0.9, ["single_stock_limit"])], None)
    assert (r["rule"], r["stance"], r["show_both_sides"]) == (1, "bearish", False)

def test_q43_risk_limit_beats_horizon_weights():
    fs = [F("value", "bullish"), F("technical", "bullish"),
          F("risk", "bearish", 0.9, ["single_stock_limit"])]
    for h in (None, "short", "long"):
        assert resolve(fs, h)["rule"] == 1

def test_rule_1_names_the_breach_in_the_trace():
    r = resolve([F("value", "bullish"), F("risk", "neutral", 0.9, ["sector_limit"])], "long")
    assert "sector_limit" in r["trace"] and r["rule"] == 1

def test_breach_with_nobody_disagreeing_is_not_a_conflict():
    r = resolve([F("value", "bearish"), F("risk", "bearish", 0.9, ["single_stock_limit"])], None)
    assert r["rule"] is None and r["stance"] == "bearish"


# ---- no conflict, edge cases ----
def test_agreement_has_no_rule():
    r = resolve([F("value", "bullish"), F("technical", "bullish")], None)
    assert (r["rule"], r["stance"], r["show_both_sides"]) == (None, "bullish", False)

def test_neutral_does_not_count_as_a_side():
    r = resolve([F("value", "bullish"), F("technical", "neutral")], None)
    assert r["rule"] is None and r["stance"] == "bullish"

def test_all_neutral():
    assert resolve([F("value", "neutral"), F("risk", "neutral")], "long")["stance"] == "neutral"

def test_no_findings():
    assert resolve([], "long")["rule"] is None

def test_briefer_never_votes():
    r = resolve([F("value", "bullish"), F("technical", "bearish"), F("briefer", "bullish", 1.0)], "short")
    assert r["stance"] == "bearish"

def test_unknown_horizon_is_an_error():
    with pytest.raises(ValueError):
        resolve([F("value", "bullish"), F("technical", "bearish")], "forever")


# ---- rule 2 sits upstream: an untraceable claim never reaches resolve (Q46, Q47) ----
def test_q46_untraceable_analyst_claim_is_dropped_by_checker():
    import factcheck
    log = [{"id": 1, "run_id": "r", "status": "ok", "tool": "value_snapshot",
            "output": {"pe_ratio": 31.2}}]
    res = factcheck.check("Amazon trades at 31.2x earnings. Analysts expect earnings of $7.85 per share next year.", log, run_id="r")
    assert "31.2" in res.clean_text and "7.85" not in res.clean_text


# ---- rule 4 reports which way the vote leans ----
def test_no_horizon_lean_follows_confidence_weighted_vote():
    r = resolve([F("value", "bullish", 0.8), F("technical", "bearish", 0.5)], None)
    assert (r["rule"], r["show_both_sides"], r["stance"], r["lean"]) == (4, True, "neutral", "bullish")
    assert r["votes"] == {"bullish": 0.8, "bearish": 0.5}

def test_no_horizon_every_agent_counts_the_same():
    r = resolve([F("value", "bullish", 0.6), F("technical", "bearish", 0.5), F("risk", "bearish", 0.4)], None)
    assert r["lean"] == "bearish"          # 0.9 vs 0.6, risk counts like any other agent

def test_dead_heat_has_no_lean():
    r = resolve([F("value", "bullish", 0.7), F("technical", "bearish", 0.7)], None)
    assert r["rule"] == 4 and r["lean"] is None

def test_too_close_with_horizon_still_leans_but_shows_both():
    r = resolve([F("value", "bullish", 0.5), F("technical", "bearish", 0.45)], "medium")
    assert r["rule"] == 4 and r["show_both_sides"] and r["lean"] == "bullish"

def test_lean_never_changes_the_stance():
    r = resolve([F("value", "bullish", 0.9), F("technical", "bearish", 0.2)], None)
    assert r["stance"] == "neutral" and r["lean"] == "bullish"

def test_lean_only_on_rule_4():
    assert "lean" not in resolve([F("value", "bullish"), F("technical", "bearish")], "long")
