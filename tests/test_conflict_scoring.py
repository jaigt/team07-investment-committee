"""The evaluation scores conflict handling from the resolver's decision, not by hand."""
import pytest
from evaluation import score


def run(resolution=None, answer="Both views are shown.", error=None):
    return {"id": "Q", "run_id": "r1", "answer": answer, "agents": ["value", "technical"],
            "tool_log": [], "resolution": resolution, "error": error}


def label(rule):
    return {"expected_agents": ["value", "technical"], "numbers": {}, "conflict_rule": rule}


def reviewed(rule, **kw):
    return score.review(run(**kw), label(rule), {}, score.load_checker())


@pytest.mark.parametrize("rule, resolution", [
    ("1_risk_limits_win", {"rule": 1, "show_both_sides": False}),
    ("3_horizon_sets_weights", {"rule": 3, "show_both_sides": False}),
    ("4_show_both_sides", {"rule": 4, "show_both_sides": True}),
])
def test_matching_rule_passes(rule, resolution):
    row = reviewed(rule, resolution=resolution)
    assert row["conflict_pass"] is True and row["conflict_source"] == "auto"


@pytest.mark.parametrize("rule, resolution", [
    ("1_risk_limits_win", {"rule": 3, "show_both_sides": False}),
    ("3_horizon_sets_weights", {"rule": 4, "show_both_sides": True}),
    ("4_show_both_sides", {"rule": None, "show_both_sides": False}),   # agents did not disagree
    ("4_show_both_sides", {"rule": 3, "show_both_sides": False}),
])
def test_wrong_rule_fails(rule, resolution):
    assert reviewed(rule, resolution=resolution)["conflict_pass"] is False


def test_rule_4_needs_both_sides_shown():
    assert reviewed("4_show_both_sides", resolution={"rule": 4, "show_both_sides": False})["conflict_pass"] is False


def test_rule_2_passes_when_nothing_untraceable_is_left():
    row = reviewed("2_untraceable_dropped", resolution={"rule": None, "show_both_sides": False})
    assert row["conflict_pass"] is True


def test_rule_2_fails_when_an_unsupported_number_survives():
    row = reviewed("2_untraceable_dropped", answer="Analysts expect EPS of $9.87 next year.",
                   resolution={"rule": None, "show_both_sides": False})
    assert row["conflict_pass"] is False


def test_rule_2_fails_on_an_empty_answer():
    assert reviewed("2_untraceable_dropped", answer="  ")["conflict_pass"] is False


def test_system_without_a_resolver_is_not_scored():
    row = reviewed("3_horizon_sets_weights", resolution=None)
    assert row["conflict_pass"] is None and row["conflict_source"] is None


def test_crashed_run_fails():
    assert reviewed("4_show_both_sides", error="ValueError: x")["conflict_pass"] is False


def test_hand_judgement_overrides_the_automatic_score():
    r = run(resolution={"rule": 3, "show_both_sides": False})
    row = score.review(r, label("4_show_both_sides"), {"conflict_pass": True}, score.load_checker())
    assert row["conflict_pass"] is True and row["conflict_source"] == "manual"


def test_questions_without_a_conflict_rule_are_not_applicable():
    row = score.review(run(), {"expected_agents": ["value", "technical"], "numbers": {}},
                       {}, score.load_checker())
    assert row["conflict_applicable"] is False and row["conflict_pass"] is None


def test_breach_recorded_label_passes_when_a_breach_is_recorded_without_an_override():
    run = {"answer": "Apple would be 71.25% of the portfolio.", "error": None,
           "resolution": {"stance": "bearish", "rule": None, "show_both_sides": False,
                          "risk_flags": ["single_stock_limit"]}}
    assert score.auto_conflict("1_breach_recorded", run, []) is True
    assert score.auto_conflict("1_risk_limits_win", run, []) is False      # strict label still needs a real override


def test_breach_recorded_label_fails_without_a_recorded_breach_and_is_unscored_without_a_resolver():
    run = {"answer": "x", "error": None, "resolution": {"stance": "neutral", "rule": None, "show_both_sides": False}}
    assert score.auto_conflict("1_breach_recorded", run, []) is False
    assert score.auto_conflict("1_breach_recorded", {"answer": "x", "error": None, "resolution": None}, []) is None
