"""Do two independent head-and-shoulders detectors find the same patterns in real stocks?

There is no public set of real charts with trustworthy pattern labels, so detection on real data cannot be scored
against an answer key. What can be done is to ask a second, independently built detector and see where the two agree.

The second detector follows the published definition (Lo, Mamaysky and Wang 2000, as specified by Savin, Weller and
Zvingelis 2007): smooth the prices in a rolling window with a Gaussian kernel (bandwidth chosen by leave-one-out
cross-validation), take the extremes of the smoothed line, and call five consecutive extremes a head and shoulders if
they meet rules R1 to R9 (head above both shoulders, shoulders and troughs level within 4%, shoulder height 25% to 70%
of the head's, head at least 3% tall, evenly spaced). It shares no code or thresholds with ours.

Agreement is measured as overlap: two detections match if they are the same pattern and the date span from left
shoulder to right shoulder overlaps by at least half (intersection over union). We report how many of the other
detector's patterns ours finds, and the reverse. A shifted-dates comparison shows how much overlap luck alone gives.
Agreement is not accuracy: two detectors can share a blind spot. But a pattern both find independently is much more
likely to be real than one only we find.

    python -m evaluation.pattern_cross_check
"""
from __future__ import annotations

import argparse
import functools
import pathlib
import random
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "technical"))
sys.path.insert(0, str(ROOT))

import patterns as pt  # noqa: E402
from evaluation import pattern_hit_rate as hr  # noqa: E402

TYPES = {"head_and_shoulders": False, "inverse_head_and_shoulders": True}   # name -> inverted (read the 1/price series)
WINDOWS = (63, 126, 252)     # bars: Savin et al.'s three months, six months, and a year
MULTIPLES = (1.0, 2.5)       # multiples of the cross-validated bandwidth, as Savin et al. use
H_GRID = np.geomspace(0.8, 8.0, 24)
MIN_IOU = 0.5
MIN_SPAN = 30                # bars from left to right shoulder; shorter wiggles are not the chart patterns ours looks for
SHIFTS = 20
SHOULDER_TOL, TROUGH_TOL = 0.04, 0.04     # R4a, R5a (Lo et al. used 1.5%; Savin et al. recalibrated to 4%)
SHOULDER_TO_HEAD = (0.25, 0.7)            # R7, R6
MIN_HEAD = 0.03                           # R8
SPACING = 1.2                             # R9


@functools.lru_cache(maxsize=8)
def _sq_dist(n: int) -> np.ndarray:
    x = np.arange(n, dtype=float)
    return (x[:, None] - x[None, :]) ** 2


def smooth(y: np.ndarray, h: float) -> np.ndarray:
    """Nadaraya-Watson estimate with a Gaussian kernel: each point is a weighted average of its neighbours."""
    w = np.exp(-_sq_dist(len(y)) / (2 * h * h))
    return (w @ y) / w.sum(axis=1)


def cv_bandwidth(y: np.ndarray) -> float:
    """The bandwidth with the smallest leave-one-out squared error."""
    d2, best, best_err = _sq_dist(len(y)), H_GRID[0], np.inf
    for h in H_GRID:
        w = np.exp(-d2 / (2 * h * h))
        np.fill_diagonal(w, 0.0)
        err = float(np.mean((y - (w @ y) / w.sum(axis=1)) ** 2))
        if err < best_err:
            best, best_err = h, err
    return float(best)


def relevant_extrema(y: np.ndarray, m: np.ndarray) -> list[tuple[int, float, str]]:
    """Extremes of the smoothed line, each moved to the real price extreme within one bar of it."""
    out = []
    for i in range(1, len(m) - 1):
        lo, hi = max(0, i - 1), min(len(y), i + 2)
        if m[i - 1] < m[i] >= m[i + 1]:
            j = lo + int(np.argmax(y[lo:hi]))
            out.append((j, float(y[j]), "max"))
        elif m[i - 1] > m[i] <= m[i + 1]:
            j = lo + int(np.argmin(y[lo:hi]))
            out.append((j, float(y[j]), "min"))
    return out


def is_head_and_shoulders(e: list[float], x: list[int]) -> bool:
    """Rules R1 to R9 for five consecutive extremes E1..E5 (E1 a maximum) at bar positions x."""
    e1, e2, e3, e4, e5 = e
    if not (e3 > e1 and e3 > e5):                                    # R2, R3
        return False
    s, t = (e1 + e5) / 2, (e2 + e4) / 2
    if max(abs(e1 - s), abs(e5 - s)) > SHOULDER_TOL * s:             # R4a
        return False
    if max(abs(e2 - t), abs(e4 - t)) > TROUGH_TOL * t:               # R5a
        return False
    head = e3 - t
    if head <= 0 or head / e3 < MIN_HEAD:                            # R8
        return False
    ratio = ((e1 - e2) + (e5 - e4)) / 2 / head
    if not (SHOULDER_TO_HEAD[0] <= ratio <= SHOULDER_TO_HEAD[1]):    # R6, R7
        return False
    gaps = np.diff(x)
    return bool(gaps.max() <= SPACING * (x[-1] - x[0]) / 4)          # R9


