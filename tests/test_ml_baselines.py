"""Non-LLM baselines: features, walk-forward splits and scoring, on synthetic prices (no network)."""
import numpy as np
import pandas as pd
import pytest
from evaluation import ml_baselines as mb


def prices(n=900, seed=0, drift=0.0004, momentum=0.0):
    """Random-walk closes. momentum > 0 makes today's return depend on yesterday's, so a model can learn it."""
    rng = np.random.default_rng(seed)
    r = np.zeros(n)
    for t in range(1, n):
        r[t] = drift + momentum * r[t - 1] + rng.normal(0, 0.01)
    idx = pd.bdate_range("2021-01-04", periods=n)
    return pd.Series(100 * np.exp(np.cumsum(r)), index=idx, name="Close")


# --- table ---------------------------------------------------------------------------

def test_label_is_the_sign_of_the_forward_return():
    close = prices()
    table = mb.build_table(close, horizon=5)
    t = table.index[10]
    i = close.index.get_loc(t)
    assert table.loc[t, "fwd_ret"] == pytest.approx(close.iloc[i + 5] / close.iloc[i] - 1)
    assert (table["y"] == (table["fwd_ret"] > 0).astype(int)).all()


def test_table_has_no_missing_values_and_drops_the_last_horizon_rows():
    close = prices()
    table = mb.build_table(close, horizon=5)
    assert not table.isna().any().any()
    assert table.index[-1] == close.index[-6]          # the last 5 days have no forward return yet


def test_features_use_only_the_past():
    close = prices()
    base = mb.build_table(close, horizon=5)
    changed = close.copy()
    changed.iloc[-30:] *= 1.5                           # rewrite the future
    after = mb.build_table(changed, horizon=5)
    cutoff = close.index[-60]
    same = base.loc[:cutoff, mb.FEATURES].equals(after.loc[:cutoff, mb.FEATURES])
    assert same


# --- walk-forward splits ----------------------------------------------------------------

def test_every_test_window_starts_after_the_buffer():
    splits = list(mb.walk_forward_splits(900, train_min=300, test_len=60, buffer=63))
    assert splits
    for train, test in splits:
        assert train[-1] + 63 < test[0]                 # buffer rows between training end and test start
        assert len(set(train) & set(test)) == 0


def test_windows_do_not_overlap_and_cover_forward_in_time():
    splits = list(mb.walk_forward_splits(900, train_min=300, test_len=60, buffer=63))
    tests = [t for _, t in splits]
    for a, b in zip(tests, tests[1:]):
        assert a[-1] < b[0]
    assert splits[0][0][0] == 0 and len(splits[1][0]) > len(splits[0][0])    # expanding training set


def test_buffer_shorter_than_the_horizon_is_refused():
    with pytest.raises(ValueError):
        mb.walk_forward(prices(), horizon=5, buffer=3, models=["ridge"])


# --- metrics ----------------------------------------------------------------------------

def test_perfect_predictions_score_full_accuracy():
    y = np.array([1, 0, 1, 1, 0, 1] * 20)
    fwd = np.where(y == 1, 0.02, -0.02)
    m = mb.score_predictions(y, y, fwd, horizon=5)
    assert m["accuracy"] == 1.0 and m["sharpe"] > m["bh_sharpe"]


def test_wilson_interval_is_inside_zero_one_and_contains_the_estimate():
    lo, hi = mb.wilson(57, 100)
    assert 0 <= lo < 0.57 < hi <= 1


def test_bootstrap_interval_is_reproducible():
    x = np.random.default_rng(1).normal(0.002, 0.02, 120)
    assert mb.sharpe_ci(x, horizon=5, seed=7) == mb.sharpe_ci(x, horizon=5, seed=7)
    lo, hi = mb.sharpe_ci(x, horizon=5, seed=7)
    assert lo < hi


# --- models -----------------------------------------------------------------------------

def _xgboost_usable() -> bool:
    try:
        mb.XGBoost().make()
        return True
    except mb.ModelUnavailable:
        return False


needs_xgboost = pytest.mark.skipif(not _xgboost_usable(), reason="xgboost cannot load here (macOS: brew install libomp)")


@pytest.mark.parametrize("name", ["linear", "ridge", "lasso",
                                  pytest.param("xgboost", marks=needs_xgboost)])
def test_each_model_runs_and_predicts_zero_or_one(name):
    table = mb.build_table(prices(), horizon=5)
    train, test = table.iloc[:500], table.iloc[560:620]
    pred = mb.MODELS[name]().fit_predict(train, test)
    assert len(pred) == len(test) and set(np.unique(pred)) <= {0, 1}


@needs_xgboost
def test_a_model_beats_chance_when_the_data_has_momentum():
    close = prices(n=1800, seed=3, momentum=0.35, drift=0.0)
    rows = mb.walk_forward(close, horizon=1, buffer=21, models=["ridge", "xgboost"],
                           train_min=500, test_len=120)
    best = max(r["accuracy"] for r in rows)
    assert best > 0.52


