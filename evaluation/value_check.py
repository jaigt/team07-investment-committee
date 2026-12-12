"""Does the value analyst's cheap-or-expensive call point the right way over the following year?

The value analyst turns two P/E comparisons into a stance: the company's P/E against its own fiscal-year P/Es, and
against its peers' (agents/value/value_analyst.py, `view`). This replays that call at the end of every month on the
WRDS extract, with no look-ahead, then looks at what each stock did over the next 12 and 36 months. Value is a
slow signal, so it is judged on a year or more, not the month and quarter the technical check uses.

No look-ahead: on a test date a quarter or a year counts only once it was public (its Compustat report date, or the
extract's filing-lag rule where there is none), and the price is that day's.

Two changes from the live analyst, both to keep a split from corrupting a test run over ten years:
  - P/E is market value / net income (CRSP market cap over the last four quarters' net income), where the live
    analyst uses price / diluted EPS. They differ only by the share count, and a market value does not move on a split.
  - The peers are the hand-written peer groups, kept to the tickers in the extract. A stock with fewer than two peers
    in the extract is judged on its own history only (the live analyst does the same when it finds too few peers).

Cheap against its benchmarks is bullish and expensive is bearish, as in the live `view`. On each test date the check
compares the average forward return of the bullish stocks with the bearish ones and with all stocks that day, then
averages over dates. Intervals are block bootstraps over the dates (windows overlap), wider and more honest than the
technical check's. The pass rule is the technical check's: bullish minus bearish above zero and the bullish edge's
interval entirely above zero. That rule needs cheap stocks to beat the average by several points a year before it can
pass, which a plain P/E signal with this much data cannot show, so the vote does not cut value on a fail alone: it
cuts only on evidence against the call, a bullish-minus-bearish interval entirely below zero (see
agents/conflict-rules/statcheck.py). The 12-month result is the one the vote reads; 36 months is a robustness check.

    python -m evaluation.value_check --wrds data/wrds
"""
from __future__ import annotations

import argparse
import json
import pathlib
import statistics
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from strategy import stats  # noqa: E402

BAND = 0.10                  # the live analyst's "in line" band (agents/value/value_analyst.py)
STALE_DAYS = 548             # the live analyst's limit on how old the latest period may be
MAX_PEERS = 4
YEARS = 5                    # fiscal years of own history the live analyst reads
MIN_PER_SIDE = 3             # fewest bullish and bearish stocks a date needs to count
WINDOWS = {"12m": 12, "36m": 36}          # months of forward return
NOT_COMPANIES = {"SPY", "QQQ", "VTI"}     # funds: the analyst gives them no valuation
FOREIGN = {"TSM", "ASML"}                 # accounts in another currency: the analyst computes no P/E


def stance_from(pe_vs_history: float | None, pe_vs_peers: float | None) -> tuple[str, float]:
    """The live analyst's `view`, copied so this check runs without its data-layer imports. A test pins them together."""
    votes = [(-1 if d > BAND else 1 if d < -BAND else 0) for d in (pe_vs_history, pe_vs_peers) if d is not None]
    if not votes:
        return "neutral", 0.3
    score = sum(votes)
    stance = "bullish" if score > 0 else "bearish" if score < 0 else "neutral"
    return stance, {0: 0.5, 1: 0.6, 2: 0.8}[abs(score)] - (0.1 if len(votes) == 1 else 0.0)


def peers_of(ticker: str, groups: dict) -> list[str]:
    for members in groups.values():
        if ticker in members:
            return [m for m in members if m != ticker][:MAX_PEERS]
    return []


def load(wrds: pathlib.Path) -> dict:
    """The extract's files, with the dates parsed. Nothing here is written back."""
    m = pd.read_csv(wrds / "mapping.csv", dtype=str)
    m = m[~m.ticker.isin(NOT_COMPANIES | FOREIGN)]
    ret = pd.read_csv(wrds / "returns.csv", usecols=["permno", "date", "ret", "cap_usd"], dtype={"permno": str},
                      parse_dates=["date"])
    q = pd.read_csv(wrds / "fundamentals_q.csv", dtype={"gvkey": str}, parse_dates=["datadate", "available_date"])
    a = pd.read_csv(wrds / "fundamentals.csv", dtype={"gvkey": str}, parse_dates=["datadate", "available_date"])
    return {"map": m, "returns": ret, "quarterly": q, "annual": a}


