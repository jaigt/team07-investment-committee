"""Non-LLM baselines for the evaluation, scored next to the chatbot and the fixed pipeline.

Each model sees only price features and predicts whether a stock closes higher `horizon`
trading days from now. Scoring is walk-forward: train on the past, leave a buffer, test
forward, repeat. A model that cannot beat these on the same walk-forward split gives the
committee's bullish and bearish stances nothing to claim.

    python -m evaluation.ml_baselines AAPL MSFT --period 10y
    python -m evaluation.ml_baselines --csv closes.csv --models linear ridge lasso xgboost

To make a run reproducible, freeze the exact closes it used, then rerun from the saved files:

    python -m evaluation.ml_baselines AAPL MSFT --period 10y --save-prices frozen_prices
    python -m evaluation.ml_baselines --csv frozen_prices/AAPL.csv frozen_prices/MSFT.csv
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

FEATURES = ["ret_1", "ret_5", "ret_20", "ret_60", "vol_20", "dist_high_60"]


class ModelUnavailable(Exception):
    """The model needs a package that is not installed."""


# --- data ----------------------------------------------------------------------------------

def build_table(close: pd.Series, horizon: int = 5) -> pd.DataFrame:
    """One row per trading day: features known at the close, the forward return, and its sign."""
    daily = close.pct_change()
    table = pd.DataFrame({
        "ret_1": daily,
        "ret_5": close.pct_change(5),
        "ret_20": close.pct_change(20),
        "ret_60": close.pct_change(60),
        "vol_20": daily.rolling(20).std(),
        "dist_high_60": close / close.rolling(60).max() - 1,
        "fwd_ret": close.shift(-horizon) / close - 1,
    }).dropna()
    table["y"] = (table["fwd_ret"] > 0).astype(int)
    return table


def walk_forward_splits(n: int, train_min: int, test_len: int, buffer: int):
    """Expanding training window, `buffer` rows of gap, then a test window. Windows move forward."""
    test_start = train_min + buffer
    while test_start + test_len <= n:
        yield np.arange(0, test_start - buffer), np.arange(test_start, test_start + test_len)
        test_start += test_len


# --- models --------------------------------------------------------------------------------

class _Sklearn:
    regress = True

    def make(self):
        raise NotImplementedError

    def fit_predict(self, train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        model = make_pipeline(StandardScaler(), self.make())
        target = train["fwd_ret"] if self.regress else train["y"]
        model.fit(train[FEATURES], target)
        out = model.predict(test[FEATURES])
        return (out > 0).astype(int) if self.regress else out.astype(int)


class Linear(_Sklearn):
    def make(self):
        from sklearn.linear_model import LinearRegression
        return LinearRegression()


class Ridge(_Sklearn):
    def make(self):
        from sklearn.linear_model import Ridge as R
        return R(alpha=10.0)


class Lasso(_Sklearn):
    def make(self):
        from sklearn.linear_model import Lasso as L
        return L(alpha=1e-4)


class XGBoost(_Sklearn):
    regress = False

    def make(self):
        try:
            from xgboost import XGBClassifier
        except ImportError as e:
            raise ModelUnavailable("xgboost is not installed (pip install xgboost)") from e
        except Exception as e:      # on a Mac without OpenMP the import itself fails with an XGBoostError, not an ImportError
            raise ModelUnavailable(f"xgboost could not load ({type(e).__name__}); on macOS run: brew install libomp") from e
        return XGBClassifier(n_estimators=100, max_depth=3, learning_rate=0.05, subsample=0.8,
                             random_state=0, n_jobs=1, verbosity=0)


class LSTM:
    """A small LSTM over the last `seq` days of features. Needs torch.

    Windows are cut inside the frame it is given, so the first rows of a test frame reuse their
    own first day as history (edge padding). Inputs are standardized with the training mean and std.
    """

    def __init__(self, epochs: int = 30, seq: int = 20, hidden: int = 16):
        self.epochs, self.seq, self.hidden = epochs, seq, hidden

    def _windows(self, x: np.ndarray) -> np.ndarray:
        padded = np.vstack([np.repeat(x[:1], self.seq - 1, axis=0), x])
        return np.stack([padded[i:i + self.seq] for i in range(len(x))])

    def fit_predict(self, train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
        try:
            import torch
            from torch import nn
        except ImportError as e:
            raise ModelUnavailable("the LSTM needs torch (pip install torch)") from e
        torch.manual_seed(0)
        mean, std = train[FEATURES].mean(), train[FEATURES].std().replace(0, 1)
        xtr = self._windows(((train[FEATURES] - mean) / std).to_numpy(dtype="float32"))
        xte = self._windows(((test[FEATURES] - mean) / std).to_numpy(dtype="float32"))
        ytr = torch.tensor(train["y"].to_numpy(dtype="float32"))

        class Net(nn.Module):
            def __init__(self, hidden):
                super().__init__()
                self.lstm = nn.LSTM(len(FEATURES), hidden, batch_first=True)
                self.head = nn.Linear(hidden, 1)

            def forward(self, x):
                out, _ = self.lstm(x)
                return self.head(out[:, -1]).squeeze(-1)

        net = Net(self.hidden)
        opt = torch.optim.Adam(net.parameters(), lr=1e-2)
        loss_fn = nn.BCEWithLogitsLoss()
        x = torch.tensor(xtr)
        for _ in range(self.epochs):
            opt.zero_grad()
            loss_fn(net(x), ytr).backward()
            opt.step()
        with torch.no_grad():
            return (net(torch.tensor(xte)) > 0).numpy().astype(int)


MODELS = {"linear": Linear, "ridge": Ridge, "lasso": Lasso, "xgboost": XGBoost, "lstm": LSTM}


# --- scoring -------------------------------------------------------------------------------

def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a proportion."""
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _sharpe(x: np.ndarray, horizon: int) -> float:
    sd = x.std(ddof=1) if len(x) > 1 else 0.0
    return 0.0 if sd == 0 else float(x.mean() / sd * math.sqrt(252 / horizon))


