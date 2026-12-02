import pathlib, sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "agents" / "technical"))
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
from evaluation import range_coverage as rc  # noqa: E402


def steady(n=2500, vol=0.01, seed=3):
    r = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + r.normal(0, vol, n))
    return pd.DataFrame({"Close": close}, index=pd.bdate_range(end="2026-11-27", periods=n))


def test_on_steady_volatility_the_range_holds_about_two_thirds_of_months():
    rows = rc.scan(steady(), "S", step=3)
    t = rc.summarize(rows).set_index("version")
    blend = t.loc["blend (what the analyst uses)"]
    assert abs(blend.inside_1 - rc.EXPECTED_1) < 0.05 and abs(blend.inside_2 - rc.EXPECTED_2) < 0.04
    assert 0.9 < blend.z_std < 1.1


def test_a_range_that_is_too_narrow_shows_up_as_low_coverage():
    df = pd.DataFrame(rc.scan(steady(), "S", step=3))
    df["blend"] = df["blend"] / 2
    assert rc.coverage(df, "blend")["inside_1"] < 0.45


def test_scan_uses_only_the_past_and_the_report_states_the_expected_share():
    rows = rc.scan(steady(800), "S", step=10)
    assert rows and all(r["date"] < "2026-11-27" for r in rows)
    md = rc.to_markdown(rc.summarize(rows), {"tickers": ["S"], "step": 10, "source": "x", "start": "a", "end": "b", "fetched": "c"})
    assert "68%" in md and "blend (what the analyst uses)" in md