def ttm_pe(cap: float, quarters: pd.DataFrame, t: pd.Timestamp) -> float | None:
    """Market value over the last four reported quarters' net income, using only quarters public by t."""
    seen = quarters[quarters.available_date <= t].sort_values("datadate").tail(4)
    if len(seen) < 4 or (t - seen.datadate.iloc[-1]).days > STALE_DAYS:
        return None
    if (seen.datadate.iloc[-1] - seen.datadate.iloc[0]).days > 300:      # four consecutive quarters, not a gappy run
        return None
    ni = seen.niq.sum()
    return cap / ni if ni > 0 and cap and cap > 0 else None


def history_pe(cap_series: pd.Series, annual: pd.DataFrame, t: pd.Timestamp) -> float | None:
    """Median of the last YEARS fiscal-year P/Es (market value at the year end over the year's net income),
    each public by t. None when fewer than two have a price, as in the live analyst."""
    seen = annual[annual.available_date <= t].sort_values("datadate").tail(YEARS)
    pes = []
    for row in seen.itertuples():
        if row.datadate < cap_series.index[0] or not row.ni or row.ni <= 0:
            continue
        cap = cap_series.asof(row.datadate)
        if cap and cap > 0:
            pes.append(cap / row.ni)
    return statistics.median(pes) if len(pes) >= 2 else None


def month_ends(dates: pd.DatetimeIndex) -> list[pd.Timestamp]:
    s = pd.Series(dates, index=dates)
    return list(s.groupby([dates.year, dates.month]).max())


def scan(data: dict, groups: dict, windows: dict = WINDOWS) -> pd.DataFrame:
    """One row per stock, month-end and window: the call and the forward return."""
    returns = data["returns"]
    by_permno = {p: g.set_index("date").sort_index() for p, g in returns.groupby("permno")}
    q = {g: d for g, d in data["quarterly"].groupby("gvkey")}
    a = {g: d for g, d in data["annual"].groupby("gvkey")}
    tickers = dict(zip(data["map"].ticker, zip(data["map"].permno, data["map"].gvkey)))
    cum = {p: (1 + d.ret.fillna(0.0)).cumprod() for p, d in by_permno.items()}
    all_days = pd.DatetimeIndex(sorted(returns.date.unique()))
    last_day = all_days[-1]

    rows = []
    for t in month_ends(all_days):
        pe, hist = {}, {}
        for tic, (permno, gvkey) in tickers.items():
            d = by_permno.get(permno)
            if d is None or t not in d.index or gvkey not in q or gvkey not in a:
                continue
            cap = d.cap_usd.get(t)
            pe[tic] = ttm_pe(cap, q[gvkey], t)
            hist[tic] = history_pe(d.cap_usd.dropna(), a[gvkey], t)
        for tic, (permno, gvkey) in tickers.items():
            if pe.get(tic) is None:
                continue
            vs_hist = pe[tic] / hist[tic] - 1 if hist.get(tic) else None
            peer_pes = [pe[p] for p in peers_of(tic, groups) if pe.get(p)]
            vs_peers = pe[tic] / statistics.median(peer_pes) - 1 if len(peer_pes) >= 2 else None
            stance, _ = stance_from(vs_hist, vs_peers)
            for name, months in windows.items():
                end = t + pd.DateOffset(months=months)
                if end > last_day:
                    continue
                c = cum[permno]
                end_day = c.index[c.index <= end][-1]
                fwd = float(c.loc[end_day] / c.loc[t] - 1)
                rows.append({"ticker": tic, "date": t, "window": name, "stance": stance, "fwd_return": fwd,
                             "pe_vs_history": vs_hist, "pe_vs_peers": vs_peers})
    return pd.DataFrame(rows)


def per_date(w: pd.DataFrame) -> pd.DataFrame:
    """One row per test date with at least MIN_PER_SIDE bullish and bearish stocks: each group's average return."""
    out = []
    for t, g in w.groupby("date"):
        b, s = g[g.stance == "bullish"].fwd_return, g[g.stance == "bearish"].fwd_return
        if len(b) < MIN_PER_SIDE or len(s) < MIN_PER_SIDE:
            continue
        out.append({"date": t, "all": g.fwd_return.mean(), "bullish": b.mean(), "bearish": s.mean(),
                    "neutral": g[g.stance == "neutral"].fwd_return.mean()})
    return pd.DataFrame(out)


