"""Liquidity: a stock's average daily dollar volume, as a percentile within the universe.

    dollar_volume(prices) -> Series                    # price as traded x shares traded, per day
    percentile_of(value, others) -> float               # 0 = least traded in the universe, 1 = most

The average is over the last WINDOW trading days. The percentile is the share of the other stocks in the universe
that traded less, which is what `common.costs.liquidity_tier` expects.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW = 63   # about three months of trading days


def dollar_volume(prices: pd.DataFrame) -> pd.Series:
    """Price as traded x Volume per day. An adjusted "Close" would understate older dollar volume, so a "Price"
    column (as traded) is used when the frame has one, and Yahoo's close is un-adjusted for dividends when the
    frame carries its dividend column."""
    if "Price" in prices.columns:
        return (prices["Price"].abs() * prices["Volume"]).astype(float)
    close = prices["Close"]
    if "Dividends" in prices.columns:
        from datalayer.prices import unadjusted_closes
        raw = unadjusted_closes(prices)
        if raw is not None:
            close = raw.reindex(prices.index)
    return (close * prices["Volume"]).astype(float)


def percentile_of(value: float, others) -> float | None:
    """Share of `others` (dollar volumes of the rest of the universe) below `value`."""
    vals = np.asarray([v for v in others if v is not None and np.isfinite(v)], dtype=float)
    if not np.isfinite(value) or len(vals) == 0:
        return None
    return float((vals < value).mean())
