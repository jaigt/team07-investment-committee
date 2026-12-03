"""Does ranking the universe by momentum or mean reversion beat holding SPY, or holding every stock equally, after costs?

A long-only backtest (strategy/backtest.py) on the stocks in data/universe.json. On each rebalance day it ranks the
stocks by the analyst's momentum score, its reversal score, or an even blend, all computed from closes up to that
day, and holds the top third in equal weight from the next day's close. Turnover is charged at the one-way cost of
each stock's liquidity tier that day (common/costs.py), and at half and double that, so net = gross - costs.

Each Sharpe ratio comes with a 95% block-bootstrap interval, so the low end is visible, and each strategy is set
against the equal-weight universe over the same days with an interval for the difference. Weekly, monthly and
quarterly rebalancing are compared for turnover and cost drag. Results are for the whole universe and for each cap
segment and liquidity tier. A walk-forward test (strategy/walkforward.py) then picks among the nine strategies each quarter using only
earlier days, with a 3- and a 6-month buffer, and reports the stitched out-of-sample record next to the hindsight pick.

    python -m evaluation.strategy_backtest
    python -m evaluation.strategy_backtest --source wrds
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common.costs import COST_BPS  # noqa: E402
from strategy import backtest as bt, stats, walkforward as wf  # noqa: E402
from strategy.data import load_panel  # noqa: E402
from strategy.universe import CUTOFFS, SEGMENTS, load_universe, membership  # noqa: E402

VARIANTS = {"momentum": (1.0, 0.0), "reversal": (0.0, 1.0), "even blend": (0.5, 0.5)}
FREQS = ["weekly", "monthly", "quarterly"]
COST_MULTS = [0.5, 1.0, 2.0]
BLOCK = 21        # bootstrap block: a month of trading days
SEGMENT_FREQ = "monthly"


def metrics(r: np.ndarray) -> dict:
    lo, hi = stats.sharpe_ci(r, BLOCK)
    return {"sharpe": stats.sharpe(r), "lo": lo, "hi": hi, "cagr": stats.annual_return(r),
            "vol": float(np.std(r, ddof=1) * np.sqrt(252)), "max_dd": stats.max_drawdown(r)}


def spy_on(spy: pd.Series, dates: pd.DatetimeIndex) -> np.ndarray:
    """SPY's daily returns on `dates`, with the first day (the buy day, as for the strategies) at zero."""
    r = spy.reindex(dates).fillna(0.0).to_numpy(copy=True)
    r[0] = 0.0
    return r


def strategy_row(res: bt.Result, ew: bt.Result, spy: pd.Series, mult: float = 1.0) -> dict:
    gross, net, ew_net, bench = res.gross, res.net(mult), ew.net(mult), spy_on(spy, res.dates)
    g, n = metrics(gross), metrics(net)
    dlo, dhi = stats.sharpe_diff_ci(net, ew_net, BLOCK)
    slo, shi = stats.sharpe_diff_ci(net, bench, BLOCK)
    return {"gross": g, "net": n, "vs_ew": stats.sharpe(net) - stats.sharpe(ew_net), "vs_ew_lo": dlo,
            "vs_ew_hi": dhi, "vs_spy": stats.sharpe(net) - stats.sharpe(bench), "vs_spy_lo": slo, "vs_spy_hi": shi,
            "turnover": res.annual_turnover(), "drag": g["cagr"] - n["cagr"],
            "net_by_cost": {m: stats.sharpe(res.net(m)) for m in COST_MULTS}, "holdings": res.holdings}


MIN_SEGMENT_NAMES = 6   # a point-in-time segment starts once this many of its stocks can be ranked