def summarize(rows: pd.DataFrame, windows: dict = WINDOWS) -> pd.DataFrame:
    out = []
    for name, months in windows.items():
        w = rows[rows.window == name]
        d = per_date(w)
        if d.empty:
            continue
        spread = (d.bullish - d.bearish).to_numpy()
        block = max(1, min(months, len(d) // 4))
        s_lo, s_hi = stats.mean_ci(spread, block)
        for stance in ("bullish", "neutral", "bearish"):
            e = (d[stance] - d["all"]).dropna().to_numpy()
            if len(e) < 4:
                continue
            lo, hi = stats.mean_ci(e, block)
            out.append({"window": name, "forward_months": months, "stance": stance, "dates": len(e),
                        "stocks": int((w.stance == stance).sum()), "mean_return": float(d[stance].mean()),
                        "all_stocks_mean": float(d["all"].mean()), "edge": float(e.mean()), "edge_low": lo,
                        "edge_high": hi, "bull_minus_bear": float(spread.mean()),
                        "spread_low": s_lo, "spread_high": s_hi, "block_months": block})
    return pd.DataFrame(out)


def passes(table: pd.DataFrame, window: str) -> bool | None:
    """The check's pass rule on one window: bullish minus bearish above zero, bullish edge interval above zero."""
    bull = table[(table.window == window) & (table.stance == "bullish")]
    if bull.empty:
        return None
    r = bull.iloc[0]
    return bool(r.bull_minus_bear > 0 and r.edge_low > 0)


def verdict(table: pd.DataFrame, window: str) -> str | None:
    """What the vote does with one window: 'passes' (keeps weight), 'against' (spread interval entirely below zero:
    weight cut) or 'inconclusive' (neither: weight kept). None when there is no row."""
    bull = table[(table.window == window) & (table.stance == "bullish")]
    if bull.empty:
        return None
    r = bull.iloc[0]
    if r.bull_minus_bear > 0 and r.edge_low > 0:
        return "passes"
    return "against" if r.spread_high < 0 else "inconclusive"


def coverage(rows: pd.DataFrame, window: str = "12m") -> dict:
    """How much of the live two-vote call the replay could rebuild, and which test dates were dropped."""
    w = rows[rows.window == window]
    kept = set(per_date(w).date)
    dropped = sorted(set(w.date) - kept)
    both = w.pe_vs_history.notna() & w.pe_vs_peers.notna()
    return {"rows": len(w), "peer_share": float(w.pe_vs_peers.notna().mean()),
            "history_share": float(w.pe_vs_history.notna().mean()), "both_share": float(both.mean()),
            "peer_tickers": sorted(w[w.pe_vs_peers.notna()].ticker.unique()),
            "dates_total": int(w.date.nunique()), "dates_dropped": len(dropped),
            "dropped_by_year": {str(y): n for y, n in pd.Series([d.year for d in dropped]).value_counts().sort_index().items()}}


def to_markdown(table: pd.DataFrame, meta: dict) -> str:
    c = meta["coverage"]
    lines = ["# Does the value analyst's cheap-or-expensive call point the right way?", "",
             f"Stocks: {meta['stocks']} with WRDS prices and fundamentals ({', '.join(meta['tickers'])}). Prices and "
             f"fundamentals: WRDS extract of {meta['extract_date']}; month-end test dates {meta['first']} to "
             f"{meta['last']} for the 12-month window. The stance rule is the live analyst's: P/E (market value over net "
             "income, report dates respected) against its own five fiscal years and against its peers. Forward return "
             "is the total return over the next 12 or 36 months.", "",
             f"**How much of the call was replayed.** Of the {c['rows']} stock-months in the 12-month window, "
             f"{c['history_share']:.1%} have a comparison with the stock's own history and only {c['peer_share']:.1%} "
             f"have a peer comparison ({len(c['peer_tickers'])} tickers: {', '.join(c['peer_tickers'])}); "
             f"{c['both_share']:.1%} have both. Most peer groups have fewer than two members in the extract. So this "
             "mainly tests the 'P/E against its own history' half of the call; the peer half and the "
             "both-votes-agree case are barely tested.", "",
             f"**Dates dropped.** A test date counts only with at least {MIN_PER_SIDE} bullish and {MIN_PER_SIDE} "
             f"bearish stocks; {c['dates_dropped']} of {c['dates_total']} month-ends fail that "
             f"({_years(c['dropped_by_year'])}). Dropping dates by the call's own spread can tilt the sample, so read "
             "the result with that in mind.", "",
             "| Window | Call | Test dates | Stock-months | Avg forward return | All stocks: avg | Edge | 95% interval "
             "| Bullish minus bearish | 95% interval |",
             "|---|---|---:|---:|---:|---:|---:|---|---:|---|"]
    for r in table.itertuples():
        lines.append(f"| {r.window} | {r.stance} | {r.dates} | {r.stocks} | {r.mean_return:+.2%} | "
                     f"{r.all_stocks_mean:+.2%} | {r.edge:+.2%} | {r.edge_low:+.2%} to {r.edge_high:+.2%} | "
                     f"{r.bull_minus_bear:+.2%} | {r.spread_low:+.2%} to {r.spread_high:+.2%} |")
    blocks = ", ".join(f"{r.window} {r.block_months}" for r in table[table.stance == "bullish"].itertuples())
    lines += ["", f"Pass rule (set before the run, the technical check's): bullish minus bearish above zero and the "
              f"bullish edge interval above zero. 12-month window: {_word(meta['pass_12m'])}. 36-month window "
              f"(robustness, not used by the vote): {_word(meta['pass_36m'])}.", "",
              "That rule has little power here: with about 90 overlapping month-ends the bullish edge interval is "
              "several points wide on each side, so cheap stocks would have to beat the average by more than that "
              "every year to pass. A fail therefore mostly means 'could not tell'. The vote (decided after review of "
              "this run, not before it) cuts value's weight only on evidence against the call: a bullish-minus-bearish "
              f"interval entirely below zero. 12-month window for the vote: **{meta['verdict_12m']}**.", "",
              "Edge is the average forward return after the call minus the average over all stocks on the same date. "
              f"Intervals are block bootstraps over the test dates, block length in months: {blocks} (the window, "
              "capped at a quarter of the test dates), because neighbouring windows share most of their months. The stocks are those in the extract (a 48-name "
              "backtest universe plus the megacaps), not a random draw, and the ten years held a long stretch in "
              "which expensive growth stocks beat cheap ones. Read a fail as 'did not work in this sample', not as "
              "'value does not work'."]
    return "\n".join(lines) + "\n"


def _years(by_year: dict) -> str:
    return "none" if not by_year else "by year: " + ", ".join(f"{y} {n}" for y, n in by_year.items())


def _word(ok: bool | None) -> str:
    return "no result" if ok is None else "pass" if ok else "fail"


def to_json(table: pd.DataFrame, meta: dict) -> str:
    """The table in the shape agents/conflict-rules/statcheck.py reads for the value analyst."""
    keep = ["window", "forward_months", "stance", "dates", "edge", "edge_low", "edge_high", "bull_minus_bear",
            "spread_low", "spread_high", "block_months"]
    return json.dumps({"agent": "value", "source": "evaluation/results/value_check.md", "prices": meta["prices"],
                       "start": meta["first"], "end": meta["last"], "fetched": meta["extract_date"],
                       "coverage": meta["coverage"],
                       "rows": table[keep].round(6).to_dict("records")}, indent=1) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--wrds", default=str(ROOT / "data" / "wrds"))
    ap.add_argument("--peers", default=str(ROOT / "data" / "peer_groups.json"))
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    wrds = pathlib.Path(args.wrds)
    data = load(wrds)
    groups = json.loads(pathlib.Path(args.peers).read_text())["groups"]
    rows = scan(data, groups)
    table = summarize(rows)
    manifest = json.loads((wrds / "manifest.json").read_text()) if (wrds / "manifest.json").exists() else {}
    w12 = per_date(rows[rows.window == "12m"])
    meta = {"tickers": sorted(rows.ticker.unique()), "stocks": int(rows.ticker.nunique()),
            "extract_date": manifest.get("extract_date", date.today().isoformat()),
            "first": w12.date.min().strftime("%Y-%m-%d"), "last": w12.date.max().strftime("%Y-%m-%d"),
            "prices": "WRDS crspq.dsf_v2 (total return, market value) and comp.fundq / comp.funda",
            "pass_12m": passes(table, "12m"), "pass_36m": passes(table, "36m"),
            "verdict_12m": verdict(table, "12m"), "coverage": coverage(rows)}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "value_check.md").write_text(to_markdown(table, meta))
    (out / "value_check.json").write_text(to_json(table, meta))
    print(to_markdown(table, meta))
    return table


if __name__ == "__main__":
    main()
