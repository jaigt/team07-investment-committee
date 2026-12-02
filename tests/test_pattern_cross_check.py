import numpy as np

from evaluation import pattern_cross_check as cc


def hs_series():
    # shoulders 100, troughs 90, head 115: a clean head and shoulders, 90 bars
    knots_x = [0, 15, 30, 45, 60, 75, 90]
    knots_y = [85, 100, 90, 115, 90, 100, 85]
    return np.interp(np.arange(91), knots_x, knots_y)


def test_smoothing_keeps_a_constant_and_flattens_noise():
    y = np.full(40, 50.0)
    assert np.allclose(cc.smooth(y, 3.0), 50.0)
    rng = np.random.default_rng(0)
    noisy = 50 + rng.normal(0, 1, 200)
    assert cc.smooth(noisy, 4.0).std() < noisy.std()


def test_rules_accept_a_textbook_shape_and_reject_a_higher_shoulder():
    assert cc.is_head_and_shoulders([100, 90, 115, 90, 100], [0, 15, 30, 45, 60])
    assert not cc.is_head_and_shoulders([120, 90, 115, 90, 100], [0, 15, 30, 45, 60])   # shoulder above head
    assert not cc.is_head_and_shoulders([100, 90, 115, 90, 112], [0, 15, 30, 45, 60])   # shoulders differ by more than 4%
    assert not cc.is_head_and_shoulders([100, 90, 103, 90, 100], [0, 15, 30, 45, 60])   # head too short (R6/R8)
    assert not cc.is_head_and_shoulders([100, 90, 115, 90, 100], [0, 5, 30, 55, 60])    # uneven spacing (R9)


def test_kernel_detector_finds_a_planted_pattern_and_its_mirror_only_when_inverted():
    y = hs_series()
    assert any(cc.detect_in_window(y, 1.5, False))
    assert not cc.detect_in_window(np.full(91, 100.0), 1.5, False)
    mirror = 20000.0 / y     # lows become highs: an inverse head and shoulders
    assert any(cc.detect_in_window(mirror, 1.5, True))


def test_overlap_and_matching():
    assert cc.iou((0, 10), (0, 10)) == 1.0
    assert cc.iou((0, 10), (20, 30)) == 0.0
    assert abs(cc.iou((0, 10), (5, 15)) - 1 / 3) < 1e-9
    assert cc.share_matched({(0, 10), (50, 60)}, {(1, 11)}) == (1, 2)
    assert cc.share_matched(set(), {(1, 11)}) == (0, 0)
