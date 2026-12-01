import pytest

from datalayer import edgar
from datalayer.fundamentals import ttm_parts, ttm_value


def eps(start, end, val, form, filed):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed}


FY = eps("2025-01-01", "2025-12-31", 4.0, "10-K", "2026-02-01")
FY_A = eps("2025-01-01", "2025-12-31", 8.0, "10-K/A", "2026-02-01")        # same-day correction
YTD = eps("2026-01-01", "2026-06-30", 3.0, "10-Q", "2026-08-01")
YTD_A = eps("2026-01-01", "2026-06-30", 3.5, "10-Q/A", "2026-08-01")
PRIOR = eps("2025-01-01", "2025-06-30", 1.5, "10-Q", "2026-08-01")


@pytest.mark.parametrize("annual", [[FY, FY_A], [FY_A, FY]])
def test_a_same_day_10k_amendment_wins_in_both_ttm_and_the_annual_series(annual):
    entries = [*annual, YTD, PRIOR]
    assert ttm_value(ttm_parts(entries, "2025-12-31")) == pytest.approx(9.5)       # 8 + 3 - 1.5
    _, series = edgar._annual_filed({"EPS": {"units": {"USD/shares": entries}}}, ["EPS"], "USD/shares", True)
    assert series["2025-12-31"] == ("2026-02-01", 8.0)


@pytest.mark.parametrize("quarters", [[YTD, YTD_A], [YTD_A, YTD]])
def test_a_same_day_10q_amendment_wins(quarters):
    assert ttm_value(ttm_parts([FY, *quarters, PRIOR], "2025-12-31")) == pytest.approx(4.0 + 3.5 - 1.5)


def test_a_later_filing_still_beats_a_same_day_amendment():
    later = eps("2025-01-01", "2025-12-31", 5.0, "10-K", "2026-03-01")
    assert ttm_value(ttm_parts([FY_A, later, YTD, PRIOR], "2025-12-31")) == pytest.approx(6.5)
