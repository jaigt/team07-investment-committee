"""Block-bootstrap interval for the mean of a series.

Forward returns overlap, so neighbouring observations are not independent and resampling them one at a time would
make the interval too narrow. The circular block bootstrap resamples runs of `block` consecutive observations instead.
"""
from __future__ import annotations

import math

import numpy as np


def block_indices(n: int, block: int, reps: int, seed: int = 0) -> np.ndarray:
    """(reps, n) indices of circular block-bootstrap samples."""
    rng = np.random.default_rng(seed)
    block = max(1, min(block, n))
    k = math.ceil(n / block)
    starts = rng.integers(0, n, size=(reps, k))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    return idx.reshape(reps, -1)[:, :n]


def mean_ci(x, block: int, reps: int = 2000, seed: int = 0) -> tuple[float, float]:
    """Block-bootstrap 95% interval for the mean of a series (e.g. one rank correlation per test date)."""
    x = np.asarray(x, dtype=float)
    lo, hi = np.percentile(x[block_indices(len(x), block, reps, seed)].mean(axis=1), [2.5, 97.5])
    return float(lo), float(hi)
