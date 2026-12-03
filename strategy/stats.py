"""Return statistics with block-bootstrap intervals.

Daily returns cluster (calm and wild spells) and forward returns overlap, so resampling single days would make the
intervals too narrow. The circular block bootstrap resamples runs of `block` consecutive observations instead.
"""
from __future__ import annotations

import math

import numpy as np

DAYS = 252


def sharpe(x, periods: int = DAYS) -> float:
    """Annualised Sharpe ratio of periodic returns, with no risk-free rate subtracted."""
    x = np.asarray(x, dtype=float)
    sd = x.std(ddof=1) if len(x) > 1 else 0.0
    return 0.0 if sd == 0 else float(x.mean() / sd * math.sqrt(periods))


def block_indices(n: int, block: int, reps: int, seed: int = 0) -> np.ndarray:
    """(reps, n) indices of circular block-bootstrap samples."""
    rng = np.random.default_rng(seed)
    block = max(1, min(block, n))
    k = math.ceil(n / block)
    starts = rng.integers(0, n, size=(reps, k))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    return idx.reshape(reps, -1)[:, :n]


def _sharpes(x: np.ndarray, idx: np.ndarray, periods: int) -> np.ndarray:
    s = x[idx]
    sd = s.std(axis=1, ddof=1)
    return np.where(sd > 0, s.mean(axis=1) / np.where(sd > 0, sd, 1) * math.sqrt(periods), 0.0)


def sharpe_ci(x, block: int = 21, reps: int = 2000, seed: int = 0, periods: int = DAYS) -> tuple[float, float]:
    x = np.asarray(x, dtype=float)
    lo, hi = np.percentile(_sharpes(x, block_indices(len(x), block, reps, seed), periods), [2.5, 97.5])
    return float(lo), float(hi)


def sharpe_diff_ci(x, y, block: int = 21, reps: int = 2000, seed: int = 0,
                   periods: int = DAYS) -> tuple[float, float]:
    """Interval for sharpe(x) - sharpe(y), resampling the same days for both (x and y are aligned)."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    idx = block_indices(len(x), block, reps, seed)
    lo, hi = np.percentile(_sharpes(x, idx, periods) - _sharpes(y, idx, periods), [2.5, 97.5])
    return float(lo), float(hi)


def mean_ci(x, block: int, reps: int = 2000, seed: int = 0) -> tuple[float, float]:
    """Block-bootstrap 95% interval for the mean of a series (e.g. one rank correlation per test date)."""
    x = np.asarray(x, dtype=float)
    lo, hi = np.percentile(x[block_indices(len(x), block, reps, seed)].mean(axis=1), [2.5, 97.5])
    return float(lo), float(hi)


def max_drawdown(returns) -> float:
    """Deepest fall from a running peak of the compounded return path, as a positive fraction (0.25 = a 25% fall)."""
    wealth = np.cumprod(1 + np.asarray(returns, dtype=float))
    peak = np.maximum.accumulate(np.r_[1.0, wealth])[1:]
    return float((1 - wealth / peak).max()) if len(wealth) else 0.0


def annual_return(returns, periods: int = DAYS) -> float:
    """Compound annual growth rate of periodic returns."""
    r = np.asarray(returns, dtype=float)
    return float(np.prod(1 + r) ** (periods / len(r)) - 1) if len(r) else 0.0