def run_set(inp: bt.Inputs, cols: list[str], mask: pd.DataFrame | None, freqs, spy: pd.Series) -> dict | None:
    """Every variant and frequency on one set of stocks, all starting on the same day. None for a point-in-time
    set that never holds MIN_SEGMENT_NAMES rankable stocks (a small universe split three ways)."""
    elig = inp.eligible[cols] if mask is None else inp.eligible[cols] & mask[cols].fillna(False).astype(bool)
    start = bt.first_signal_day(elig) if mask is None else bt.first_signal_day(elig, MIN_SEGMENT_NAMES, half=False)
    if start is None and mask is not None:
        return None
    out = {"start": start}
    for freq in freqs:
        ew = bt.simulate(inp, 1.0, 0.0, freq, cols, mask, equal_weight=True, start=start)
        out[("equal weight", freq)] = {**strategy_row(ew, ew, spy), "result": ew}
        for name, (wm, wr) in VARIANTS.items():
            res = bt.simulate(inp, wm, wr, freq, cols, mask, start=start)
            out[(name, freq)] = {**strategy_row(res, ew, spy), "result": res}
    return out


def run(panel, universe: dict) -> dict:
    members = membership(universe)
    tickers = [t for t in members if t in panel.close.columns]
    inp = bt.prepare(panel, tickers)
    spy = panel.close[universe["benchmark"]].pct_change(fill_method=None)
    sets = {"all": run_set(inp, tickers, None, FREQS, spy)}
    for seg in SEGMENTS:
        if panel.cap is not None:
            sets[seg] = run_set(inp, tickers, bt.segment_mask(panel.cap[tickers], seg), [SEGMENT_FREQ], spy)
        else:
            sets[seg] = run_set(inp, [t for t in tickers if members[t] == seg], None, [SEGMENT_FREQ], spy)
    for tier in bt.LIQUIDITY_TIERS:
        sets[f"{tier} liquidity"] = run_set(inp, tickers, bt.liquidity_mask(inp.liquidity_pct[tickers], tier),
                                            [SEGMENT_FREQ], spy)
    first = sets["all"][("momentum", "monthly")]["result"].dates
    held = inp.cost_bps.loc[first[0]:].where(inp.eligible.loc[first[0]:])
    return {"sets": sets, "spy": metrics(spy_on(spy, first)), "dates": first, "tickers": tickers,
            "tier_share": held.stack().value_counts(normalize=True).sort_index().to_dict(),
            "walk": walk_forward_rows(inp, sets["all"], tickers, spy)}


def walk_forward_rows(inp: bt.Inputs, a: dict, tickers: list[str], spy: pd.Series) -> dict:
    """{buffer: walk-forward result, picks and comparison rows}, choosing among the nine whole-universe runs."""
    labels = {f"{name} {freq}": (name, freq) for name in VARIANTS for freq in FREQS}
    cands = {k: (*VARIANTS[n], f) for k, (n, f) in labels.items()}
    full = {k: a[nf]["result"] for k, nf in labels.items()}
    hind = wf.hindsight_pick(full)
    out = {}
    for buffer in wf.BUFFERS:
        w = wf.walk_forward(inp, cands, start=a["start"], buffer=buffer, columns=tickers, full=full)
        dates = w["result"].dates
        ew = wf.restrict(a[("equal weight", "monthly")]["result"], dates)
        out[buffer] = {**w, "hindsight": hind, "spy": metrics(spy_on(spy, dates)), "rows": {
            "walk-forward pick": strategy_row(w["result"], ew, spy),
            f"hindsight pick ({hind})": strategy_row(wf.restrict(full[hind], dates), ew, spy),
            "equal weight monthly": strategy_row(ew, ew, spy)}}
    return out


def _s(m: dict) -> str:
    return f"{m['sharpe']:.2f} ({m['lo']:.2f} to {m['hi']:.2f})"


def _d(r: dict, vs: str) -> str:
    return f"{r['vs_' + vs]:+.2f} ({r[f'vs_{vs}_lo']:+.2f} to {r[f'vs_{vs}_hi']:+.2f})"


