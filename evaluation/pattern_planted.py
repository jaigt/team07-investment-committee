"""Can the detector find a known pattern hidden in real market texture?

There is no public, expert-labelled set of real charts, so this builds one. Each test chart is a pattern we drew
(double top or bottom, head and shoulders, or inverse) so the right answer is known. It is then given the texture of
a real stock: the noise is a real stock's actual daily return shocks, and every bar's high and low sit above and
below the close by that stock's actual wick sizes. The detector has to name the pattern.

It is run twice on the same charts, once reading closes only and once reading highs and lows, to show whether
the candlestick-style pivots help. Control charts (a flat shape under the same real noise) measure false alarms.

What this does and does not show: it tests recognition when a clean pattern sits in real-looking noise. It does
not show that real stocks form such patterns, or that they pay. The shapes are ours.

    python -m evaluation.pattern_planted
    python -m evaluation.pattern_planted --per-class 300 --noise 1 2
"""
from __future__ import annotations

import argparse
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

CLASSES = ["double_top", "double_bottom", "head_and_shoulders", "inverse_head_and_shoulders", "none"]
SCORED = set(CLASSES) - {"none"}
FIRST_END, END_STEP = 60, 10
AFTER_BREAK = 4          # the chart ends this many bars after the neckline breaks


def _path(points: list[float], days: list[int]) -> np.ndarray:
    """Straight lines between the waypoints, `days[i]` bars for leg i."""
    out = [points[0]]
    for a, b, d in zip(points[:-1], points[1:], days):
        out += list(np.linspace(a, b, d + 1)[1:])
    return np.array(out)


def _cut_after_break(path: np.ndarray, level: float, start: int, down: bool) -> np.ndarray:
    for i in range(start, len(path)):
        if (path[i] < level * (1 - pt.BREAK_BUFFER)) if down else (path[i] > level * (1 + pt.BREAK_BUFFER)):
            return path[: i + 1 + AFTER_BREAK]
    return path


def template(kind: str, rng: random.Random) -> np.ndarray:
    """A clean price path for one class, with its shape varied a little each time. Starts at 100."""
    if kind == "none":
        return np.full(rng.randint(110, 170), 100.0)
    bottom = kind in ("double_bottom", "inverse_head_and_shoulders")
    base = {"double_bottom": "double_top", "inverse_head_and_shoulders": "head_and_shoulders"}.get(kind, kind)
    up = rng.uniform(0.25, 0.5)
    top = 100 * (1 + up)
    if base == "double_top":
        neck = top * (1 - rng.uniform(0.12, 0.22))
        second = top * (1 + rng.uniform(-0.04, 0.04))
        pts = [100, top, neck, second, neck * 0.9]
        days = [rng.randint(30, 50), rng.randint(15, 30), rng.randint(15, 30), rng.randint(25, 40)]
        path = _path(pts, days)
        path = _cut_after_break(path, neck, sum(days[:3]), down=True)
    else:
        n1 = top * (1 - rng.uniform(0.10, 0.16))
        head = top * (1 + rng.uniform(0.08, 0.2))
        n2 = n1 * (1 + rng.uniform(-0.03, 0.03))
        s2 = top * (1 + rng.uniform(-0.06, 0.06))
        neck = min(n1, n2)
        pts = [100, top, n1, head, n2, s2, neck * 0.9]
        days = [rng.randint(25, 40), rng.randint(12, 22), rng.randint(15, 25), rng.randint(15, 25), rng.randint(12, 22),
                rng.randint(25, 40)]
        path = _path(pts, days)
        path = _cut_after_break(path, neck, sum(days[:5]), down=True)
    if bottom:
        path = 100 * 100 / path          # mirror in log space: tops become bottoms
    return path


