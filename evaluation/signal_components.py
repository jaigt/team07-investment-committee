"""Which of the analyst's numbers carry information? One signal at a time, on real prices, no look-ahead.

On each test day the analyst sees only the closes up to that day and computes its snapshot. For every number we
then ask two different questions:

  * Direction signals (trend, momentum, nearness to the 52-week high, RSI): do stocks that score higher on the
    number earn more over the next month / quarter / year? Reported as the rank correlation and the spread between
    the top and bottom third of test days.
  * Risk signals (volatility, drawdown): does the number say how bumpy the road ahead is? Reported as the rank
    correlation with the stock's realised volatility over the next quarter. A risk number does not need to predict
    direction; it needs to predict the size of the swings.

    python -m evaluation.signal_components
    python -m evaluation.signal_components --csv frozen/AAPL.csv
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

FORWARD = {"1 month": 21, "3 months": 63, "12 months": 252}
RISK_AHEAD = 63          # forward realised volatility is measured over the next quarter
STEP = 5
LOOKBACK = 504
WARMUP = 260             # the 12-1 month return needs 253 closes

DIRECTION = {"ret_12_1": "12-1 month return", "from_52w_high": "Nearness to 52-week high",
             "above_sma_200": "Distance above 200-day average", "ret_126d": "6-month return",
             "ret_21d": "1-month return", "rsi_14": "RSI-14", "macd_hist": "MACD histogram"}
RISK = {"vol_21d": "1-month volatility", "vol_1y": "1-year volatility", "max_drawdown_1y": "1-year max drawdown"}


def scan(prices: pd.DataFrame, ticker: str, step: int = STEP) -> list[dict]:
    """One row per test day: every number the analyst computed, plus what the stock did next."""
    prices = prices.dropna(subset=["Close"])
    close = prices["Close"].to_numpy(dtype=float)
    daily = pd.Series(close).pct_change().to_numpy()
    rows = []
    for t in range(max(WARMUP, hr.WARMUP), len(prices) - 1, step):
        snap = tech.technical_snapshot(prices.iloc[max(0, t + 1 - LOOKBACK): t + 1], ticker)
        row = {"ticker": ticker, "date": prices.index[t].strftime("%Y-%m-%d"),
               **{k: snap.get(k) for k in [*DIRECTION, *RISK]}}
        for name, days in FORWARD.items():
            row[f"fwd_{name}"] = float(close[t + days] / close[t] - 1) if t + days < len(close) else np.nan
        row["fwd_vol"] = (float(np.nanstd(daily[t + 1: t + 1 + RISK_AHEAD], ddof=1) * math.sqrt(252))
                          if t + RISK_AHEAD < len(close) else np.nan)
        rows.append(row)
    return rows


def spearman(x: pd.Series, y: pd.Series) -> float:
    d = pd.concat([x, y], axis=1).dropna()
    return float(d.iloc[:, 0].rank().corr(d.iloc[:, 1].rank())) if len(d) > 30 else math.nan


def tercile_spread(x: pd.Series, y: pd.Series) -> float:
    """Average outcome in the top third of the signal minus the bottom third."""
    d = pd.concat([x, y], axis=1).dropna()
    if len(d) < 30:
        return math.nan
    lo, hi = d.iloc[:, 0].quantile([1 / 3, 2 / 3])
    return float(d[d.iloc[:, 0] >= hi].iloc[:, 1].mean() - d[d.iloc[:, 0] <= lo].iloc[:, 1].mean())


def per_ticker_corr(df: pd.DataFrame, signal: str, outcome: str) -> tuple[float, int]:
    """Rank correlation inside each stock, then averaged, plus how many stocks show a positive sign.
    Comparing a stock only with its own past avoids crediting the signal for simply picking the stock that happened
    to do well over these ten years."""
    cs = [spearman(g[signal], g[outcome]) for _, g in df.groupby("ticker")]
    cs = [c for c in cs if not math.isnan(c)]
    return (float(np.mean(cs)) if cs else math.nan), sum(c > 0 for c in cs)


def summarize(rows: list[dict]) -> dict[str, pd.DataFrame]:
    df = pd.DataFrame(rows)
    n_tickers = df.ticker.nunique()
    direction = []
    for sig, label in DIRECTION.items():
        for name in FORWARD:
            out = f"fwd_{name}"
            within, positive = per_ticker_corr(df, sig, out)
            direction.append({"signal": label, "ahead": name, "rank_corr": spearman(df[sig], df[out]),
                              "within_stock_corr": within, "stocks_positive": positive, "stocks": n_tickers,
                              "top_minus_bottom": tercile_spread(df[sig], df[out])})
    risk = []
    for sig, label in RISK.items():
        within, positive = per_ticker_corr(df, sig, "fwd_vol")
        # max drawdown is negative: deeper (more negative) should mean a bumpier road, so flip its sign
        s = -df[sig] if sig == "max_drawdown_1y" else df[sig]
        risk.append({"signal": label, "rank_corr": spearman(s, df["fwd_vol"]),
                     "within_stock_corr": per_ticker_corr(df.assign(**{sig: s}), sig, "fwd_vol")[0],
                     "stocks_positive": per_ticker_corr(df.assign(**{sig: s}), sig, "fwd_vol")[1], "stocks": n_tickers})
    return {"direction": pd.DataFrame(direction), "risk": pd.DataFrame(risk)}


def to_markdown(tables: dict[str, pd.DataFrame], meta: dict) -> str:
    lines = ["# Which of the analyst's numbers carry information?", "",
             f"Tickers: {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, "
             f"fetched {meta['fetched']}. Test day every {meta['step']} trading days; each number is computed from the "
             "closes up to that day only. Rank correlation runs from -1 to +1; about 0 means no information.", "",
             "## Direction: does a higher number mean higher returns ahead?", "",
             "| Signal | Looking ahead | Rank correlation (all days) | Within each stock (average) | Stocks with positive sign "
             "| Top third minus bottom third |", "|---|---|---:|---:|---|---:|"]
    for r in tables["direction"].itertuples():
        lines.append(f"| {r.signal} | {r.ahead} | {r.rank_corr:+.3f} | {r.within_stock_corr:+.3f} | "
                     f"{r.stocks_positive} of {r.stocks} | {r.top_minus_bottom:+.2%} |")
    lines += ["", "## Risk: does the number say how bumpy the next quarter will be?", "",
              "Outcome: the stock's realised volatility over the next 63 trading days (annualised). Deeper drawdown is "
              "scored as higher risk.", "",
              "| Signal | Rank correlation (all days) | Within each stock (average) | Stocks with positive sign |",
              "|---|---:|---:|---|"]
    for r in tables["risk"].itertuples():
        lines.append(f"| {r.signal} | {r.rank_corr:+.3f} | {r.within_stock_corr:+.3f} | {r.stocks_positive} of {r.stocks} |")
    lines += ["", "Test days overlap (a year-long window is shared by about fifty test days), so a correlation that looks "
              "reliable may be less so than it appears. The stocks are today's large caps, which have survived and "
              "grown, and that flatters momentum-style signals. No trading costs are included."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> dict[str, pd.DataFrame]:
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
    tables = summarize(rows)
    meta = {"tickers": list(data), "step": args.step,
            "source": "saved CSV" if args.csv else "Yahoo Finance via datalayer.get_prices",
            "start": min(d.index[0] for d in data.values()).strftime("%Y-%m-%d"),
            "end": max(d.index[-1] for d in data.values()).strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "signal_components.md").write_text(to_markdown(tables, meta))
    print(to_markdown(tables, meta))
    return tables


if __name__ == "__main__":
    main()