def segment_table(sets: dict, keys: dict[str, str], label: str) -> list[str]:
    """One row per (set, strategy) at the segment frequency; keys maps set name -> label shown."""
    L = [f"| {label} | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus {label.lower()} equal weight (95% "
         "interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year "
         "| Max drawdown |",
         "|---|---|---:|---|---|---|---:|---:|---:|---:|"]
    for key, shown in keys.items():
        if sets.get(key) is None:
            L.append(f"| {shown} | too few stocks (fewer than {MIN_SEGMENT_NAMES} can be ranked on any day) "
                     "|  |  |  |  |  |  |  |  |")
            continue
        for name in ["equal weight", *VARIANTS]:
            r = sets[key][(name, SEGMENT_FREQ)]
            vs = "" if name == "equal weight" else _d(r, "ew")
            L.append(f"| {shown} | {name} | {r['holdings']} | {_s(r['net'])} | {vs} | {_d(r, 'spy')} | "
                     f"{r['net']['cagr']:+.1%} | {r['turnover']:.0%} | {r['drag']:.2%} | {r['net']['max_dd']:.1%} |")
    return L


def walk_forward_markdown(walk: dict) -> list[str]:
    any_w = next(iter(walk.values()))
    L = ["", "## Walk-forward: choosing the strategy without hindsight", "",
         "The tables above compare nine strategies (three scores at three rebalance frequencies) over the same days "
         "they report on, so their best row is picked with hindsight. Here the pick is made the way it would be live. "
         f"Each quarter ({any_w['test_len']} trading days) the strategy with the highest net Sharpe over the training "
         f"days is chosen: every day from the backtest's first trade day up to a buffer before the quarter, with at "
         f"least {any_w['train_min']} trading days of training. The pick is traded through the quarter starting from "
         "the book the previous quarter ended with, so switching pays its turnover at each stock's cost tier, and "
         "each quarter opens with a rebalance to the pick. The quarters are back to back, so the stitched series is "
         "one account's out-of-sample record. The hindsight pick is the strategy with the best net Sharpe over the "
         "whole backtest, shown on the same days; so are equal weight and SPY. Intervals and costs as above."]
    for buffer, w in walk.items():
        res, picks = w["result"], w["picks"]
        counts = pd.Series([p["pick"] for p in picks]).value_counts()
        L += ["", f"### {round(buffer / 21)}-month buffer ({buffer} trading days)", "",
              f"Out-of-sample days: {res.dates[0].date()} to {res.dates[-1].date()} ({len(res.dates)} trading days, "
              f"{len(picks)} quarters). Picks: " + ", ".join(f"{k} {v} of {len(picks)}" for k, v in counts.items())
              + f". Strategy changes: {sum(a['pick'] != b['pick'] for a, b in zip(picks, picks[1:]))}.", "",
              "| Strategy | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% "
              "interval) | Annual return net | Volatility | Turnover per year | Cost drag per year | Max drawdown |",
              "|---|---|---|---|---:|---:|---:|---:|---:|"]
        for name, r in w["rows"].items():
            vs = "" if name == "equal weight monthly" else _d(r, "ew")
            L.append(f"| {name} | {_s(r['net'])} | {vs} | {_d(r, 'spy')} | {r['net']['cagr']:+.1%} | "
                     f"{r['net']['vol']:.1%} | {r['turnover']:.0%} | {r['drag']:.2%} | {r['net']['max_dd']:.1%} |")
        sp = w["spy"]
        L.append(f"| SPY buy and hold | {_s(sp)} |  |  | {sp['cagr']:+.1%} | {sp['vol']:.1%} |  |  | "
                 f"{sp['max_dd']:.1%} |")
    return L


