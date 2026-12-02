"""Universe file, cap segments, liquidity percentiles and the panel loader, offline."""
import numpy as np
import pandas as pd
import pytest

from common import costs
from strategy import data, liquidity, universe


def days(n):
    return pd.bdate_range("2016-01-04", periods=n)


def test_dollar_volume_average_is_trailing_and_full_window_only():
    idx = days(100)
    prices = pd.DataFrame({"Close": 10.0, "Volume": np.arange(100.0)}, index=idx)
    dv = liquidity.dollar_volume(prices)
    adv = liquidity.average_dollar_volume(dv, 63)
    assert adv.iloc[:62].isna().all()
    assert adv.iloc[62] == pytest.approx(10 * np.arange(63).mean())
    assert adv.iloc[99] == pytest.approx(10 * np.arange(37, 100).mean())   # days 37..99 only, nothing later


def test_dollar_volume_uses_the_close_as_traded_when_dividends_are_known():
    idx = days(4)
    prices = pd.DataFrame({"Close": [9.0, 9.0, 10.0, 10.0], "Volume": 1.0, "Dividends": [0, 0, 1.0, 0]}, index=idx)
    dv = liquidity.dollar_volume(prices)
    assert dv.iloc[-1] == 10.0 and dv.iloc[0] > 9.0       # the adjusted 9.0 was a higher price as traded
    crsp = pd.DataFrame({"Close": [1.0, 2.0], "Price": [-50.0, 100.0], "Volume": 10.0}, index=days(2))
    assert liquidity.dollar_volume(crsp).tolist() == [500.0, 1000.0]   # an as-traded price wins (CRSP marks bid/ask midpoints negative)


def test_percentile_is_the_share_of_other_stocks_that_traded_less():
    adv = pd.DataFrame({"A": [1.0, 5.0], "B": [2.0, np.nan], "C": [3.0, 1.0]})
    pct = liquidity.percentile(adv)
    assert pct.iloc[0].tolist() == [0.0, 0.5, 1.0]
    assert pct.iloc[1, 0] == 1.0 and np.isnan(pct.iloc[1, 1]) and pct.iloc[1, 2] == 0.0
    assert [costs.liquidity_tier(p) for p in pct.iloc[0]] == ["low", "mid", "high"]
    assert liquidity.percentile_of(5.0, [1, 2, 9, 10]) == 0.5
    assert liquidity.percentile_of(float("nan"), [1, 2]) is None


def test_segments_follow_the_stated_cutoffs():
    assert universe.segment(10e9) == "large" and universe.segment(9.99e9) == "mid"
    assert universe.segment(2e9) == "mid" and universe.segment(1.99e9) == "small"
    assert universe.segment(300e6) == "small" and universe.segment(299e6) is None and universe.segment(None) is None


def test_build_classifies_by_fetched_cap_drops_short_histories_and_ranks_by_liquidity():
    caps = {"BIG": 50e9, "MIDA": 5e9, "MIDB": 3e9, "MIDC": 4e9, "SMA": 1e9, "YOUNG": 5e9, "TINY": 1e8}
    volume = {"BIG": 9e6, "MIDA": 1e6, "MIDB": 3e6, "MIDC": 2e6, "SMA": 1e6, "YOUNG": 9e9, "TINY": 1e6}

    def prices(t, period):
        n = 300 if t == "YOUNG" else universe.MIN_HISTORY_DAYS
        return pd.DataFrame({"Close": 10.0, "Volume": volume[t]}, index=days(n))
    u = universe.build(["BIG", "MIDA"], ["MIDB", "MIDC", "SMA", "YOUNG", "TINY"], per_segment=2,
                       fetch_cap=caps.get, fetch_prices=prices, today="2026-01-02")
    assert u["large"] == ["BIG"] and u["mid"] == ["MIDB", "MIDC"] and u["small"] == ["SMA"]
    assert u["benchmark"] == "SPY" and u["as_of"] == "2026-01-02"
    assert u["market_cap"]["MIDB"] == 3e9 and u["dollar_volume_63d"]["BIG"] == 9e7
    assert universe.membership(u) == {"BIG": "large", "MIDB": "mid", "MIDC": "mid", "SMA": "small"}


def test_the_committed_universe_file_is_well_formed():
    u = universe.load_universe()
    assert u["benchmark"] == "SPY" and len(u["as_of"]) == 10
    members = universe.membership(u)
    assert len(members) == sum(len(u[s]) for s in universe.SEGMENTS)          # no stock in two segments
    hi = {"large": np.inf, "mid": universe.CUTOFFS["large"], "small": universe.CUTOFFS["mid"]}
    for seg in universe.SEGMENTS:
        assert 10 <= len(u[seg]) <= 18, seg
        for t in u[seg]:
            assert universe.CUTOFFS[seg] <= u["market_cap"][t] < hi[seg], t
            assert u["dollar_volume_63d"][t] > 0


def test_wrds_source_is_loaded_lazily_and_carries_caps(monkeypatch):
    from datalayer import wrds_extract
    calls = []

    def fake(ticker, start=None, end=None, log=None):
        calls.append((ticker, start, end))
        return pd.DataFrame({"Close": [10.0, 11.0], "Volume": [100.0, 200.0], "Cap": [1e9, 1.1e9]}, index=days(2))
    monkeypatch.setattr(wrds_extract, "get_wrds_prices", fake, raising=False)
    p = data.load_panel(["AAA", "BBB"], source="wrds")
    assert calls == [("AAA", None, None), ("BBB", None, None)]
    assert p.cap is not None and p.cap.loc[days(2)[1], "AAA"] == 1.1e9
    assert p.dollar_volume.loc[days(2)[1], "BBB"] == 2200.0 and "WRDS" in p.source


def test_panel_keeps_gaps_as_missing_not_filled():
    a = pd.DataFrame({"Close": [1.0, 2.0, 3.0], "Volume": 1.0}, index=days(3))
    b = pd.DataFrame({"Close": [5.0, 6.0], "Volume": 1.0}, index=days(3)[[0, 2]])
    p = data.from_frames({"A": a, "B": b})
    assert np.isnan(p.close.loc[days(3)[1], "B"]) and p.cap is None
