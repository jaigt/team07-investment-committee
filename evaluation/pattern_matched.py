"""Do patterns beat days that look the same going in? The target-vs-stop test with a better comparison.

The target-vs-stop test (pattern_targets.py) compares each pattern trade with the same trade on random other days of
the same stock. But a pattern forms after a particular kind of run-up or sell-off, and that prior trend can by itself
change what happens next (Savin, Weller and Zvingelis 2007 found part of a head-and-shoulders' excess return was just
prior negative momentum). So each pattern trade is also compared with the same trade opened on days of the same stock
whose prior three-month return was close to the pattern day's. If the pattern still beats those, it adds something
beyond the trend that preceded it.

    python -m evaluation.pattern_matched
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

from evaluation import pattern_hit_rate as hr  # noqa: E402
from evaluation import pattern_targets as tg  # noqa: E402

LOOKBACK = 63          # the prior trend: the return over the three months before the entry day
TOLERANCE = 0.05       # a comparison day matches if its prior return is within 5 percentage points
MIN_MATCHES = 10       # an event with fewer matching days is left out rather than compared with too few


def prior_return(close: np.ndarray, i: int) -> float:
    return float(close[i] / close[i - LOOKBACK] - 1)


def matched_days(close: np.ndarray, i: int, lo: int, hi: int) -> list[int]:
    """Days in [lo, hi) whose prior three-month return is within TOLERANCE of day i's, excluding day i itself."""
    target = prior_return(close, i)
    return [j for j in range(max(lo, LOOKBACK), hi) if j != i and abs(prior_return(close, j) - target) <= TOLERANCE]


def evaluate(prices: pd.DataFrame, ticker: str, seed: int = 7, step: int = 1) -> tuple[list[dict], int]:
    """(rows, events left out). Each row has the pattern trade's result, the random-days result and the matched-days one."""
    prices = prices.dropna(subset=["Close"])
    close = prices["Close"].to_numpy(dtype=float)
    events, _ = hr.scan(prices, ticker, horizon=tg.HORIZON, step=step)
    pos = {d: k for k, d in enumerate(prices.index.strftime("%Y-%m-%d"))}
    rng = random.Random(f"{seed}-{ticker}")
    lo, hi = hr.WARMUP, len(close) - tg.HORIZON - 1
    rows, skipped = [], 0
    for e in events:
        plan = tg.plan(e)
        i = pos.get(e["seen_date"])
        if plan is None or i is None:
            continue
        bullish = e["direction"] == "bullish"
        got = tg.trade(close, i, bullish, *plan)
        if got is None:
            continue
        pool = matched_days(close, i, lo, hi)
        if len(pool) < MIN_MATCHES:
            skipped += 1
            continue
        matched = [t for t in (tg.trade(close, j, bullish, *plan) for j in rng.sample(pool, min(len(pool), tg.BASELINE_DRAWS))) if t]
        random_days = [t for t in (tg.trade(close, j, bullish, *plan)
                                   for j in (rng.randrange(lo, hi) for _ in range(tg.BASELINE_DRAWS))) if t]
        if not matched or not random_days:
            continue
        rows.append({"ticker": ticker, "pattern": e["pattern"], "direction": e["direction"], "seen_date": e["seen_date"],
                     "prior_return": round(prior_return(close, i), 4), "outcome": got[0], "r": got[1],
                     "random_r": float(np.mean([b[1] for b in random_days])),
                     "matched_r": float(np.mean([b[1] for b in matched])), "matches": len(pool)})
    return rows, skipped


def summarize(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    out = []
    for (pattern, direction), g in df.groupby(["pattern", "direction"]):
        n = len(g)
        rec = {"pattern": pattern, "direction": direction, "trades": n, "mean_r": g.r.mean(),
               "avg_prior_return": g.prior_return.mean()}
        for name, col in (("random", "random_r"), ("matched", "matched_r")):
            diff = g.r - g[col]
            se = diff.std(ddof=1) / np.sqrt(n) if n > 1 else np.nan
            rec[f"{name}_edge"] = diff.mean()
            rec[f"{name}_low"] = diff.mean() - 1.96 * se
            rec[f"{name}_high"] = diff.mean() + 1.96 * se
            rec[f"{name}_beats"] = bool(diff.mean() - 1.96 * se > 0)
        out.append(rec)
    return pd.DataFrame(out)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    lines = ["# Do patterns beat days that looked the same going in?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. Same trades as the target-vs-stop test (entered at the close of the day the "
             f"pattern was first seen, 2:1 reward to risk, closed at target, stop, or after {tg.HORIZON} days; result in R). "
             "Each is compared with the same trade on random days of the same stock, and on days of the same stock "
             f"whose prior {LOOKBACK}-day return was within {TOLERANCE:.0%} of the pattern day's. "
             f"{meta['skipped']} events with fewer than {MIN_MATCHES} matching days were left out.", "",
             "| Pattern | Direction | Trades | Prior 3-month return | Average R | Edge vs random days | 95% interval | Beats? "
             "| Edge vs matched days | 95% interval | Beats? |",
             "|---|---|---:|---:|---:|---:|---|---|---:|---|---|"]
    for r in table.itertuples():
        lines.append(f"| {r.pattern} | {r.direction} | {r.trades} | {r.avg_prior_return:+.1%} | {r.mean_r:+.2f} | "
                     f"{r.random_edge:+.2f} | {r.random_low:+.2f} to {r.random_high:+.2f} | {'yes' if r.random_beats else 'no'} | "
                     f"{r.matched_edge:+.2f} | {r.matched_low:+.2f} to {r.matched_high:+.2f} | {'yes' if r.matched_beats else 'no'} |")
    lines += ["", "\"Beats\" means the whole 95% interval of the edge is above zero. Trades overlap in time and the stocks "
              "are today's large caps, so the intervals are optimistic; no trading costs are included."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=hr.UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved closes, one file per ticker, named TICKER.csv")
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    data = hr.load(args.tickers, args.period, args.csv)
    rows, skipped = [], 0
    for t, df in data.items():
        got, sk = evaluate(df, t, step=args.step)
        rows += got
        skipped += sk
        print(f"{t}: {len(got)} trades", file=sys.stderr)
    table = summarize(rows)
    meta = {"tickers": list(data), "skipped": skipped, "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pattern_matched.md").write_text(to_markdown(table, meta))
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
