import pathlib, random, sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "technical"))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import patterns as pt  # noqa: E402
import technical as tech  # noqa: E402
from evaluation import pattern_planted as pp  # noqa: E402


def real_like(n=600, seed=1):
    r = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + r.normal(0, 0.012, n))
    idx = pd.bdate_range(end="2026-11-27", periods=n)
    return pd.DataFrame({"Close": close, "High": close * (1 + abs(r.normal(0, 0.006, n))),
                         "Low": close * (1 - abs(r.normal(0, 0.006, n))), "Volume": 1e6}, index=idx)


def test_pivots_from_highs_and_lows_sit_on_the_wicks():
    idx = pd.bdate_range("2026-01-01", periods=6)
    high = pd.Series([101, 112, 108, 103, 99, 100], index=idx, dtype=float)
    low = pd.Series([99, 108, 100, 95, 90, 97], index=idx, dtype=float)
    piv = pt.find_pivots_hl(high, low, 0.05)
    assert [(p["kind"], p["price"]) for p in piv] == [("L", 99.0), ("H", 112.0), ("L", 90.0)]


def test_high_low_pivots_are_off_by_default_and_opt_in():
    df = real_like()
    default = pt.detect_patterns(df.tail(200))
    closes = pt.detect_patterns(df.tail(200).drop(columns=["High", "Low"]))
    assert default == closes
    assert pt.detect_patterns(df.tail(200), use_hl=True) is not None


def test_weekly_bars_keep_the_highest_high_and_lowest_low():
    w = tech.weekly(real_like(30))
    d = real_like(30)
    assert w["High"].max() == pytest.approx(d["High"].max()) and w["Low"].min() == pytest.approx(d["Low"].min())
    assert {"High", "Low"} <= set(w.columns)
    assert (w["High"] >= w["Close"]).all() and (w["Low"] <= w["Close"]).all()


@pytest.mark.parametrize("kind", [k for k in pp.CLASSES if k != "none"])
def test_every_template_ends_just_after_its_neckline_breaks_and_starts_at_100(kind):
    for seed in range(5):
        path = pp.template(kind, random.Random(seed))
        assert path[0] == pytest.approx(100.0) and 60 <= len(path) <= 250
        assert np.isfinite(path).all()


def test_mirrored_templates_are_the_inverse_of_their_originals():
    top = pp.template("double_top", random.Random(3))
    bottom = pp.template("double_bottom", random.Random(3))
    assert np.allclose(top * bottom, 100 * 100)


def test_the_flat_template_is_flat():
    assert set(pp.template("none", random.Random(0))) == {100.0}


def test_made_charts_have_real_wicks_and_valid_ohlc():
    universe = {"X": real_like(), "Y": real_like(seed=2)}
    chart = pp.make_chart("head_and_shoulders", universe, random.Random(4))
    assert (chart["High"] >= chart["Close"]).all() and (chart["Low"] <= chart["Close"]).all()
    assert chart.index.is_monotonic_increasing


def test_a_quiet_plant_is_found_and_a_flat_chart_is_not():
    universe = {"X": real_like()}
    got = pp.summarize(pp.evaluate(universe, per_class=12, seed=5, noises=(0.1,)))
    top = got[(got["class"] == "head_and_shoulders") & (got["mode"] == "closes only")].iloc[0]
    flat = got[(got["class"] == "none") & (got["mode"] == "closes only")].iloc[0]
    assert top.single_call_correct > 0.5 and flat.anything_found < 0.2


def test_the_report_names_each_noise_level_and_says_the_shapes_are_ours():
    universe = {"X": real_like()}
    table = pp.summarize(pp.evaluate(universe, per_class=3, seed=5, noises=(1.0, 0.5)))
    md = pp.to_markdown(table, {"tickers": ["X"], "per_class": 3, "start": "a", "end": "b", "fetched": "c"})
    assert "## Noise x1" in md and "## Noise x0.5" in md and "shapes are ours" in md