def sharpe_ci(x: np.ndarray, horizon: int, seed: int = 0, n_boot: int = 1000) -> tuple[float, float]:
    """Bootstrap 95% interval for an annualized Sharpe ratio of per-trade returns."""
    rng = np.random.default_rng(seed)
    draws = [_sharpe(rng.choice(x, size=len(x), replace=True), horizon) for _ in range(n_boot)]
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return float(lo), float(hi)


def score_predictions(y, pred, fwd, horizon: int, seed: int = 0) -> dict:
    """Accuracy and Sharpe of a long-or-flat strategy that holds when the model says up.

    The benchmark is always holding. Rows must be non-overlapping `horizon`-day samples.
    """
    y, pred, fwd = np.asarray(y), np.asarray(pred), np.asarray(fwd)
    hits = int((pred == y).sum())
    acc_lo, acc_hi = wilson(hits, len(y))
    strategy = pred * fwd
    s_lo, s_hi = sharpe_ci(strategy, horizon, seed)
    return {"n": int(len(y)), "accuracy": hits / len(y) if len(y) else 0.0,
            "acc_lo": acc_lo, "acc_hi": acc_hi,
            "always_up_accuracy": float(y.mean()) if len(y) else 0.0,
            "fraction_long": float((pred == 1).mean()) if len(pred) else 0.0,
            "sharpe": _sharpe(strategy, horizon), "sharpe_lo": s_lo, "sharpe_hi": s_hi,
            "bh_sharpe": _sharpe(fwd, horizon)}


def walk_forward(close: pd.Series, horizon: int = 5, buffer: int = 63, models=None,
                 train_min: int = 504, test_len: int = 63, seed: int = 0) -> list[dict]:
    """Score each model over every walk-forward window and pool the non-overlapping test samples."""
    if buffer < horizon:
        raise ValueError(f"buffer ({buffer}) must be at least the horizon ({horizon}), "
                         "or the last training labels overlap the first test days")
    table = build_table(close, horizon)
    splits = list(walk_forward_splits(len(table), train_min, test_len, buffer))
    if not splits:
        raise ValueError(f"{len(table)} rows is too few for train_min={train_min}, "
                         f"buffer={buffer}, test_len={test_len}")
    rows = []
    for name in models or list(MODELS):
        y, pred, fwd = [], [], []
        try:
            for tr, te in splits:
                train, test = table.iloc[tr], table.iloc[te]
                p = MODELS[name]().fit_predict(train, test)
                keep = te % horizon == 0      # every horizon-th row of the whole table, so samples never overlap, even across windows
                y.append(test["y"].to_numpy()[keep])
                pred.append(p[keep])
                fwd.append(test["fwd_ret"].to_numpy()[keep])
        except ModelUnavailable as e:
            rows.append({"model": name, "skipped": str(e)})
            continue
        rows.append({"model": name, "windows": len(splits),
                     **score_predictions(np.concatenate(y), np.concatenate(pred),
                                         np.concatenate(fwd), horizon, seed)})
    return rows


