import pathlib, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "technical"))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
from evaluation import pattern_chance as pc  # noqa: E402
from evaluation import pattern_matched as pm  # noqa: E402


def stock(n=900, seed=1, drift=0.0004, vol=0.015):
    r = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + r.normal(drift, vol, n))
    return pd.DataFrame({"Close": close, "Volume": 1e6}, index=pd.bdate_range(end="2026-11-27", periods=n))


def test_a_surrogate_keeps_the_returns_but_not_their_order():
    p = stock()
    s = pc.surrogate(p, np.random.default_rng(0))
    r_real, r_fake = p["Close"].pct_change().dropna(), s["Close"].pct_change().dropna()
    assert s["Close"].iloc[0] == p["Close"].iloc[0] and (s.index == p.index).all()
    assert np.allclose(np.sort(r_real.to_numpy()), np.sort(r_fake.to_numpy()))
    assert not np.allclose(r_real.to_numpy(), r_fake.to_numpy())
    assert s["Close"].iloc[-1] == pytest.approx(p["Close"].iloc[-1])      # same product of returns, so same end price


def test_rates_count_patterns_per_hundred_test_days():
    events = [{"pattern": "double_top", "direction": "bearish"}] * 3 + [{"pattern": "double_bottom", "direction": "bullish"}]
    got = pc.rates(events, 200)
    assert got[("double_top", "bearish")] == pytest.approx(1.5) and got[("double_bottom", "bullish")] == pytest.approx(0.5)


def test_compare_and_summarize_report_real_against_shuffled():
    res = [pc.compare(stock(seed=s), f"S{s}", n_surrogates=2) for s in (1, 2)]
    assert all(r["test_days"] > 50 for r in res)
    t = pc.summarize(res)
    assert {"real_rate", "chance_rate", "ratio", "stocks_above_chance", "more_than_chance"} <= set(t.columns)
    md = pc.to_markdown(t, {"tickers": ["S1", "S2"], "surrogates": 2, "source": "x", "start": "a", "end": "b", "fetched": "c"})
    assert "shuffled" in md.lower() and "ratio near 1" in md.lower()


def test_pure_noise_gives_a_ratio_near_one():
    # a stock that IS a shuffled series cannot have more structure than its own shuffles
    base = stock(seed=3)
    noise = pc.surrogate(base, np.random.default_rng(9))
    t = pc.summarize([pc.compare(noise, "N", n_surrogates=4)])
    busy = t[(t.real_rate + t.chance_rate) > 1.0]
    assert len(busy) and busy.ratio.between(0.4, 2.5).all()


def test_matched_days_have_a_similar_prior_trend_and_exclude_the_day_itself():
    close = stock(seed=4)["Close"].to_numpy()
    i = 500
    pool = pm.matched_days(close, i, 260, 800)
    assert i not in pool and pool
    assert all(abs(pm.prior_return(close, j) - pm.prior_return(close, i)) <= pm.TOLERANCE for j in pool)


def test_evaluate_gives_each_trade_a_random_and_a_matched_comparison():
    rows, skipped = pm.evaluate(stock(n=2500, seed=6, vol=0.02), "T")
    assert skipped >= 0
    if rows:
        assert {"r", "random_r", "matched_r", "prior_return", "matches"} <= set(rows[0])
        assert all(r["matches"] >= pm.MIN_MATCHES for r in rows)
        t = pm.summarize(rows)
        md = pm.to_markdown(t, {"tickers": ["T"], "skipped": skipped, "source": "x", "start": "a", "end": "b", "fetched": "c"})
        assert "Edge vs matched days" in md and "prior 63-day return" in md