def detect_in_window(y: np.ndarray, multiple: float, inverted: bool) -> list[tuple[int, int]]:
    """(E1 bar, E5 bar) of every head and shoulders in one window. `inverted` reads 1/price, so lows become highs."""
    z = 1.0 / y if inverted else y
    m = smooth(z, multiple * cv_bandwidth(z))
    ext = relevant_extrema(z, m)
    found = []
    for k in range(len(ext) - 4):
        five = ext[k:k + 5]
        if five[0][2] != "max":
            continue
        if is_head_and_shoulders([p[1] for p in five], [p[0] for p in five]):
            found.append((five[0][0], five[4][0]))
    return found


def lo_detections(close: np.ndarray, n: int, multiple: float, step: int = 2) -> dict[str, set[tuple[int, int]]]:
    """Every pattern the kernel detector finds as the window rolls over the whole history, by type."""
    out = {name: set() for name in TYPES}
    for end in range(n, len(close) + 1, step):
        w = close[end - n: end]
        for name, inverted in TYPES.items():
            for a, b in detect_in_window(w, multiple, inverted):
                if b - a >= MIN_SPAN:
                    out[name].add((end - n + a, end - n + b))
    return out


def our_detections(prices: pd.DataFrame, max_span: int, step: int = 5) -> dict[str, set[tuple[int, int]]]:
    """Every head and shoulders our detector reports, at any status, as it walks forward (spans up to max_span bars)."""
    prices = prices.dropna(subset=["Close"])
    pos = {d: i for i, d in enumerate(prices.index.strftime("%Y-%m-%d"))}
    out = {name: set() for name in TYPES}
    for t in range(hr.WARMUP, len(prices), step):
        for p in pt.detect_patterns(prices.iloc[max(0, t + 1 - hr.WINDOW): t + 1])["patterns"]:
            if p["pattern"] in out:
                a, b = pos[p["start"]], pos[p["end"]]
                if MIN_SPAN <= b - a <= max_span:
                    out[p["pattern"]].add((a, b))
    return out


def iou(a: tuple[int, int], b: tuple[int, int]) -> float:
    inter = max(0, min(a[1], b[1]) - max(a[0], b[0]))
    union = max(a[1], b[1]) - min(a[0], b[0])
    return inter / union if union else 0.0


def share_matched(source: set[tuple[int, int]], other: set[tuple[int, int]]) -> tuple[int, int]:
    """(how many of `source` have a match in `other`, how many in `source`)."""
    return sum(any(iou(s, o) >= MIN_IOU for o in other) for s in source), len(source)


def shifted(spans: set[tuple[int, int]], length: int, rng: random.Random) -> set[tuple[int, int]]:
    """The same spans moved to a random other place in the history (wrapping around): what overlap luck gives."""
    off = rng.randrange(150, max(151, length - 150))
    return {((a + off) % length, (a + off) % length + (b - a)) for a, b in spans}


def compare(prices: pd.DataFrame, ticker: str, n: int, multiple: float, seed: int = 3) -> list[dict]:
    prices = prices.dropna(subset=["Close"])
    close = prices["Close"].to_numpy(dtype=float)
    lo, ours = lo_detections(close, n, multiple), our_detections(prices, n)
    rng = random.Random(f"{seed}-{ticker}-{n}-{multiple}")
    rows = []
    for name in TYPES:
        hit_lo, n_lo = share_matched(lo[name], ours[name])
        hit_us, n_us = share_matched(ours[name], lo[name])
        null_lo = null_us = 0.0
        for _ in range(SHIFTS):
            sh = shifted(ours[name], len(close), rng)
            null_lo += share_matched(lo[name], sh)[0] / SHIFTS
            null_us += share_matched(sh, lo[name])[0] / SHIFTS
        rows.append({"ticker": ticker, "window": n, "multiple": multiple, "pattern": name, "kernel": n_lo, "ours": n_us,
                     "kernel_found_by_ours": hit_lo, "ours_found_by_kernel": hit_us,
                     "kernel_found_by_shifted": null_lo, "ours_found_by_kernel_shifted": null_us})
    return rows


