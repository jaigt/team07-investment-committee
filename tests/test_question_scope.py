"""What a question asks for (window, forms, series) is read from its words; no network is used."""
from datetime import date

import pytest

from question_scope import Scope, scope_for

TODAY = date(2026, 11, 21)


def s(question):
    return scope_for(question, TODAY)


def test_a_question_without_a_window_gets_the_defaults_the_answer_key_uses():
    d = s("What's the 10-year yield?")
    assert (d.return_days, d.filing_days, d.earnings_days) == (7, 14, 14)
    assert d.forms == ("8-K",) and d.yields == ("DGS10",) and d.indices == ()
    assert d.price_period == "1mo"


@pytest.mark.parametrize("question, days", [
    ("How did Apple move over the last 60 days?", 60),
    ("How has Nvidia performed in the past six weeks?", 42),
    ("Apple's return over the last three months?", 90),
    ("Did Tesla perform well in the last 2 weeks?", 14),
])
def test_return_windows_are_read_from_the_question(question, days):
    d = s(question)
    assert d.return_days == days
    assert d.price_period != "1mo" or days <= 20


def test_dates_and_calendar_periods_count_back_from_today():
    assert s("How has Apple done since 1 November?").return_days == 20
    assert s("How has Apple done this quarter?").return_days == 51


def test_filing_questions_set_the_filing_window_not_the_return_window():
    d = s("Did Tesla file any 8-Ks in the last 30 days?")
    assert d.filing_days == 30 and d.return_days == 7 and d.forms == ("8-K",)


def test_the_form_is_taken_from_the_question():
    assert s("Has Microsoft filed a 10-K recently?").forms == ("10-K",)
    assert set(s("Any filings from Tesla in the last 30 days?").forms) == {"8-K", "10-K", "10-Q"}


def test_other_series_and_indices_are_picked_up():
    assert "DGS2" in s("What is the 2-year yield?").yields
    assert "DIA" in s("How is the Dow doing this week?").indices