def to_markdown(out: dict, meta: dict) -> str:
    sets, spy = out["sets"], out["spy"]
    tiers = ", ".join(f"{k} {v:g} bps" for k, v in COST_BPS.items())
    L = ["# Strategy backtest: momentum and mean reversion against SPY and the equal-weight universe", "",
         f"Tickers ({len(out['tickers'])}): " + "; ".join(f"{s}: {', '.join(meta['segments'][s])}" for s in SEGMENTS)
         + f". Benchmark: {meta['benchmark']}. Prices: {meta['source']}, {meta['start']} to {meta['end']}, fetched "
         f"{meta['fetched']}. Backtest days: {out['dates'][0].date()} to {out['dates'][-1].date()} "
         f"({len(out['dates'])} trading days); the first year of prices is used up by the 12-1 month return.", "",
         "Method: on each rebalance day (last trading day of the week, month or quarter) rank the stocks that have a year "
         "of history and a full 63-day liquidity window by the score, using closes up to that day only; hold the top "
         "third in equal weight, bought at the next day's close; let weights drift until the next rebalance. "
         "Scores are the live analyst's: momentum = its momentum sub-analyst, reversal = its 3-day, 5-day and 1-month "
         "reversal sub-analyst, even blend = half each. Costs: each unit of turnover pays the stock's one-way cost "
         f"for its liquidity tier that day ({tiers}; tier = 63-day average dollar volume percentile within the "
         "universe), times the cost multiplier. Sharpe ratios are annualised from daily returns with no risk-free "
         f"rate subtracted; intervals are 95% circular block bootstrap ({BLOCK}-day blocks, 2000 draws). Max drawdown "
         "is on net returns, shown as the size of the fall from the running peak. Turnover is the share of the portfolio replaced per year (one-way). Share of eligible "
         "stock-days in each cost tier: " + ", ".join(f"{b:g} bps {v:.0%}" for b, v in out["tier_share"].items())
         + ".", "",
         f"Benchmark over the same days: SPY buy-and-hold Sharpe {_s(spy)}, annual return {spy['cagr']:+.1%}, max "
         f"drawdown {spy['max_dd']:.1%}.", "",
         "## Whole universe, by rebalance frequency (costs at 1x the shared model)", "",
         "| Strategy | Rebalance | Gross Sharpe (95% interval) | Net Sharpe (95% interval) | Net minus equal weight "
         "(95% interval) | Net minus SPY (95% interval) | Annual return gross / net | Turnover per year "
         "| Cost drag per year | Max drawdown |",
         "|---|---|---|---|---|---|---|---:|---:|---:|"]
    a = sets["all"]
    for freq in FREQS:
        for name in ["equal weight", *VARIANTS]:
            r = a[(name, freq)]
            vs = "" if name == "equal weight" else _d(r, "ew")
            L.append(f"| {name} | {freq} | {_s(r['gross'])} | {_s(r['net'])} | {vs} | {_d(r, 'spy')} | "
                     f"{r['gross']['cagr']:+.1%} / "
                     f"{r['net']['cagr']:+.1%} | {r['turnover']:.0%} | {r['drag']:.2%} | {r['net']['max_dd']:.1%} |")
    L += ["", "## Cost sensitivity: net Sharpe at other cost levels", "",
          "| Strategy | Rebalance | Gross | " + " | ".join(f"{m:g}x costs" for m in COST_MULTS) + " |",
          "|---|---|---:|" + "---:|" * len(COST_MULTS)]
    for name in ["equal weight", *VARIANTS]:
        for freq in FREQS:
            r = a[(name, freq)]
            L.append(f"| {name} | {freq} | {r['gross']['sharpe']:.2f} | "
                     + " | ".join(f"{r['net_by_cost'][m]:.2f}" for m in COST_MULTS) + " |")
    L += walk_forward_markdown(out["walk"])
    L += ["", f"## By cap segment ({SEGMENT_FREQ} rebalancing, costs at 1x)", "", meta["segment_note"], ""]
    L += segment_table(sets, {seg: seg for seg in SEGMENTS}, "Segment")
    L += ["", f"## By liquidity tier ({SEGMENT_FREQ} rebalancing, costs at 1x)", "",
          "Membership is point-in-time: on each rebalance day a stock belongs to the tier of its 63-day average dollar "
          "volume percentile within the whole universe that day (high: top third, mid: middle third, low: bottom "
          "third), the same tiers that set its trading cost, so every stock in a tier pays that tier's cost. A stock "
          "can move between tiers over the years; it is ranked within its tier only.", ""]
    L += segment_table(sets, {f"{t} liquidity": t for t in bt.LIQUIDITY_TIERS}, "Liquidity")
    runs = ([("all", f) for f in FREQS] + [(seg, SEGMENT_FREQ) for seg in SEGMENTS]
            + [(f"{t} liquidity", SEGMENT_FREQ) for t in bt.LIQUIDITY_TIERS])

    def listed(test) -> str:
        hits = [f"{name} ({'whole universe' if s == 'all' else s}, {f})" for s, f in runs for name in VARIANTS
                if sets.get(s) is not None and test(sets[s][(name, f)])]
        return ", ".join(hits) if hits else "none"
    L += ["", "## Reading the tables", "",
          "Net Sharpe above the equal-weight stocks of the same set, with the whole 95% interval of the difference above "
          f"zero: {listed(lambda r: r['vs_ew_lo'] > 0)}. Reliably below it: {listed(lambda r: r['vs_ew_hi'] < 0)}. "
          f"Reliably above SPY: {listed(lambda r: r['vs_spy_lo'] > 0)}. An interval that spans zero means the "
          "backtest cannot tell the strategy from the benchmark over these years.", "",
          "## Caveats", "",
          "- Survivorship and look-ahead in the universe: every stock was picked in " + meta["fetched"][:4]
          + " from today's market cap and trading volume, and the large caps are well-known names. Stocks that were "
          "delisted, acquired or went bankrupt over the ten years are missing, which flatters every long-only result "
          "here, and segment labels use today's cap (fallen stocks sit in small, winners in large).",
          "- Momentum on today's winners: a ranking that buys what went up is helped most by a list built from what "
          "ended up large; the large-cap momentum result is the one most exposed to this.",
          "- Many comparisons (three scores, three frequencies, four cost levels, four sets): a single interval that "
          "clears zero by a little is what chance alone would produce somewhere in a table this size.",
          "- The walk-forward test removes hindsight from the choice among the nine strategies, not from the list "
          "of nine itself, nor from the universe: both were set after the team had seen the market of these years.",
          "- Costs are assumptions (common/costs.py), not measured fills; there is no market impact beyond the tier "
          "cost, no borrowing (long only) and no taxes. The trade is at the next day's close after the signal.",
          "- Sharpe ratios have no risk-free rate subtracted, which flatters every row, the benchmarks included, by "
          "about the average T-bill yield over volatility (roughly 0.1 here).",
          "- Prices are dividend- and split-adjusted closes, so returns include dividends; dollar volume uses the "
          "close as traded."]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", choices=["yahoo", "wrds"], default="yahoo")
    ap.add_argument("--period", default="10y", help="Yahoo history to load")
    ap.add_argument("--universe", default=str(ROOT / "data" / "universe.json"))
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    u = load_universe(args.universe)
    panel = load_panel([*membership(u), u["benchmark"]], args.source, args.period)
    out = run(panel, u)
    segment_note = (f"Segment membership is point-in-time from the daily caps in the source (large at or above "
                    f"${CUTOFFS['large'] / 1e9:g} billion, mid ${CUTOFFS['mid'] / 1e9:g} to {CUTOFFS['large'] / 1e9:g} "
                    f"billion, small ${CUTOFFS['small'] / 1e6:g} million to ${CUTOFFS['mid'] / 1e9:g} billion)."
                    if panel.cap is not None else
                    f"Segments are the fixed lists in data/universe.json, classified on {u['as_of']} by market cap "
                    f"(large at or above ${CUTOFFS['large'] / 1e9:g} billion, mid ${CUTOFFS['mid'] / 1e9:g} to "
                    f"{CUTOFFS['large'] / 1e9:g} billion, small ${CUTOFFS['small'] / 1e6:g} million to "
                    f"${CUTOFFS['mid'] / 1e9:g} billion). The liquidity tier, and so the cost, is still ranked "
                    "within the whole universe.")
    meta = {"segments": {s: [t for t in u[s] if t in out["tickers"]] for s in SEGMENTS}, "benchmark": u["benchmark"],
            "source": panel.source, "start": panel.close.index[0].strftime("%Y-%m-%d"),
            "end": panel.close.index[-1].strftime("%Y-%m-%d"), "fetched": date.today().isoformat(),
            "segment_note": segment_note}
    md = to_markdown(out, meta)
    dest = pathlib.Path(args.out)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "strategy_backtest.md").write_text(md)
    print(md)
    return out


if __name__ == "__main__":
    main()
