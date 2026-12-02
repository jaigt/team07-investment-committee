"""Do real stocks form chart patterns more often than random prices do?

A pattern detector fires on noise too. Shine, Gentle and Perry (JSM 2015) found a head-and-shoulders rule fired on
roughly one in 200 peaks of purely random data. So a count of detections means little until it is set against
what chance alone produces.

For each real stock this runs the walk-forward scan (the same one as the hit-rate test) and counts the patterns the
detector finds. It then does the same on surrogate series: the stock's own daily returns shuffled into a random
order. A surrogate has the same volatility and the same fat-tailed moves, but no trends, no support and resistance,
no memory, so any pattern found in it is chance.

If real stocks give clearly more patterns than their surrogates, the detector is picking up structure that prices
really have. If the counts are about the same, detections are what random prices produce anyway.

    python -m evaluation.pattern_chance
    python -m evaluation.pattern_chance --surrogates 10
"""
from __future__ import annotations

import argparse
import math
import pathlib
import zlib
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "technical"))
sys.path.insert(0, str(ROOT))

from evaluation import pattern_hit_rate as hr  # noqa: E402

SURROGATES = 5


def surrogate(prices: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """The same dates and starting price, with the daily returns shuffled into a random order."""
    close = prices["Close"].to_numpy(dtype=float)
    r = close[1:] / close[:-1] - 1
    new = np.concatenate([[close[0]], close[0] * np.cumprod(1 + rng.permutation(r))])
    out = prices[["Close"]].copy()
    out["Close"] = new
    if "Volume" in prices:
        out["Volume"] = prices["Volume"].to_numpy()
    return out


def rates(events: list[dict], test_days: int) -> dict[tuple[str, str], float]:
    """Patterns found per 100 test days, by (pattern, direction)."""
    out: dict[tuple[str, str], float] = {}
    for e in events:
        k = (e["pattern"], e["direction"])
        out[k] = out.get(k, 0.0) + 100.0 / test_days
    return out


def compare(prices: pd.DataFrame, ticker: str, n_surrogates: int = SURROGATES, seed: int = 5) -> dict:
    """Real and surrogate pattern rates for one stock."""
    prices = prices.dropna(subset=["Close"])
    events, base = hr.scan(prices, ticker)
    real = rates(events, len(base))
    rng = np.random.default_rng(zlib.crc32(f"{seed}-{ticker}".encode()))
    fake: dict[tuple[str, str], list[float]] = {}
    for _ in range(n_surrogates):
        ev, b = hr.scan(surrogate(prices, rng), ticker)
        got = rates(ev, len(b))
        for k in set(real) | set(got) | set(fake):
            fake.setdefault(k, []).append(got.get(k, 0.0))
    return {"ticker": ticker, "test_days": len(base), "real": real,
            "surrogate": {k: float(np.mean(v)) for k, v in fake.items()}}


def summarize(results: list[dict]) -> pd.DataFrame:
    """Per pattern and direction, across stocks: real rate, surrogate rate, ratio, and how many stocks exceed chance."""
    keys = sorted({k for r in results for k in (*r["real"], *r["surrogate"])})
    rows = []
    for k in keys:
        real = [r["real"].get(k, 0.0) for r in results]
        fake = [r["surrogate"].get(k, 0.0) for r in results]
        diff = np.array(real) - np.array(fake)
        se = diff.std(ddof=1) / math.sqrt(len(diff)) if len(diff) > 1 else math.nan
        rows.append({"pattern": k[0], "direction": k[1], "real_rate": float(np.mean(real)),
                     "chance_rate": float(np.mean(fake)),
                     "ratio": float(np.mean(real) / np.mean(fake)) if np.mean(fake) > 0 else math.nan,
                     "stocks_above_chance": int((diff > 0).sum()), "stocks": len(results),
                     "diff_low": float(diff.mean() - 1.96 * se), "diff_high": float(diff.mean() + 1.96 * se),
                     "more_than_chance": bool(diff.mean() - 1.96 * se > 0)})
    return pd.DataFrame(rows)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    lines = ["# Do real stocks form chart patterns more often than random prices?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. The detector scans each stock walk-forward (a test day every 5 trading days, "
             f"seeing only the past two years). The chance rate is the same scan on {meta['surrogates']} surrogate "
             "series per stock: the stock's own daily returns shuffled into a random order, which keeps its volatility "
             "and fat tails but removes any real structure. Rates are patterns found per 100 test days.", "",
             "| Pattern | Direction | Real stocks | Shuffled (chance) | Ratio | Stocks above chance | 95% interval of the difference "
             "| More than chance? |", "|---|---|---:|---:|---:|---|---|---|"]
    for r in table.itertuples():
        ratio = "n/a" if math.isnan(r.ratio) else f"{r.ratio:.2f}"
        lines.append(f"| {r.pattern} | {r.direction} | {r.real_rate:.2f} | {r.chance_rate:.2f} | {ratio} | "
                     f"{r.stocks_above_chance} of {r.stocks} | {r.diff_low:+.2f} to {r.diff_high:+.2f} | "
                     f"{'yes' if r.more_than_chance else 'no'} |")
    lines += ["", "A ratio near 1 means the detector finds about as many patterns in real prices as in random ones, so a "
              "detection says little. A ratio well above 1 means real prices have structure the detector is picking up. "
              "Shuffling also removes volatility clustering, so a ratio a little above 1 can come from that alone. "
              "The stocks are today's large caps."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=hr.UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved closes, one file per ticker, named TICKER.csv")
    ap.add_argument("--surrogates", type=int, default=SURROGATES)
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    data = hr.load(args.tickers, args.period, args.csv)
    results = []
    for t, df in data.items():
        results.append(compare(df, t, args.surrogates))
        print(f"{t}: done", file=sys.stderr)
    table = summarize(results)
    meta = {"tickers": list(data), "surrogates": args.surrogates,
            "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "pattern_chance.md").write_text(to_markdown(table, meta))
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
