"""Momentum and reversal weights for each horizon, fitted by walk-forward regression and tested out of sample.

Every STEP trading days each stock with a year of history gets its momentum and reversal scores (strategy.signals)
and its forward return over the horizon (short = 21 trading days, medium = 63, long = 252, as in
evaluation/signal_check.py). The target is the forward return minus the same-day average of the stocks in the set,
so the fit asks which stocks did better than the rest, not whether the market rose.

    excess forward return = a + b_mom * momentum + b_rev * reversal

Walk-forward: an expanding training window, then an embargo, then a test window of TEST_LEN days, repeated. The
embargo is at least MIN_EMBARGO trading days and never shorter than the forward window, so no training label
overlaps a test day. Out of sample, each test date gets the rank correlation across stocks between the fitted
score and the excess return; their mean has a block-bootstrap interval with blocks as long as the forward window.

The weights the live analyst would use are the full-sample coefficients scaled so |w_mom| + |w_rev| = 1, the
same scale as its current (1, 0).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from strategy import signals, stats

FORWARD = {"short": 21, "medium": 63, "long": 252}
MIN_EMBARGO = 63
STEP = 5
TRAIN_MIN = 504      # trading days of samples before the first test window
TEST_LEN = 63
FEATURES = ["momentum", "reversion"]
PARTS = [*signals.MOMENTUM_WEIGHTS, *signals.REVERSAL_WEIGHTS]

ADOPTION_RULE = (
    "A horizon's fitted weights replace the analyst's momentum-only (1, 0) only if (1) the pooled out-of-sample "
    "rank correlation between the fitted score and the forward excess return has a 95% block-bootstrap interval "
    "entirely above zero, and (2) the fitted momentum weight is not negative. Rule 2 is there because the analyst's "
    "wording and its trend guard read a rising trend as bullish; a negative momentum weight would make it a "
    "contrarian analyst, which is a change of design and not a reweighting.")


def embargo(days: int) -> int:
    return max(MIN_EMBARGO, days)


def _forward(close: pd.DataFrame, days: int) -> pd.DataFrame:
    """Forward return over `days` of each stock's own trading days, on the shared index."""
    return pd.DataFrame({t: (lambda s: s.shift(-days) / s - 1)(close[t].dropna()) for t in close.columns}
                        ).reindex(close.index)


def build_samples(close: pd.DataFrame, step: int = STEP) -> pd.DataFrame:
    """Long table: one row per sample day and stock with a year of history. Features use closes up to that day;
    the fwd_* columns are the raw forward returns (NaN where the window runs past the data)."""
    x = signals.panel_inputs(close)
    cols = {"momentum": signals.momentum_score(x), "reversion": signals.reversal_score(x),
            **signals.momentum_parts(x), **signals.reversal_parts(x),
            **{f"fwd_{h}": _forward(close, d) for h, d in FORWARD.items()}}
    keep = x["ret_12_1"].notna()
    rows = np.arange(0, len(close), step)
    out = []
    for name, frame in cols.items():
        f = frame.where(keep).iloc[rows]
        out.append(f.stack(future_stack=True).rename(name))
    df = pd.concat(out, axis=1).dropna(subset=["momentum"])
    df.index.names = ["date", "ticker"]
    df = df.reset_index()
    df["pos"] = close.index.get_indexer(df["date"])
    return df.sort_values(["pos", "ticker"]).reset_index(drop=True)


def excess(df: pd.DataFrame, horizon: str) -> pd.Series:
    """Forward return minus the same-day mean over the stocks in `df`."""
    col = f"fwd_{horizon}"
    return df[col] - df.groupby("pos")[col].transform("mean")


def fit(df: pd.DataFrame, y: pd.Series) -> np.ndarray:
    """OLS [intercept, b_mom, b_rev]."""
    X = np.column_stack([np.ones(len(df)), df[FEATURES].to_numpy()])
    return np.linalg.lstsq(X, y.to_numpy(), rcond=None)[0]


def daily_rank_corr(pos: pd.Series, pred: pd.Series, y: pd.Series, min_names: int = 3) -> pd.Series:
    """One cross-sectional rank correlation per date."""
    d = pd.DataFrame({"pos": pos.to_numpy(), "p": pred.to_numpy(), "y": y.to_numpy()})
    out = {}
    for p, g in d.groupby("pos"):
        if len(g) >= min_names and g.p.nunique() > 1 and g.y.nunique() > 1:
            out[p] = g.p.rank().corr(g.y.rank())
    return pd.Series(out, dtype=float)