def texture(prices: pd.DataFrame, n: int, rng: random.Random, noise: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """n bars of a real stock's noise: (return shocks, high/close ratios, low/close ratios)."""
    start = rng.randrange(0, len(prices) - n - 1)
    w = prices.iloc[start: start + n + 1]
    shock = w["Close"].pct_change().iloc[1:].to_numpy()
    shock = noise * (shock - shock.mean())
    hi = (w["High"] / w["Close"]).iloc[1:].to_numpy().clip(min=1.0)
    lo = (w["Low"] / w["Close"]).iloc[1:].to_numpy().clip(max=1.0)
    return shock, hi, lo


def make_chart(kind: str, universe: dict[str, pd.DataFrame], rng: random.Random, noise: float = 1.0) -> pd.DataFrame:
    path = template(kind, rng)
    ticker = rng.choice(list(universe))
    shock, hi, lo = texture(universe[ticker], len(path), rng, noise)
    close = path * (1 + shock)
    idx = pd.bdate_range(end="2026-11-27", periods=len(path))
    return pd.DataFrame({"Close": close, "High": np.maximum(close * hi, close), "Low": np.minimum(close * lo, close),
                         "Volume": 1_000_000.0}, index=idx)


def detect(prices: pd.DataFrame, use_hl: bool) -> list[dict]:
    """Every pattern of the four the detector knows, reported at any point as the chart grows."""
    found = {}
    for end in range(min(FIRST_END, len(prices)), len(prices) + 1, END_STEP):
        sub = prices.iloc[:end]
        for p in pt.detect_patterns(sub, use_hl=use_hl)["patterns"]:
            if p["pattern"] not in SCORED:
                continue
            span = sub.index.get_loc(pd.Timestamp(p["end"])) - sub.index.get_loc(pd.Timestamp(p["start"]))
            found[(p["pattern"], p["start"], p["end"])] = {"pattern": p["pattern"], "span": span}
    return list(found.values())


def single_call(found: list[dict]) -> str:
    return max(found, key=lambda f: f["span"])["pattern"] if found else "none"


def evaluate(universe: dict[str, pd.DataFrame], per_class: int = 200, seed: int = 11,
             noises: tuple[float, ...] = (1.0,)) -> pd.DataFrame:
    """One row per chart and reading mode: the true class and what the detector called it."""
    rows = []
    for noise in noises:
        rng = random.Random(f"{seed}-{noise}")
        for kind in CLASSES:
            for _ in range(per_class):
                chart = make_chart(kind, universe, rng, noise)
                for mode, use_hl in (("closes only", False), ("highs and lows", True)):
                    found = detect(chart, use_hl)
                    rows.append({"noise": noise, "true": kind, "mode": mode, "called": single_call(found),
                                 "any": bool(found), "bars": len(chart)})
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (noise, kind, mode), g in df.groupby(["noise", "true", "mode"], sort=False):
        out.append({"noise": noise, "class": kind, "mode": mode, "charts": len(g), "single_call_correct": (g.called == kind).mean(),
                    "anything_found": g["any"].mean(),
                    "called_none": (g.called == "none").mean()})
    return pd.DataFrame(out)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    lines = ["# Can the detector find a known pattern hidden in real market texture?", "",
             f"{meta['per_class']} charts per class per noise level, drawn by us and given the noise and the high/low "
             f"wick sizes of real stocks ({len(meta['tickers'])} tickers, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}). Noise x1 is a real stock's own daily return shocks; x0.5 is half as jumpy. "
             f"Each chart ends {AFTER_BREAK} bars after the neckline breaks. "
             "**The pattern shapes are ours: this tests recognition in real-looking noise, not whether real stocks form "
             "these patterns or whether they pay.** Reading highs and lows is not the default because it did worse here.", ""]
    for noise, t in table.groupby("noise", sort=False):
        lines += [f"## Noise x{noise:g}", "",
                  "| True pattern | Reading | Charts | Named correctly | Called it nothing | Found anything |",
                  "|---|---|---:|---:|---:|---:|"]
        for r in t[t["class"] != "none"].itertuples():
            lines.append(f"| {r._2} | {r.mode} | {r.charts} | {r.single_call_correct:.1%} | {r.called_none:.1%} | "
                         f"{r.anything_found:.1%} |")
        lines += ["", f"False alarms on a flat chart with the same noise (x{noise:g}):", "",
                  "| Reading | Charts | Reported a pattern |", "|---|---:|---:|"]
        for r in t[t["class"] == "none"].itertuples():
            lines.append(f"| {r.mode} | {r.charts} | {r.anything_found:.1%} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=hr.UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved OHLCV, one file per ticker, named TICKER.csv")
    ap.add_argument("--per-class", type=int, default=200)
    ap.add_argument("--noise", type=float, nargs="+", default=[1.0, 0.5], help="multiply the real noise (2 = twice as jumpy)")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    data = {t: d.dropna(subset=["Close", "High", "Low"]) for t, d in hr.load(args.tickers, args.period, args.csv).items()}
    table = summarize(evaluate(data, args.per_class, args.seed, tuple(args.noise)))
    meta = {"tickers": list(data), "per_class": args.per_class, 
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pattern_planted.md").write_text(to_markdown(table, meta))
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
