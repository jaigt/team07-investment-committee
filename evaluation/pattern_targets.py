"""Do chart patterns work the way a trader uses them: reach the target before the stop?

The hit-rate test asks "is the price higher in 20 days". A trader instead enters on the breakout, puts a stop
where the pattern would be proven wrong, and aims for a target. This test follows that plan on real prices.

For each confirmed pattern, entered at the close of the day the detector first saw it (no look-ahead):
  * patterns with a measured target (double tops and bottoms, head and shoulders, triangles): the target is the
    pattern's own, and the stop is half the pattern's height back through the break level, so reward to risk is 2:1;
  * level breakouts (no measured target): +8% target and 4% stop, also 2:1, for a bullish break (mirrored for bearish).
The trade ends at the first close at the target (win) or the stop (loss), else after `HORIZON` days at the market.
Result per trade is in R: +2 for a win, -1 for a loss, and a fraction of that for a timeout.

The fair comparison is the same trade (same direction and distances) opened on random other days of the same
stock. A pattern only helps if it beats that.

    python -m evaluation.pattern_targets                  # default universe, 10 years of Yahoo prices
    python -m evaluation.pattern_targets --csv frozen/AAPL.csv
"""
from __future__ import annotations

import argparse
import math
import pathlib
import random
import sys

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "technical"))
sys.path.insert(0, str(ROOT))

from evaluation import pattern_hit_rate as hr  # noqa: E402

HORIZON = 60          # trading days a trade may stay open
BASELINE_DRAWS = 40   # random same-stock entries per event
BREAKOUT_TARGET, BREAKOUT_STOP = 0.08, 0.04
STOP_FRACTION = 0.5   # stop distance as a share of the pattern's height


def trade(close: np.ndarray, i: int, bullish: bool, target_pct: float, stop_pct: float,
          horizon: int = HORIZON) -> tuple[str, float] | None:
    """Open at close[i]. ('target'|'stop'|'timeout', result in R) or None if the data ends too soon."""
    if i + horizon >= len(close) or target_pct <= 0 or stop_pct <= 0:
        return None
    sign = 1 if bullish else -1
    entry = close[i]
    for c in close[i + 1: i + 1 + horizon]:
        move = sign * (c / entry - 1)
        if move >= target_pct:
            return "target", target_pct / stop_pct
        if move <= -stop_pct:
            return "stop", -1.0
    return "timeout", sign * (close[i + horizon] / entry - 1) / stop_pct


def plan(event: dict) -> tuple[float, float] | None:
    """(target %, stop %) from the event's own geometry, or None when the entry is already past either one."""
    bullish, entry, level = event["direction"] == "bullish", event["entry"], event["level"]
    if event.get("target") is None or (isinstance(event["target"], float) and math.isnan(event["target"])):
        return BREAKOUT_TARGET, BREAKOUT_STOP
    sign = 1 if bullish else -1
    height = abs(event["target"] - level)
    stop = level - sign * STOP_FRACTION * height
    target_pct, stop_pct = sign * (event["target"] / entry - 1), sign * (1 - stop / entry)
    return (target_pct, stop_pct) if target_pct > 0 and stop_pct > 0 else None


def evaluate(prices: pd.DataFrame, ticker: str, seed: int = 7, step: int = 1) -> list[dict]:
    """One row per trade: the pattern's result and the mean result of the same trade on random days."""
    prices = prices.dropna(subset=["Close"])
    close = prices["Close"].to_numpy(dtype=float)
    events, _ = hr.scan(prices, ticker, horizon=HORIZON, step=step)
    pos = {d: k for k, d in enumerate(prices.index.strftime("%Y-%m-%d"))}
    rng = random.Random(f"{seed}-{ticker}")
    lo, hi = hr.WARMUP, len(close) - HORIZON - 1
    rows = []
    for e in events:
        p = plan(e)
        i = pos.get(e["seen_date"])
        if p is None or i is None:
            continue
        bullish = e["direction"] == "bullish"
        got = trade(close, i, bullish, *p)
        if got is None:
            continue
        base = [trade(close, j, bullish, *p) for j in (rng.randrange(lo, hi) for _ in range(BASELINE_DRAWS))]
        base = [b for b in base if b]
        rows.append({"ticker": ticker, "pattern": e["pattern"], "direction": e["direction"], "seen_date": e["seen_date"],
                     "target_pct": round(p[0], 4), "stop_pct": round(p[1], 4), "outcome": got[0], "r": round(got[1], 4),
                     "base_target": float(np.mean([b[0] == "target" for b in base])),
                     "base_r": float(np.mean([b[1] for b in base]))})
    return rows


def summarize(rows: list[dict]) -> pd.DataFrame:
    """Per pattern and direction: how trades ended, average R, and the edge over the same trade on random days."""
    df = pd.DataFrame(rows)
    out = []
    for (pattern, direction), g in df.groupby(["pattern", "direction"]):
        diff = g["r"] - g["base_r"]
        se = diff.std(ddof=1) / math.sqrt(len(g)) if len(g) > 1 else math.nan
        out.append({"pattern": pattern, "direction": direction, "trades": len(g),
                    "target_first": (g.outcome == "target").mean(), "stop_first": (g.outcome == "stop").mean(),
                    "timeout": (g.outcome == "timeout").mean(), "base_target_first": g.base_target.mean(),
                    "mean_r": g.r.mean(), "base_mean_r": g.base_r.mean(), "edge_r": diff.mean(),
                    "edge_low": diff.mean() - 1.96 * se, "edge_high": diff.mean() + 1.96 * se,
                    "beats_random_days": bool(diff.mean() - 1.96 * se > 0)})
    return pd.DataFrame(out)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    lines = ["# Do patterns reach their target before their stop?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. Each trade is opened at the close of the day the pattern was first seen "
             f"(the detector sees only the past), and closed at the target, at the stop, or after {HORIZON} trading days. "
             "Reward to risk is 2:1. R is the result in units of risk: +2 for a win, -1 for a loss. "
             "The comparison is the same trade opened on random other days of the same stock.", "",
             "| Pattern | Direction | Trades | Target first | Stop first | Timeout | Same trade, random days: target first "
             "| Average R | Random days: average R | Edge in R | 95% interval | Beats random days? |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    for r in table.itertuples():
        lines.append(f"| {r.pattern} | {r.direction} | {r.trades} | {r.target_first:.0%} | {r.stop_first:.0%} | "
                     f"{r.timeout:.0%} | {r.base_target_first:.0%} | {r.mean_r:+.2f} | {r.base_mean_r:+.2f} | "
                     f"{r.edge_r:+.2f} | {r.edge_low:+.2f} to {r.edge_high:+.2f} | {'yes' if r.beats_random_days else 'no'} |")
    lines += ["", "\"Beats random days\" means the whole 95% interval of the edge is above zero. Trades overlap in time "
              "and the stocks are today's large caps, so the intervals are optimistic; no trading costs are included."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=hr.UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved closes, one file per ticker, named TICKER.csv")
    ap.add_argument("--step", type=int, default=1, help="test every N trading days (1 = every day)")
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    data = hr.load(args.tickers, args.period, args.csv)
    rows = []
    for t, df in data.items():
        got = evaluate(df, t, step=args.step)
        rows += got
        print(f"{t}: {len(got)} trades", file=sys.stderr)
    table = summarize(rows)
    from datetime import date
    meta = {"tickers": list(data), "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pattern_targets.md").write_text(to_markdown(table, meta))
    pd.DataFrame(rows).to_csv(out / "pattern_trades.csv", index=False)
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
