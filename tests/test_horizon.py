import csv, pathlib
import pytest
from horizon import infer_horizon

CSV = pathlib.Path(__file__).parents[1] / "evaluation/queries/questions_draft.csv"


@pytest.mark.parametrize("q,expected", [
    ("I want to trade Tesla over the next two weeks. Is it a good setup?", "short"),
    ("Costco has a strong uptrend but looks expensive. Should I hold it for 10 years?", "long"),
    ("I retire in a year. JPMorgan looks cheap but its price is falling. Is it still a good buy?", "medium"),
    ("Nvidia looks overextended but its growth is strong. Would you add to it for the long term?", "long"),
    ("I plan to hold this for a couple of months", "short"),
    ("I will hold it for six months", "medium"),
    ("I want to invest for the next decade", "long"),
    ("Is this good for a short-term trade?", "short"),
    ("Is Crocs cheap, and should I worry about its recent drop?", None),
])
def test_examples(q, expected):
    assert infer_horizon(q) == expected


@pytest.mark.parametrize("q", [
    "How has VTI performed over the past year, and how volatile has it been?",
    "What has changed in my portfolio since I last looked?",
    "Has Tesla had any major filings in the last month, and should I hold it?",   # lookback only
    "What did I hold two weeks ago?",
    "Is Amazon cheap, and what do analysts expect for its earnings next year?",   # about the company, not the user
    "Is Apple a buy, and what is the CEO planning to announce next quarter?",
    "Give me a weekly briefing on Apple.",
])
def test_ignores_lookbacks_and_company_dates(q):
    assert infer_horizon(q) is None


def test_mixed_horizons_return_none():
    assert infer_horizon("I want to trade it for two weeks but hold it for 10 years") is None


def test_case_and_empty():
    assert infer_horizon("") is None
    assert infer_horizon("SHOULD I HOLD IT FOR 10 YEARS?") == "long"


def test_all_60_eval_questions():
    """Only the questions where the user states their own horizon get one."""
    expected = {"Q40": "long", "Q41": "short", "Q44": "long", "Q48": "medium"}
    got = {r["id"]: infer_horizon(r["question"]) for r in csv.DictReader(open(CSV))}
    assert len(got) == 60
    assert {k: v for k, v in got.items() if v} == expected
