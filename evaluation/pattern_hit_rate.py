"""How often did each chart pattern call the direction right? A walk-forward check on real prices.

No look-ahead: on each test day the detector sees only the last two years of closes up to that day (the
same window the live analyst uses). It runs every `step` trading days. Each confirmed pattern is counted
once, on the first day it is seen, and that day's close is the entry. The outcome is the close `horizon`
trading days later.

A bullish pattern is a hit if price is higher after `horizon` days, a bearish one if it is lower. The base
rate is how often ANY `horizon`-day window on the same test days went up (or down). A pattern only tells
you something if its hit rate clearly beats that base rate, which matters because stocks rise more often
than they fall.

Caveats for the report: events on the same ticker and dates overlap, so they are not independent and the
intervals are optimistic; the default universe is today's large caps, which carries survivorship bias.

    python -m evaluation.pattern_hit_rate                          # default universe, 10 years of Yahoo prices
    python -m evaluation.pattern_hit_rate --weekly                 # the weekly chart the analyst reads for a long horizon
    python -m evaluation.pattern_hit_rate --tickers AAPL MSFT      # a smaller universe
    python -m evaluation.pattern_hit_rate --csv frozen/AAPL.csv    # saved closes (Date,Close[,Volume]) instead
"""
from __future__ import annotations

import argparse
import math
import pathlib
import sys
from datetime import date

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "technical"))
sys.path.insert(0, str(ROOT))

import patterns as pt  # noqa: E402
import technical as tech  # noqa: E402

UNIVERSE = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM", "XOM", "JNJ",
            "PG", "KO", "WMT", "CROX", "AMD", "NFLX", "DIS", "BA", "CAT", "SPY"]
WINDOW = 504      # about two years of trading days, as in the live analyst
WARMUP = 260      # a year of history before the first test day
HORIZON = 20
STEP = 5
# The weekly chart, as the analyst reads it for a long horizon: bars, warm-up bars, swing size, horizon, step.
WEEKLY = {"window": 260, "warmup": 52, "threshold": 0.10, "horizon": 13, "step": 1}


