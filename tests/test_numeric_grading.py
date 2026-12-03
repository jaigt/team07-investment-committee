"""The numeric grader reads the key's figures from the answer text, the same way for every system."""
from evaluation import score as sc

F = lambda v, tol, unit: {"value": v, "abs_tol": tol, "unit": unit}


def test_a_percentage_is_read_as_a_fraction_only_for_fraction_figures():
    assert sc.number_stated("Revenue grew 17.79% last year.", F(0.17788, 0.001, "fraction")) == "strict"
    assert sc.number_stated("Revenue grew 17.8%.", F(0.17788, 0.001, "fraction")) == "strict"
    assert sc.number_stated("Revenue grew 18%.", F(0.17788, 0.001, "fraction")) == "as_stated"
    assert sc.number_stated("The P/E is 17.8.", F(0.178, 0.001, "fraction")) is None          # no % sign


def test_a_figure_passes_at_its_own_precision_but_not_a_one_digit_one():
    assert sc.number_stated("about 20% higher", F(0.2049, 0.001, "fraction")) == "as_stated"
    assert sc.number_stated("about 20% higher", F(0.17, 0.001, "fraction")) is None
    assert sc.number_stated("up 5%", F(0.049, 0.0005, "fraction")) is None          # one digit: too coarse


def test_scales_dollars_and_multiples():
    assert sc.number_stated("Free cash flow was $4.7 billion.", F(4.741e9, 5e7, "USD")) == "strict"
    assert sc.number_stated("Free cash flow was $4.7 billion.", F(4.68e9, 1e7, "USD")) == "as_stated"
    assert sc.number_stated("Free cash flow was $4.74 billion.", F(4.741e9, 5e7, "USD")) == "strict"
    assert sc.number_stated("COST trades at 52.5x earnings.", F(52.5188, 0.1, "multiple")) == "strict"
    assert sc.number_stated("It closed at $151.72.", F(151.7200012, 0.05, "price")) == "strict"
    assert sc.number_stated("RSI is 39.7.", F(39.6976, 0.5, "score")) == "strict"


def test_signs_dates_and_years_are_not_mistaken_for_figures():
    assert sc.number_stated("Yields fell 0.12 points.", F(-0.12, 0.005, "score")) == "strict"
    assert sc.number_stated("As of 2025-12-31 the stock was flat.", F(12.0, 0.5, "price")) is None
    assert sc.number_stated("In 2026 it rose.", F(2026.0, 0.5, "price")) is None


def test_a_missing_figure_fails_and_an_error_run_scores_nothing():
    label = {"expected_agents": ["value"], "numbers": {"pe": F(52.5, 0.1, "multiple"), "g": F(0.17, 0.001, "fraction")}}
    run = {"id": "Q1", "run_id": "r", "answer": "It trades at 52.5x.", "tool_log": [], "agents": ["value"]}

    class NoChecker:
        @staticmethod
        def check(*a, **k):
            return type("R", (), {"dropped": [], "verified": []})()
    row = sc.review(run, label, {}, NoChecker)
    assert row["numbers"] == {"pe": True, "g": False} and row["numbers_source"] == "answer_text"
    row = sc.review({**run, "error": "boom", "answer": ""}, label, {}, NoChecker)
    assert row["numbers"] == {"pe": False, "g": False}


def test_numbers_given_by_a_judgement_still_win():
    label = {"expected_agents": [], "numbers": {"pe": F(52.5, 0.1, "multiple")}}
    run = {"id": "Q1", "run_id": "r", "answer": "nothing", "tool_log": [], "agents": []}

    class NoChecker:
        @staticmethod
        def check(*a, **k):
            return type("R", (), {"dropped": [], "verified": []})()
    row = sc.review(run, label, {"numbers": {"pe": 52.55}}, NoChecker)
    assert row["numbers"] == {"pe": True} and row["numbers_source"] == "given"


def test_basis_points_are_read_as_a_fraction_and_an_index_as_a_bare_number():
    assert sc.number_stated("The yield is 14 basis points higher.", F(0.0014, 0.001, "fraction")) == "strict"
    assert sc.number_stated("The yield is 14 basis points higher.", F(14.0, 0.5, "score")) is None
    assert sc.number_stated("The concentration index (HHI) is 0.4035.", F(0.40346, 0.001, "index")) == "strict"