# --- command line --------------------------------------------------------------------------

def _load_close(ticker: str, period: str) -> pd.Series:
    from datalayer.prices import get_prices
    return get_prices(ticker, period)["Close"].dropna()


def save_prices(series: dict, directory, period: str) -> dict:
    """Write each ticker's closes to <directory>/<ticker>.csv and a manifest.json beside them.

    The directory must not exist yet, and nothing is overwritten. The manifest records when the
    prices were fetched, so a later run can be matched to exactly these inputs.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    files = {}
    for name, close in series.items():
        path = directory / f"{name}.csv"
        with open(path, "x", newline="") as f:
            close.rename("Close").to_frame().rename_axis("Date").to_csv(f)
        files[name] = {"file": path.name, "rows": int(len(close)),
                       "first_date": str(close.index[0].date()), "last_date": str(close.index[-1].date()),
                       "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    manifest = {"fetched_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "period": period, "source": "Yahoo Finance via datalayer.prices.get_prices",
                "files": files}
    with open(directory / "manifest.json", "x") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def load_csv_close(path) -> pd.Series:
    frame = pd.read_csv(path, parse_dates=["Date"], index_col="Date")
    return frame["Close"].dropna()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tickers", nargs="*")
    ap.add_argument("--csv", nargs="+", help="CSV files with a Date column and a Close column, instead of tickers")
    ap.add_argument("--save-prices", metavar="DIR",
                    help="save the closes used (and a manifest with the fetch time) to this new folder")
    ap.add_argument("--period", default="10y")
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--buffer", type=int, default=63, help="trading days between training end and test start")
    ap.add_argument("--train-min", type=int, default=504)
    ap.add_argument("--test-len", type=int, default=63)
    ap.add_argument("--models", nargs="+", default=list(MODELS), choices=list(MODELS))
    ap.add_argument("--out", help="write the results as JSON to this new path")
    args = ap.parse_args(argv)
    if bool(args.csv) == bool(args.tickers):
        ap.error("give tickers or --csv, not both and not neither")
    if args.save_prices and args.csv:
        ap.error("--save-prices freezes freshly fetched prices; it cannot be combined with --csv")

    series = {}
    if args.csv:
        for path in args.csv:
            series[Path(path).stem] = load_csv_close(path)
    else:
        for t in args.tickers:
            series[t] = _load_close(t, args.period)
        if args.save_prices:
            save_prices(series, args.save_prices, args.period)
            print(f"saved {len(series)} price series and manifest.json to {args.save_prices}")

    results = {}
    for name, close in series.items():
        results[name] = walk_forward(close, args.horizon, args.buffer, args.models,
                                     args.train_min, args.test_len)
    print(f"{args.horizon}-day direction, {args.buffer}-day buffer; strategy is long when the model says up")
    print("| Series | Model | n | Accuracy (95% CI) | Always-up | Fraction long | Sharpe (95% CI) | Buy-and-hold Sharpe |")
    print("|---|---|---:|---|---:|---:|---|---:|")
    for name, rows in results.items():
        for r in rows:
            if "skipped" in r:
                print(f"| {name} | {r['model']} | | skipped: {r['skipped']} | | | | |")
                continue
            print(f"| {name} | {r['model']} | {r['n']} | {r['accuracy']:.1%} ({r['acc_lo']:.1%}, {r['acc_hi']:.1%}) "
                  f"| {r['always_up_accuracy']:.1%} | {r['fraction_long']:.0%} | {r['sharpe']:.2f} ({r['sharpe_lo']:.2f}, {r['sharpe_hi']:.2f}) "
                  f"| {r['bh_sharpe']:.2f} |")
    if args.out:
        with open(args.out, "x") as f:
            json.dump(results, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    sys.exit(main())