def test_walk_forward_returns_one_row_per_model_with_intervals():
    rows = mb.walk_forward(prices(), horizon=5, buffer=63, models=["linear", "ridge"],
                           train_min=300, test_len=60)
    assert [r["model"] for r in rows] == ["linear", "ridge"]
    for r in rows:
        assert r["n"] > 0 and 0 <= r["acc_lo"] <= r["accuracy"] <= r["acc_hi"] <= 1
        assert r["sharpe_lo"] <= r["sharpe_hi"]


def test_lstm_is_skipped_with_a_clear_message_when_torch_is_missing(monkeypatch):
    import builtins
    real = builtins.__import__

    def no_torch(name, *a, **k):
        if name == "torch":
            raise ImportError("no torch")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_torch)
    with pytest.raises(mb.ModelUnavailable, match="torch"):
        mb.MODELS["lstm"]().fit_predict(*(lambda t: (t.iloc[:300], t.iloc[320:350]))(mb.build_table(prices(), 5)))


def test_lstm_runs_when_torch_is_installed():
    pytest.importorskip("torch")
    table = mb.build_table(prices(n=700), horizon=5)
    train, test = table.iloc[:450], table.iloc[500:540]
    pred = mb.MODELS["lstm"](epochs=3).fit_predict(train, test)
    assert len(pred) == len(test) and set(np.unique(pred)) <= {0, 1}


def test_fraction_long_is_the_share_of_up_predictions():
    y = np.array([1, 0, 1, 1]); pred = np.array([1, 1, 0, 0]); fwd = np.array([0.01, -0.01, 0.02, 0.01])
    m = mb.score_predictions(y, pred, fwd, horizon=5)
    assert m["fraction_long"] == 0.5
    assert mb.score_predictions(y, np.ones(4, dtype=int), fwd, horizon=5)["fraction_long"] == 1.0


def test_saved_prices_reload_identically_and_the_manifest_records_them(tmp_path):
    import hashlib, json
    close = prices(n=50)
    manifest = mb.save_prices({"AAA": close}, tmp_path / "frozen", "10y")
    back = mb.load_csv_close(tmp_path / "frozen" / "AAA.csv")
    assert np.allclose(back.to_numpy(), close.to_numpy()) and list(back.index) == list(close.index)
    info = manifest["files"]["AAA"]
    assert info["rows"] == 50 and info["first_date"] == str(close.index[0].date())
    assert info["sha256"] == hashlib.sha256((tmp_path / "frozen" / "AAA.csv").read_bytes()).hexdigest()
    assert json.loads((tmp_path / "frozen" / "manifest.json").read_text())["period"] == "10y"


def test_saving_prices_refuses_to_overwrite_an_existing_folder(tmp_path):
    (tmp_path / "frozen").mkdir()
    with pytest.raises(FileExistsError):
        mb.save_prices({"AAA": prices(n=20)}, tmp_path / "frozen", "10y")


def test_cli_can_rerun_from_frozen_files_with_the_same_result(tmp_path, capsys, monkeypatch):
    close = prices(n=900, seed=3)
    monkeypatch.setattr(mb, "_load_close", lambda t, period: close)
    args = ["AAA", "--models", "linear", "--train-min", "300", "--test-len", "63"]
    mb.main(args + ["--save-prices", str(tmp_path / "f")])
    first = capsys.readouterr().out.splitlines()
    mb.main(["--csv", str(tmp_path / "f" / "AAA.csv"), "--models", "linear", "--train-min", "300", "--test-len", "63"])
    second = capsys.readouterr().out.splitlines()
    assert first[-1] == second[-1]


def test_samples_stay_a_full_horizon_apart_even_across_test_windows():
    # 63-row windows are not a multiple of 5, so sampling inside each window left a 3-row gap at the seam
    horizon = 5
    kept = []
    for _, te in mb.walk_forward_splits(900, train_min=300, test_len=63, buffer=63):
        kept += list(te[te % horizon == 0])
    assert len(kept) > 20 and min(np.diff(kept)) >= horizon


def test_walk_forward_scores_the_same_samples_the_seam_check_keeps(monkeypatch):
    close = prices(n=900, seed=5)
    rows = mb.walk_forward(close, horizon=5, buffer=63, models=["linear"], train_min=300, test_len=63)
    table = mb.build_table(close, 5)
    expected = sum(int((te % 5 == 0).sum()) for _, te in mb.walk_forward_splits(len(table), 300, 63, 63))
    assert rows[0]["n"] == expected


def test_an_xgboost_that_cannot_load_is_reported_as_skipped_not_a_crash(monkeypatch):
    import builtins
    real = builtins.__import__

    def broken(name, *a, **k):
        if name == "xgboost":
            raise OSError("Library not loaded: libomp.dylib")      # what a Mac without OpenMP raises
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", broken)
    rows = mb.walk_forward(prices(), horizon=5, buffer=63, models=["linear", "xgboost"], train_min=300, test_len=60)
    assert rows[0]["model"] == "linear" and "accuracy" in rows[0]
    assert "skipped" in rows[1] and "libomp" in rows[1]["skipped"]
