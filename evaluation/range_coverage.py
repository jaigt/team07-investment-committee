"""Does the analyst's "typical one-month move" hold up?

The analyst says: at this volatility, a typical one-month move is about X% either way. "Typical" means one
standard deviation, so if the number is right about two thirds of months should land inside it, and about 95%
inside twice it. That is a checkable claim. On each test day the analyst sees only the closes up to that day, states
its range, and we look at what the stock actually did over the next 21 trading days.

Three versions of the range are compared, to see whether the 50/50 blend the analyst uses is a good choice:
recent volatility only (last month), long volatility only (last year), and the blend.

    python -m evaluation.range_coverage
    python -m evaluation.range_coverage --csv frozen/AAPL.csv
"""
from __future__ import annotations

import argparse
import math
import pathlib
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "technical"))
sys.path.insert(0, str(ROOT))

import technical as tech  # noqa: E402
from evaluation import pattern_hit_rate as hr  # noqa: E402

AHEAD = 21               # trading days: about a month
STEP = 5
LOOKBACK = 504
WARMUP = 260             # one-year volatility needs 253 closes
SCALE = (AHEAD / 252) ** 0.5
EXPECTED_1, EXPECTED_2 = 0.6827, 0.9545    # share of outcomes inside one and two standard deviations
VERSIONS = {"recent (1-month vol)": "vol_21d", "long (1-year vol)": "vol_1y", "blend (what the analyst uses)": None}


def scan(prices: pd.DataFrame, ticker: str, step: int = STEP) -> list[dict]:
    """One row per test day: each version's stated one-month range and the move that followed."""
    prices = prices.dropna(subset=["Close"])
    close = prices["Close"].to_numpy(dtype=float)
    rows = []
    for t in range(max(WARMUP, hr.WARMUP), len(prices) - AHEAD, step):
        snap = tech.technical_snapshot(prices.iloc[max(0, t + 1 - LOOKBACK): t + 1], ticker)
        if snap["vol_21d"] is None or snap["vol_1y"] is None or snap["typical_month_move"] is None:
            continue
        rows.append({"ticker": ticker, "date": prices.index[t].strftime("%Y-%m-%d"),
                     "recent": snap["vol_21d"] * SCALE, "long": snap["vol_1y"] * SCALE,
                     "blend": snap["typical_month_move"], "move": float(close[t + AHEAD] / close[t] - 1)})
    return rows


def coverage(df: pd.DataFrame, col: str) -> dict:
    z = df["move"] / df[col]
    return {"days": len(df), "inside_1": float((z.abs() <= 1).mean()), "inside_2": float((z.abs() <= 2).mean()),
            "z_std": float(z.std()), "mean_abs_move_over_range": float((df["move"].abs() / df[col]).mean())}


def summarize(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    out = []
    for label, col in zip(VERSIONS, ("recent", "long", "blend")):
        c = coverage(df, col)
        per = [coverage(g, col)["inside_1"] for _, g in df.groupby("ticker") if len(g) > 30]
        out.append({"version": label, **c, "tickers_in_band": sum(abs(p - EXPECTED_1) <= 0.1 for p in per),
                    "tickers": len(per), "worst_ticker": min(per) if per else math.nan,
                    "best_ticker": max(per) if per else math.nan})
    return pd.DataFrame(out)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    lines = ["# Does the 'typical one-month move' hold up?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. Test day every {meta['step']} trading days; the range is computed from the "
             "closes up to that day only, and compared with the stock's actual move over the next 21 trading days. "
             f"A range of one standard deviation should hold about {EXPECTED_1:.0%} of months, and twice that about "
             f"{EXPECTED_2:.0%}. The spread of actual moves divided by the stated range should be about 1.0.", "",
             "| Version of the range | Test days | Inside 1x range | Inside 2x range | Spread of move / range "
             "| Stocks within 10 points of 68% | Worst stock | Best stock |",
             "|---|---:|---:|---:|---:|---|---:|---:|"]
    for r in table.itertuples():
        lines.append(f"| {r.version} | {r.days} | {r.inside_1:.1%} | {r.inside_2:.1%} | {r.z_std:.2f} | "
                     f"{r.tickers_in_band} of {r.tickers} | {r.worst_ticker:.0%} | {r.best_ticker:.0%} |")
    lines += ["", "Reading it: inside 1x well below 68% means the range is too narrow (it understates risk); well above "
              "means too wide. A spread above 1.0 means actual moves are bigger than stated. Test days overlap "
              "(a month-long window is shared by about four test days), the stocks are today's large caps, and the "
              "10 years include the 2020 crash, so the result is a rough guide."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=hr.UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved closes, one file per ticker, named TICKER.csv")
    ap.add_argument("--step", type=int, default=STEP)
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    data = hr.load(args.tickers, args.period, args.csv)
    rows = []
    for t, df in data.items():
        rows += scan(df, t, args.step)
    table = summarize(rows)
    meta = {"tickers": list(data), "step": args.step,
            "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "range_coverage.md").write_text(to_markdown(table, meta))
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