def walk_forward(df: pd.DataFrame, horizon: str, step: int = STEP, train_min: int = TRAIN_MIN,
                 test_len: int = TEST_LEN, seed: int = 0) -> dict:
    """Out-of-sample evidence for one horizon on one set of stocks (the rows of `df`)."""
    from evaluation.ml_baselines import walk_forward_splits
    days = FORWARD[horizon]
    data = df.assign(y=excess(df, horizon)).dropna(subset=["y"])
    dates = np.sort(data.pos.unique())
    buffer = math.ceil(embargo(days) / step)
    splits = list(walk_forward_splits(len(dates), train_min // step, test_len // step, buffer))
    preds, coefs, gaps = [], [], []
    for tr, te in splits:
        train, test = data[data.pos.isin(dates[tr])], data[data.pos.isin(dates[te])]
        gaps.append(int(dates[te].min() - dates[tr].max()))
        assert gaps[-1] >= embargo(days) and dates[tr].max() + days < dates[te].min(), "embargo broken"
        b = fit(train, train.y)
        coefs.append(b)
        preds.append(test.assign(pred=b[0] + test[FEATURES].to_numpy() @ b[1:]))
    out = {"forward_days": days, "embargo_days": embargo(days), "windows": len(splits),
           "shortest_gap_days": min(gaps) if gaps else None}
    if not preds:
        return {**out, "test_dates": 0}
    test = pd.concat(preds)
    block = max(1, math.ceil(days / step))
    for name, score in {"fitted": test.pred, "momentum_only": test.momentum, "reversal_only": test.reversion}.items():
        ic = daily_rank_corr(test.pos, score, test.y)
        lo, hi = stats.mean_ci(ic.to_numpy(), block, seed=seed) if len(ic) > 1 else (math.nan, math.nan)
        out[name] = {"rank_corr": float(ic.mean()), "ci": [lo, hi]}
    c = np.array(coefs)
    out.update(test_dates=int(test.pos.nunique()), test_start=str(test.date.min().date()),
               test_end=str(test.date.max().date()),
               share_windows_momentum_positive=float((c[:, 1] > 0).mean()),
               share_windows_reversion_positive=float((c[:, 2] > 0).mean()))
    return out


def full_fit(df: pd.DataFrame, horizon: str, step: int = STEP) -> dict:
    """All labelled rows at once, with Driscoll-Kraay standard errors: Newey-West applied to the per-date sums, which
    allows for the overlap of forward windows (lags = window / step) and for stocks moving together on a date."""
    import statsmodels.api as sm
    days = FORWARD[horizon]
    data = df.assign(y=excess(df, horizon)).dropna(subset=["y"]).sort_values(["pos", "ticker"])
    X = sm.add_constant(data[FEATURES])
    lags = max(1, math.ceil(days / step))
    res = sm.OLS(data.y, X).fit(cov_type="hac-groupsum", cov_kwds={"time": data.pos.to_numpy(), "maxlags": lags})
    naive = sm.OLS(data.y, X).fit()
    b_mom, b_rev = float(res.params["momentum"]), float(res.params["reversion"])
    scale = abs(b_mom) + abs(b_rev)
    return {"rows": int(len(data)), "dates": int(data.pos.nunique()), "hac_lags": lags,
            "coef": {k: float(res.params[c]) for k, c in [("intercept", "const"), ("momentum", "momentum"),
                                                           ("reversion", "reversion")]},
            "hac_t": {k: float(res.tvalues[k]) for k in FEATURES},
            "naive_t": {k: float(naive.tvalues[k]) for k in FEATURES},
            "weights": {"momentum": b_mom / scale, "reversion": b_rev / scale} if scale else
            {"momentum": 0.0, "reversion": 0.0},
            "ols_checks": ols_checks(data, res.resid)}


def ols_checks(data: pd.DataFrame, resid: pd.Series) -> dict:
    """The OLS assumptions that matter here: serially correlated errors (overlapping windows), unequal error variance,
    and fat tails."""
    from scipy.stats import kurtosis
    from statsmodels.stats.diagnostic import het_breuschpagan
    from statsmodels.stats.stattools import durbin_watson
    import statsmodels.api as sm
    r = pd.Series(resid.to_numpy(), index=data.index)
    dw = [durbin_watson(g.to_numpy()) for _, g in r.groupby(data.ticker) if len(g) > 10]
    bp = het_breuschpagan(resid.to_numpy(), sm.add_constant(data[FEATURES]).to_numpy())[1]
    return {"durbin_watson_mean": float(np.mean(dw)), "breusch_pagan_p": float(bp),
            "excess_kurtosis": float(kurtosis(resid.to_numpy()))}


def adf_share(df: pd.DataFrame, cols=FEATURES, alpha: float = 0.05) -> dict:
    """Per stock, the augmented Dickey-Fuller test on each feature's sampled series: share of stocks where a unit
    root is rejected (the series looks stationary), and the median p-value."""
    import warnings
    from statsmodels.tsa.stattools import adfuller
    out = {}
    for c in cols:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)    # newer statsmodels announce a change of return type
            ps = [adfuller(g[c].to_numpy(), autolag="AIC")[1] for _, g in df.groupby("ticker") if len(g) > 50]
        out[c] = {"share_stationary": float(np.mean([p < alpha for p in ps])), "median_p": float(np.median(ps)),
                  "stocks": len(ps)}
    return out


def vifs(df: pd.DataFrame, cols) -> dict:
    """Variance inflation factor of each column against the others (with an intercept)."""
    import statsmodels.api as sm
    from statsmodels.stats.outliers_influence import variance_inflation_factor
    X = sm.add_constant(df[list(cols)].dropna()).to_numpy()
    return {c: float(variance_inflation_factor(X, i + 1)) for i, c in enumerate(cols)}


def adopt(pooled: dict, weights: dict) -> tuple[bool, str]:
    """The adoption rule, ADOPTION_RULE in words."""
    fitted = pooled.get("fitted")
    if not fitted or math.isnan(fitted["ci"][0]):
        return False, "no out-of-sample test windows"
    if fitted["ci"][0] <= 0:
        return False, (f"out-of-sample rank correlation {fitted['rank_corr']:+.3f}, 95% interval "
                       f"{fitted['ci'][0]:+.3f} to {fitted['ci'][1]:+.3f}, does not exclude zero"
                       if fitted["ci"][1] > 0 else
                       f"out-of-sample rank correlation {fitted['rank_corr']:+.3f} is negative "
                       f"(95% interval {fitted['ci'][0]:+.3f} to {fitted['ci'][1]:+.3f})")
    if weights["momentum"] < 0:
        return False, "the interval excludes zero but the fitted momentum weight is negative (rule 2)"
    return True, "the out-of-sample interval is above zero and the momentum weight is not negative"