def scan(prices: pd.DataFrame, ticker: str, horizon: int = HORIZON, step: int = STEP,
         weekly: bool = False) -> tuple[list[dict], list[int]]:
    """(pattern events, base-rate outcomes) for one ticker. Base outcomes: +1 up, -1 down, 0 flat, per test day.
    With `weekly`, bars are weeks and `horizon` and `step` count weeks."""
    prices = prices.dropna(subset=["Close"])
    window, warmup, threshold = (WEEKLY["window"], WEEKLY["warmup"], WEEKLY["threshold"]) if weekly \
        else (WINDOW, WARMUP, pt.PIVOT_THRESHOLD)
    if weekly:
        prices = tech.weekly(prices)
    close = prices["Close"].to_numpy(dtype=float)
    seen: set[tuple[str, str]] = set()
    events, base = [], []
    for t in range(warmup, len(prices) - horizon, step):
        fwd = float(close[t + horizon] / close[t] - 1)
        base.append(int(fwd > 0) - int(fwd < 0))
        found = pt.detect_patterns(prices.iloc[max(0, t + 1 - window): t + 1], threshold)
        for p in found["patterns"]:
            if p["status"] != "confirmed" or p["direction"] not in ("bullish", "bearish"):
                continue
            key = (p["pattern"], p["breakout_date"])
            if key in seen:
                continue
            seen.add(key)
            events.append({
                "ticker": ticker, "pattern": p["pattern"], "direction": p["direction"],
                "start": p["start"], "end": p["end"], "level": p["level"], "target": p["target"],
                "breakout_date": p["breakout_date"], "seen_date": prices.index[t].strftime("%Y-%m-%d"),
                "entry": round(float(close[t]), 4), "fwd_return": round(float(fwd), 6),
                "hit": bool(fwd > 0) if p["direction"] == "bullish" else bool(fwd < 0),
            })
    return events, base


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a hit rate of k out of n."""
    if n == 0:
        return math.nan, math.nan
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def summarize(events: list[dict], base: list[int]) -> pd.DataFrame:
    """One row per pattern: events, hit rate with its interval, mean forward return, and the base rate."""
    up = sum(b > 0 for b in base) / len(base) if base else math.nan
    down = sum(b < 0 for b in base) / len(base) if base else math.nan
    rows = []
    for name in sorted({e["pattern"] for e in events}):
        evs = [e for e in events if e["pattern"] == name]
        for direction in ("bullish", "bearish"):
            d = [e for e in evs if e["direction"] == direction]
            if not d:
                continue
            k, n = sum(e["hit"] for e in d), len(d)
            lo, hi = wilson(k, n)
            rate = up if direction == "bullish" else down
            rows.append({"pattern": name, "direction": direction, "events": n, "hit_rate": k / n,
                         "ci_low": lo, "ci_high": hi, "base_rate": rate, "edge": k / n - rate,
                         "mean_fwd_return": sum(e["fwd_return"] for e in d) / n,
                         "beats_base": lo > rate})
    return pd.DataFrame(rows)


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    unit = meta.get("unit", "day")
    lines = [f"# Chart-pattern hit rates ({meta['horizon']}-{unit} horizon{', weekly chart' if unit == 'week' else ''})", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. Test {unit} every {meta['step']} {unit}(s); detector sees {meta.get('seen', 'two years')} up to "
             f"that point only. Base rate: share of all {meta['horizon']}-{unit} windows on the same test points that went "
             f"up ({meta['base_up']:.1%}) or down ({meta['base_down']:.1%}).", "",
             "| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean fwd return | Beats base? |",
             "|---|---|---:|---:|---|---:|---:|---:|---|"]
    for r in table.itertuples():
        lines.append(f"| {r.pattern} | {r.direction} | {r.events} | {r.hit_rate:.1%} | {r.ci_low:.1%} to {r.ci_high:.1%} "
                     f"| {r.base_rate:.1%} | {r.edge:+.1%} | {r.mean_fwd_return:+.2%} | {'yes' if r.beats_base else 'no'} |")
    lines += ["", "\"Beats base\" means the whole 95% interval sits above the base rate. Events overlap in time, so "
              "the intervals are optimistic; treat a \"no\" as no reliable edge, not as proof of none."]
    return "\n".join(lines) + "\n"


class _NoLog:
    def record(self, *args, **kwargs) -> dict:
        return {"id": 0}


def load(tickers: list[str], period: str, csvs: list[str]) -> dict[str, pd.DataFrame]:
    if csvs:
        return {pathlib.Path(c).stem.upper(): pd.read_csv(c, index_col=0, parse_dates=True) for c in csvs}
    from datalayer.prices import DataUnavailable, get_prices
    out = {}
    for t in tickers:
        try:
            out[t] = get_prices(t, period, log=_NoLog())
        except DataUnavailable as e:
            print(f"skipping {t}: {e}", file=sys.stderr)
    return out


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="+", default=UNIVERSE)
    ap.add_argument("--period", default="10y")
    ap.add_argument("--csv", nargs="*", default=[], help="saved closes, one file per ticker, named TICKER.csv")
    ap.add_argument("--weekly", action="store_true", help="read weekly bars with a 10% swing, 13-week horizon")
    ap.add_argument("--horizon", type=int, default=None)
    ap.add_argument("--step", type=int, default=None)
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    base_cfg = {"horizon": WEEKLY["horizon"], "step": WEEKLY["step"]} if args.weekly else {"horizon": HORIZON, "step": STEP}
    horizon = args.horizon or base_cfg["horizon"]
    step = args.step or base_cfg["step"]
    data = load(args.tickers, args.period, args.csv)
    events, base = [], []
    for t, df in data.items():
        ev, b = scan(df, t, horizon, step, args.weekly)
        events += ev
        base += b
        print(f"{t}: {len(ev)} pattern events, {len(b)} test days", file=sys.stderr)
    table = summarize(events, base)
    starts = [df.index[0] for df in data.values()]
    ends = [df.index[-1] for df in data.values()]
    meta = {"horizon": horizon, "step": step, "unit": "week" if args.weekly else "day",
            "seen": "five years of weekly bars" if args.weekly else "two years", "tickers": list(data),
            "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(starts).strftime("%Y-%m-%d"), "end": max(ends).strftime("%Y-%m-%d"),
            "fetched": date.today().isoformat(),
            "base_up": sum(b > 0 for b in base) / len(base), "base_down": sum(b < 0 for b in base) / len(base)}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    suffix = "_weekly" if args.weekly else ""
    (out / f"pattern_hit_rate{suffix}.md").write_text(to_markdown(table, meta))
    pd.DataFrame(events).to_csv(out / f"pattern_events{suffix}.csv", index=False)
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
