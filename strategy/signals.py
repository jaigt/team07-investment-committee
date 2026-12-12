"""Momentum and reversal sub-signals from daily closes, point-in-time.

The live technical analyst and the horizon-weight fit both use these definitions. Each raw input has a scalar form
(the last day of one close series, for the live snapshot) and a panel form (every day of a dates x tickers frame of
closes, for the fit). Both see only closes up to the day they score, and they agree on the last row.

    momentum analyst : trend (50 vs 200-day average), 6-month return, 12-1 month return, nearness to the
                       52-week high, MACD sign
    reversion analyst: 3-day, 5-day and 1-month reversal (a recent fall scores as bullish)

Every sub-signal is in [-1, 1], positive = bullish. An input with too little history drops out and the remaining
weights are rescaled, so a young stock still gets a score from what it has.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

MOMENTUM_WEIGHTS = {"trend": 0.30, "ret_6m": 0.20, "ret_12_1": 0.20, "near_high": 0.15, "macd": 0.15}
REVERSAL_WEIGHTS = {"rev_3d": 1 / 3, "rev_5d": 1 / 3, "rev_1m": 1 / 3}
# (raw input, scale): a move of one scale is about tanh(1) = 0.76 of a full reversal read
REVERSAL_INPUTS = {"rev_3d": ("ret_3d", 0.04), "rev_5d": ("ret_5d", 0.05), "rev_1m": ("ret_21d", 0.10)}
INPUTS = ("close", "sma_50", "sma_200", "ret_3d", "ret_5d", "ret_21d", "ret_126d", "ret_12_1", "from_52w_high",
          "macd_hist")


# --- scalar inputs: the last day of one close series -----------------------------------------------------------

def sma(close: pd.Series, n: int) -> float | None:
    return float(close.iloc[-n:].mean()) if len(close) >= n else None


def period_return(close: pd.Series, n: int) -> float | None:
    """Return over the last n trading days, as a fraction."""
    return float(close.iloc[-1] / close.iloc[-1 - n] - 1) if len(close) > n else None


def momentum_12_1(close: pd.Series) -> float | None:
    """Return from 12 months ago to 1 month ago. The latest month is skipped on purpose: it tends to reverse."""
    return float(close.iloc[-22] / close.iloc[-253] - 1) if len(close) > 253 else None


def macd_hist(close: pd.Series) -> float | None:
    if len(close) < 35:
        return None
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    return float((macd - macd.ewm(span=9, adjust=False).mean()).iloc[-1])


def from_52w_high(close: pd.Series) -> float | None:
    """Distance below the highest close of the past year, as a negative fraction (0 = at the high)."""
    return float(close.iloc[-1] / close.iloc[-252:].max() - 1) if len(close) >= 100 else None


def inputs(close: pd.Series) -> dict:
    """Every raw input for the last day of `close` (NaN-free, oldest first). Missing windows are None."""
    return {"close": float(close.iloc[-1]), "sma_50": sma(close, 50), "sma_200": sma(close, 200),
            "ret_3d": period_return(close, 3), "ret_5d": period_return(close, 5), "ret_21d": period_return(close, 21),
            "ret_126d": period_return(close, 126), "ret_12_1": momentum_12_1(close),
            "from_52w_high": from_52w_high(close), "macd_hist": macd_hist(close)}


# --- panel inputs: every day of a dates x tickers frame --------------------------------------------------------

def _series_inputs(close: pd.Series) -> pd.DataFrame:
    n = np.arange(1, len(close) + 1)
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    return pd.DataFrame({
        "close": close,
        "sma_50": close.rolling(50).mean(),
        "sma_200": close.rolling(200).mean(),
        "ret_3d": close / close.shift(3) - 1,
        "ret_5d": close / close.shift(5) - 1,
        "ret_21d": close / close.shift(21) - 1,
        "ret_126d": close / close.shift(126) - 1,
        # the scalar form asks for one close more than the window needs; match it
        "ret_12_1": (close.shift(21) / close.shift(252) - 1).where(n > 253),
        "from_52w_high": close / close.rolling(252, min_periods=100).max() - 1,
        "macd_hist": (macd - macd.ewm(span=9, adjust=False).mean()).where(n >= 35),
    }, index=close.index)


def panel_inputs(close: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """{input name: dates x tickers frame}. Each ticker is computed on its own trading days, so a gap in one
    stock's history does not shift its windows; the result is put back on the shared date index."""
    per = {t: _series_inputs(close[t].dropna()) for t in close.columns}
    return {k: pd.DataFrame({t: per[t][k] for t in close.columns}).reindex(close.index) for k in INPUTS}


# --- sub-signals and scores: the same code for scalars and frames ---------------------------------------------

def _v(x):
    return math.nan if x is None else x


def _pick(cond_from, a, b):
    """a where `cond_from` is present, else b (element-wise for frames)."""
    if isinstance(cond_from, (pd.Series, pd.DataFrame)):
        return a.where(cond_from.notna(), b)
    return b if math.isnan(cond_from) else a


def momentum_parts(x: dict) -> dict:
    """Momentum sub-signals. With under 200 days the trend compares the price with its 50-day average, and with
    under 126 days the 6-month read uses the 1-month return."""
    close, s50, s200 = _v(x.get("close")), _v(x.get("sma_50")), _v(x.get("sma_200"))
    slow, fast = _pick(s200, s200, s50), _pick(s200, s50, close)
    r126 = _pick(_v(x.get("ret_126d")), _v(x.get("ret_126d")), _v(x.get("ret_21d")))
    return {"trend": np.sign(fast - slow), "ret_6m": np.tanh(r126 / 0.2),
            "ret_12_1": np.tanh(_v(x.get("ret_12_1")) / 0.3),
            "near_high": np.clip(1 + _v(x.get("from_52w_high")) / 0.1, -1, 1), "macd": np.sign(_v(x.get("macd_hist")))}


def reversal_parts(x: dict) -> dict:
    """Reversal sub-signals: a fall over the last 3 days, 5 days or month reads as bullish, a rise as bearish."""
    return {name: -np.tanh(_v(x.get(raw)) / scale) for name, (raw, scale) in REVERSAL_INPUTS.items()}


def combine(parts: dict, weights: dict):
    """Weighted average of the sub-signals that are present; 0 when none is."""
    first = next(iter(parts.values()))
    if isinstance(first, (pd.Series, pd.DataFrame)):
        num = sum(weights[k] * v.fillna(0.0) for k, v in parts.items())
        den = sum(weights[k] * v.notna() for k, v in parts.items())
        return (num / den.where(den > 0)).fillna(0.0).clip(-1, 1)
    have = [(weights[k], float(v)) for k, v in parts.items() if not math.isnan(float(v))]
    return max(-1.0, min(1.0, sum(w * v for w, v in have) / sum(w for w, _ in have))) if have else 0.0


def momentum_score(x: dict):
    return combine(momentum_parts(x), MOMENTUM_WEIGHTS)


def reversal_score(x: dict):
    return combine(reversal_parts(x), REVERSAL_WEIGHTS)
