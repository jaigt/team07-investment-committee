"""The value check: its stance rule is the live analyst's, and a test date sees nothing that was not yet public."""
import itertools
import pathlib
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from evaluation import value_check as vc  # noqa: E402


def test_the_stance_rule_is_the_live_analysts_view():
    import value_analyst as va
    grid = [None, -0.5, -0.11, -0.10, -0.05, 0.0, 0.05, 0.10, 0.11, 0.5]
    for h, p in itertools.product(grid, grid):
        snap = {"pe_vs_history": h, "pe_vs_peers": p}
        assert vc.stance_from(h, p) == va.view(snap), (h, p)


def test_the_band_and_peer_limit_match_the_live_analyst():
    import value_analyst as va
    assert vc.BAND == va.BAND and vc.MAX_PEERS == va.MAX_PEERS and vc.STALE_DAYS == va.STALE_DAYS


def quarters(dates, ni, lag=45):
    d = pd.to_datetime(dates)
    return pd.DataFrame({"datadate": d, "niq": ni, "available_date": d + pd.to_timedelta(lag, unit="D")})


def test_a_quarter_not_yet_reported_is_not_used():
    q = quarters(["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"], [10, 10, 10, 10])
    t = pd.Timestamp("2025-01-15")        # the December quarter reports on 14 Feb
    assert vc.ttm_pe(400, q, t) is None                                  # only three quarters were public
    assert vc.ttm_pe(400, q, pd.Timestamp("2025-02-20")) == pytest.approx(10.0)


def test_a_loss_or_a_stale_run_gives_no_pe():
    q = quarters(["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"], [10, 10, -50, 10])
    assert vc.ttm_pe(400, q, pd.Timestamp("2025-03-01")) is None
    ok = quarters(["2021-03-31", "2021-06-30", "2021-09-30", "2021-12-31"], [10, 10, 10, 10])
    assert vc.ttm_pe(400, ok, pd.Timestamp("2025-03-01")) is None        # older than the live analyst's limit


def test_history_pe_uses_only_years_public_by_the_test_date():
    cap = pd.Series([100.0, 200.0, 300.0], index=pd.to_datetime(["2020-12-31", "2021-12-31", "2022-12-31"]))
    a = pd.DataFrame({"datadate": pd.to_datetime(["2020-12-31", "2021-12-31", "2022-12-31"]), "ni": [10.0, 10.0, 10.0],
                      "available_date": pd.to_datetime(["2021-03-31", "2022-03-31", "2023-03-31"])})
    assert vc.history_pe(cap, a, pd.Timestamp("2022-06-30")) == pytest.approx(15.0)   # years ending 2020 and 2021: 10, 20
    assert vc.history_pe(cap, a, pd.Timestamp("2021-06-30")) is None                  # one year is not a history
    assert vc.history_pe(cap, a, pd.Timestamp("2023-06-30")) == pytest.approx(20.0)   # 10, 20, 30


def test_peers_are_the_first_four_others_in_the_group():
    g = {"tech": ["A", "B", "C", "D", "E", "F"]}
    assert vc.peers_of("A", g) == ["B", "C", "D", "E"] and vc.peers_of("F", g) == ["A", "B", "C", "D"]
    assert vc.peers_of("Z", g) == []


def rows(bull, bear, neutral=(), dates=6, window="12m"):
    out = []
    for i in range(dates):
        t = pd.Timestamp("2020-01-31") + pd.DateOffset(months=i)
        for stance, rets in (("bullish", bull), ("bearish", bear), ("neutral", neutral)):
            out += [{"ticker": f"{stance[0]}{k}", "date": t, "window": window, "stance": stance,
                     "fwd_return": r + 0.001 * i} for k, r in enumerate(rets)]
    return pd.DataFrame(out)


def test_a_call_that_works_passes_and_one_that_does_not_fails():
    good = vc.summarize(rows([0.30, 0.28, 0.32, 0.31], [0.0, 0.02, -0.02, 0.01], [0.15, 0.14, 0.16]), {"12m": 12})
    assert vc.passes(good, "12m") is True
    bad = vc.summarize(rows([0.0, 0.02, -0.02, 0.01], [0.30, 0.28, 0.32, 0.31], [0.15, 0.14, 0.16]), {"12m": 12})
    assert vc.passes(bad, "12m") is False
    assert vc.passes(good, "36m") is None


def test_a_date_with_too_few_bullish_or_bearish_stocks_is_left_out():
    d = vc.per_date(rows([0.1, 0.1], [0.0, 0.0, 0.0, 0.0], dates=3))
    assert d.empty
    assert len(vc.per_date(rows([0.1, 0.1, 0.1], [0.0, 0.0, 0.0], dates=3))) == 3


def test_the_verdict_separates_inconclusive_from_evidence_against():
    against = vc.summarize(rows([0.0, 0.02, -0.02, 0.01], [0.30, 0.28, 0.32, 0.31], [0.15, 0.14, 0.16]), {"12m": 12})
    assert vc.verdict(against, "12m") == "against"
    good = vc.summarize(rows([0.30, 0.28, 0.32, 0.31], [0.0, 0.02, -0.02, 0.01], [0.15, 0.14, 0.16]), {"12m": 12})
    assert vc.verdict(good, "12m") == "passes"
    t = good.copy()
    t.loc[t.stance == "bullish", ["edge_low", "spread_low", "spread_high"]] = [-0.01, -0.05, 0.05]
    assert vc.verdict(t, "12m") == "inconclusive"


def test_coverage_counts_peer_rows_and_dropped_dates():
    r = rows([0.1, 0.1, 0.1], [0.0, 0.0, 0.0], dates=3)
    r["pe_vs_history"] = 0.2
    r["pe_vs_peers"] = None
    r.loc[r.ticker == "b0", "pe_vs_peers"] = 0.3
    thin = rows([0.1], [0.0], dates=1)
    thin["date"] = pd.Timestamp("2019-06-28")
    thin["pe_vs_history"], thin["pe_vs_peers"] = 0.2, None
    c = vc.coverage(pd.concat([r, thin]))
    assert c["dates_total"] == 4 and c["dates_dropped"] == 1 and c["dropped_by_year"] == {"2019": 1}
    assert c["peer_tickers"] == ["b0"] and 0 < c["peer_share"] < c["history_share"] == 1.0


def test_the_json_has_the_shape_the_vote_reads():
    import json
    t = vc.summarize(rows([0.3, 0.3, 0.3], [0.0, 0.0, 0.0], [0.1, 0.1, 0.1]), {"12m": 12})
    meta = {"prices": "x", "first": "a", "last": "b", "extract_date": "c", "coverage": {}}
    d = json.loads(vc.to_json(t, meta))
    assert d["agent"] == "value" and {r["window"] for r in d["rows"]} == {"12m"}
    assert {"stance", "edge", "edge_low", "bull_minus_bear", "spread_low", "spread_high", "block_months"} <= set(d["rows"][0])
