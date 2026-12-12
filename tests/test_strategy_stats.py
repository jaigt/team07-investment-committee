"""The block bootstrap behind the intervals in the horizon fit and the value check."""
import numpy as np

from strategy import stats


def test_block_bootstrap_keeps_runs_of_consecutive_days():
    idx = stats.block_indices(10, 4, 3, seed=0)
    assert idx.shape == (3, 10)
    steps = np.diff(idx[:, :4], axis=1) % 10
    assert (steps == 1).all()