def summarize(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    out = []
    for (n, mult, name), g in df.groupby(["window", "multiple", "pattern"]):
        k, o = g.kernel.sum(), g.ours.sum()
        out.append({"window": n, "multiple": mult, "pattern": name, "kernel": int(k), "ours": int(o),
                    "kernel_found_by_ours": g.kernel_found_by_ours.sum() / k if k else np.nan,
                    "kernel_shifted": g.kernel_found_by_shifted.sum() / k if k else np.nan,
                    "ours_found_by_kernel": g.ours_found_by_kernel.sum() / o if o else np.nan,
                    "ours_shifted": g.ours_found_by_kernel_shifted.sum() / o if o else np.nan})
    return pd.DataFrame(out)


def planted_check(universe: dict[str, pd.DataFrame], per_class: int = 100, seed: int = 11) -> pd.DataFrame:
    """How often does each detector find a head and shoulders we drew, in real-stock noise, and a flat chart's?"""
    from evaluation import pattern_planted as pp
    rows = []
    for noise in (0.5, 1.0):
        rng = random.Random(f"{seed}-{noise}")
        for kind in ("head_and_shoulders", "inverse_head_and_shoulders", "none"):
            hits_kernel = hits_ours = 0
            for _ in range(per_class):
                chart = pp.make_chart(kind, universe, rng, noise)
                close = chart["Close"].to_numpy(dtype=float)
                kernel = any(detect_in_window(close, m, inv) for m in MULTIPLES for inv in TYPES.values())
                ours = any(f["pattern"] in TYPES for f in pp.detect(chart, use_hl=False))
                hits_kernel += kernel
                hits_ours += ours
            rows.append({"noise": noise, "true": kind, "kernel": hits_kernel / per_class, "ours": hits_ours / per_class})
    return pd.DataFrame(rows)


def to_markdown(table: pd.DataFrame, planted: pd.DataFrame, meta: dict) -> str:
    lines = ["# Do two independent head-and-shoulders detectors find the same patterns?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. The kernel detector (Lo, Mamaysky and Wang 2000 with the Savin, Weller and "
             "Zvingelis 2007 rules R1 to R9) rolls over the whole history; ours walks forward with the past two years in "
             f"view. Two detections match if they are the same pattern and the span from left to right shoulder overlaps by "
             f"at least {MIN_IOU:.0%}. Only patterns spanning at least {MIN_SPAN} bars (and ours no longer than the kernel window) are compared, since the kernel detector also finds many short wiggles of about two weeks. "
             "'Shifted' is the same comparison with our patterns moved to a random other place in the history, which is the "
             "overlap luck alone would give. **Agreement is not accuracy:** it shows where two independent definitions "
             "coincide, not that either is right.", "",
             "## Real stocks", "",
             "| Window | Bandwidth | Pattern | Kernel finds | We find | Kernel's found by us | (shifted) | Ours found by kernel | (shifted) |",
             "|---:|---:|---|---:|---:|---:|---:|---:|---:|"]
    f = lambda v: "n/a" if pd.isna(v) else f"{v:.0%}"  # noqa: E731
    for r in table.itertuples():
        lines.append(f"| {r.window} bars | x{r.multiple:g} | {r.pattern} | {r.kernel} | {r.ours} | "
                     f"{f(r.kernel_found_by_ours)} | {f(r.kernel_shifted)} | {f(r.ours_found_by_kernel)} | {f(r.ours_shifted)} |")
    lines += ["", "## Calibration: patterns we drew in real-stock noise", "",
              "How often each detector reports a head and shoulders (either kind) on a chart that has one, and on a flat chart. "
              "The kernel detector looks at the whole chart as one window.", "",
              "| Noise | Chart | Kernel detector | Ours |", "|---:|---|---:|---:|"]
    for r in planted.itertuples():
        lines.append(f"| x{r.noise:g} | {r.true} | {r.kernel:.0%} | {r.ours:.0%} |")
    lines += ["", "The stocks are today's large caps. Both detectors fire on noise, so a match is a coincidence of two "
              "definitions, not a proof."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=hr.UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved closes, one file per ticker, named TICKER.csv")
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    data = {t: d.dropna(subset=["Close", "High", "Low"]) for t, d in hr.load(args.tickers, args.period, args.csv).items()}
    rows = []
    for t, df in data.items():
        for n in WINDOWS:
            for m in MULTIPLES:
                rows += compare(df, t, n, m)
        print(f"{t}: done", file=sys.stderr)
    table = summarize(rows)
    planted = planted_check(data)
    meta = {"tickers": list(data), "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pattern_cross_check.md").write_text(to_markdown(table, planted, meta))
    print(to_markdown(table, planted, meta))
    return table


if __name__ == "__main__":
    main()
