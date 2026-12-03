"""Does the technical analyst's trend and momentum view point the right way?

The analyst turns its indicators (trend, momentum, mean reversion) into a stance for the user's horizon. This
checks that stance on real prices, with no look-ahead: on each test day it sees only the closes up to that day,
makes the call the live analyst would make (indicators only; chart patterns are tested separately), and we then
look at what the stock did over the next 1, 3 or 12 months.

A bullish call only helps if the stock did better after it than it does on an average day, and a bearish call
if it did worse. So the table shows the average forward return after each call next to the average over all test
days, and the spread between the bullish and bearish calls. The rank correlation between the analyst's score and
the forward return says the same thing in one number.

    python -m evaluation.signal_check
    python -m evaluation.signal_check --csv frozen/AAPL.csv
"""
from __future__ import annotations

import argparse
import json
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

FORWARD = {"short": 21, "medium": 63, "long": 252}   # trading days: about a month, a quarter, a year
STEP = 5
LOOKBACK = 504    # the analyst's two years of history


def scan(prices: pd.DataFrame, ticker: str, step: int = STEP) -> list[dict]:
    """One row per test day and horizon: the analyst's score and stance, and the stock's forward return."""
    prices = prices.dropna(subset=["Close"])
    close = prices["Close"].to_numpy(dtype=float)
    rows = []
    for t in range(hr.WARMUP, len(prices) - 1, step):
        snap = tech.technical_snapshot(prices.iloc[max(0, t + 1 - LOOKBACK): t + 1], ticker)
        for horizon, days in FORWARD.items():
            if t + days >= len(prices):
                continue
            v = tech.decide(snap, horizon)
            rows.append({"ticker": ticker, "date": prices.index[t].strftime("%Y-%m-%d"), "horizon": horizon,
                         "score": v["score"], "stance": v["stance"], "fwd_return": float(close[t + days] / close[t] - 1)})
    return rows


def spearman(x: pd.Series, y: pd.Series) -> float:
    return float(x.rank().corr(y.rank())) if len(x) > 2 else math.nan


def summarize(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    out = []
    for horizon in FORWARD:
        h = df[df.horizon == horizon]
        if h.empty:
            continue
        overall, up = h.fwd_return.mean(), (h.fwd_return > 0).mean()
        calls = {s: h[h.stance == s] for s in ("bullish", "neutral", "bearish")}
        spread = calls["bullish"].fwd_return.mean() - calls["bearish"].fwd_return.mean()
        for stance, g in calls.items():
            if g.empty:
                continue
            se = g.fwd_return.std(ddof=1) / math.sqrt(len(g)) if len(g) > 1 else math.nan
            out.append({"horizon": horizon, "forward_days": FORWARD[horizon], "stance": stance, "days": len(g),
                        "mean_return": g.fwd_return.mean(), "share_up": (g.fwd_return > 0).mean(),
                        "all_days_mean": overall, "all_days_share_up": up, "edge": g.fwd_return.mean() - overall,
                        "edge_low": g.fwd_return.mean() - overall - 1.96 * se,
                        "edge_high": g.fwd_return.mean() - overall + 1.96 * se,
                        "bull_minus_bear": spread, "rank_corr": spearman(h.score, h.fwd_return)})
    return pd.DataFrame(out)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    lines = ["# Does the analyst's trend and momentum view point the right way?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. Test day every {meta['step']} trading days; the analyst sees only the closes "
             "up to that day and its indicators set the call (no chart patterns). Forward return is the stock's return "
             "over the next month (short), quarter (medium) or year (long).", "",
             "| Horizon | Call | Days | Avg forward return | Share up | All days: avg | All days: share up | Edge | 95% interval "
             "| Bullish minus bearish | Rank correlation |",
             "|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|"]
    for r in table.itertuples():
        lines.append(f"| {r.horizon} | {r.stance} | {r.days} | {r.mean_return:+.2%} | {r.share_up:.0%} | "
                     f"{r.all_days_mean:+.2%} | {r.all_days_share_up:.0%} | {r.edge:+.2%} | "
                     f"{r.edge_low:+.2%} to {r.edge_high:+.2%} | {r.bull_minus_bear:+.2%} | {r.rank_corr:+.3f} |")
    lines += ["", "Edge is the average forward return after the call minus the average over all test days. Days overlap "
              "(a year-long window is shared by about fifty test days), so the intervals are far too narrow; read them "
              "as a rough guide. The stocks are today's large caps, and no trading costs are included."]
    return "\n".join(lines) + "\n"


def to_json(table: pd.DataFrame, meta: dict) -> str:
    """The table in the shape agents/conflict-rules/statcheck.py reads (the optional check on the vote)."""
    keep = ["horizon", "stance", "days", "edge", "edge_low", "edge_high", "bull_minus_bear", "rank_corr"]
    return json.dumps({"agent": "technical", "source": "evaluation/results/signal_check.md",
                       "prices": meta["source"], "start": meta["start"], "end": meta["end"], "fetched": meta["fetched"],
                       "rows": table[keep].round(6).to_dict("records")}, indent=1) + "\n"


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
        print(f"{t}: done", file=sys.stderr)
    table = summarize(rows)
    meta = {"tickers": list(data), "step": args.step, "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "signal_check.md").write_text(to_markdown(table, meta))
    (out / "signal_check.json").write_text(to_json(table, meta))
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
