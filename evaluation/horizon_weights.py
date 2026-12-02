"""Should the analyst weigh momentum and mean reversion differently for each horizon? A walk-forward test.

For each horizon (short = next month, medium = next quarter, long = next year, as in signal_check.py) this fits
excess forward return = a + b_mom * momentum + b_rev * reversal by walk-forward regression (strategy/horizon.py):
expanding training window, an embargo of at least 63 trading days and never shorter than the forward window, then a
quarter of test dates, repeated. Out of sample it reports the rank correlation across stocks between the fitted
score and what the stocks did next, with a block-bootstrap interval, next to momentum alone and reversal alone.

It also checks the statistics the fit leans on: Newey-West (Driscoll-Kraay) standard errors for the overlapping
forward windows, an ADF stationarity test on the two features, variance inflation factors for multicollinearity
(the two scores, and the eight sub-signals behind them), and the usual OLS residual checks.

The adoption rule is written in strategy/horizon.py (ADOPTION_RULE). The pooled fit decides; the segment fits are
evidence only. Writes evaluation/results/horizon_weights.md and data/strategy_weights.json, which the live technical
analyst reads.

    python -m evaluation.horizon_weights
    python -m evaluation.horizon_weights --source wrds
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from strategy import horizon as hz  # noqa: E402
from strategy.data import load_panel  # noqa: E402
from strategy.universe import SEGMENTS, load_universe, membership  # noqa: E402


def evaluate(samples, sets: dict[str, list[str]]) -> dict:
    """{set name: {horizon: walk-forward evidence + full-sample fit}}."""
    out = {}
    for name, tickers in sets.items():
        df = samples[samples.ticker.isin(tickers)]
        out[name] = {h: {**hz.walk_forward(df, h), "full_sample": hz.full_fit(df, h)} for h in hz.FORWARD}
    return out


def diagnostics(samples) -> dict:
    return {"adf": hz.adf_share(samples), "vif_scores": hz.vifs(samples, hz.FEATURES),
            "vif_sub_signals": hz.vifs(samples, hz.PARTS),
            "feature_corr": float(samples["momentum"].corr(samples["reversion"]))}


def weights_file(ev: dict, diag: dict, meta: dict) -> dict:
    horizons = {}
    for h, e in ev["pooled"].items():
        w = e["full_sample"]["weights"]
        ok, why = hz.adopt(e, w)
        horizons[h] = {"adopted": ok, "reason": why, "weights": {k: round(v, 4) for k, v in w.items()},
                       "forward_days": e["forward_days"], "embargo_days": e["embargo_days"],
                       "shortest_gap_days": e.get("shortest_gap_days"),
                       "out_of_sample": {k: e[k] for k in ("fitted", "momentum_only", "reversal_only") if k in e},
                       "windows": e["windows"], "test_dates": e.get("test_dates", 0),
                       "coef": e["full_sample"]["coef"], "hac_t": e["full_sample"]["hac_t"]}
    return {"as_of": meta["fetched"], "source": meta["source"], "prices": f"{meta['start']} to {meta['end']}",
            "tickers": meta["tickers"], "target": "forward return minus the same-day mean of the stocks in the set",
            "adoption_rule": hz.ADOPTION_RULE,
            "live_default": "horizons not adopted keep the analyst's momentum-only weights (1, 0)",
            "horizons": horizons,
            "segments": {s: {h: {"out_of_sample": {k: e[k] for k in ("fitted", "momentum_only", "reversal_only")
                                                   if k in e},
                                 "weights": e["full_sample"]["weights"], "hac_t": e["full_sample"]["hac_t"]}
                             for h, e in ev[s].items()} for s in SEGMENTS if s in ev},
            "diagnostics": diag}


def _ci(d: dict | None) -> str:
    if not d or math.isnan(d["rank_corr"]):
        return "n/a"
    return f"{d['rank_corr']:+.3f} ({d['ci'][0]:+.3f} to {d['ci'][1]:+.3f})"


def to_markdown(ev: dict, diag: dict, wf: dict, meta: dict) -> str:
    L = ["# Horizon weights: should momentum and mean reversion be weighed by the user's horizon?", "",
         f"Tickers ({len(meta['tickers'])}): {', '.join(meta['tickers'])}. Prices: {meta['source']}, {meta['start']} "
         f"to {meta['end']}, fetched {meta['fetched']}. A sample every {hz.STEP} trading days for each stock with a "
         "year of history; features are the live analyst's momentum and reversal scores from closes up to that day.", "",
         "Target: the stock's forward return over the horizon minus the same-day average of the stocks in the set, so "
         "the fit asks which stocks beat the rest, not whether the market rose. Walk-forward: training starts with "
         f"{hz.TRAIN_MIN} trading days of samples and grows; an embargo of at least {hz.MIN_EMBARGO} trading days and "
         "never shorter than the forward window separates the last training day from the first test day, so no "
         f"training label overlaps a test day; each test window is {hz.TEST_LEN} trading days. Out-of-sample score: "
         "on each test date, the rank correlation across stocks between the score and the excess return, averaged "
         "over test dates; the 95% interval is a circular block bootstrap over test dates with blocks as long as the "
         "forward window.", "",
         "## Pooled universe: out of sample", "",
         "| Horizon | Forward days | Embargo days | Shortest train-test gap | Windows | Test dates | Fitted score "
         "| Momentum alone (live today) | Reversal alone | Windows with momentum coef > 0 | Adopted? |",
         "|---|---:|---:|---:|---:|---:|---|---|---|---:|---|"]
    for h, e in ev["pooled"].items():
        L.append(f"| {h} | {e['forward_days']} | {e['embargo_days']} | {e.get('shortest_gap_days')} | {e['windows']} | "
                 f"{e.get('test_dates', 0)} | "
                 f"{_ci(e.get('fitted'))} | {_ci(e.get('momentum_only'))} | {_ci(e.get('reversal_only'))} | "
                 f"{e.get('share_windows_momentum_positive', math.nan):.0%} | "
                 f"{'yes' if wf['horizons'][h]['adopted'] else 'no'} |")
    L += ["", "Test dates run from " + ", ".join(f"{h}: {e.get('test_start')} to {e.get('test_end')}"
                                                for h, e in ev["pooled"].items()) + ".", "",
          "## Pooled universe: full-sample fit", "",
          "Coefficients are per unit of score (each score runs from -1 to 1) in forward excess return. t-statistics: "
          "naive OLS, and Driscoll-Kraay (Newey-West on the per-date sums, lags = forward window / sample step), which "
          "allows for overlapping windows and for stocks moving together.", "",
          "| Horizon | Rows | Momentum coef | t naive | t HAC | Reversal coef | t naive | t HAC | Weights (momentum, reversal) "
          "| Durbin-Watson (mean per stock) | Breusch-Pagan p | Residual excess kurtosis |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|"]
    for h, e in ev["pooled"].items():
        f, c = e["full_sample"], e["full_sample"]["ols_checks"]
        L.append(f"| {h} | {f['rows']} | {f['coef']['momentum']:+.4f} | {f['naive_t']['momentum']:+.2f} | "
                 f"{f['hac_t']['momentum']:+.2f} | {f['coef']['reversion']:+.4f} | {f['naive_t']['reversion']:+.2f} | "
                 f"{f['hac_t']['reversion']:+.2f} | ({f['weights']['momentum']:+.2f}, {f['weights']['reversion']:+.2f}) | "
                 f"{c['durbin_watson_mean']:.2f} | {c['breusch_pagan_p']:.3f} | {c['excess_kurtosis']:.1f} |")
    L += ["", "## By cap segment (evidence only; the pooled fit decides)", "",
          "| Segment | Horizon | Fitted score, out of sample | Momentum alone | Reversal alone | Full-sample weights "
          "(momentum, reversal) | t HAC (momentum, reversal) |", "|---|---|---|---|---|---|---|"]
    for s in SEGMENTS:
        for h, e in ev[s].items():
            f = e["full_sample"]
            L.append(f"| {s} | {h} | {_ci(e.get('fitted'))} | {_ci(e.get('momentum_only'))} | "
                     f"{_ci(e.get('reversal_only'))} | ({f['weights']['momentum']:+.2f}, {f['weights']['reversion']:+.2f}) "
                     f"| ({f['hac_t']['momentum']:+.2f}, {f['hac_t']['reversion']:+.2f}) |")
    adf, vs, vp = diag["adf"], diag["vif_scores"], diag["vif_sub_signals"]
    L += ["", "## Statistics checks", "",
          "Stationarity (augmented Dickey-Fuller, per stock, on the sampled feature series; 5% level): "
          + "; ".join(f"{k}: unit root rejected for {v['share_stationary']:.0%} of {v['stocks']} stocks, median p "
                      f"{v['median_p']:.3f}" for k, v in adf.items()) + ".", "",
          f"Multicollinearity: correlation between the two scores {diag['feature_corr']:+.2f}; VIF "
          + ", ".join(f"{k} {v:.2f}" for k, v in vs.items()) + ". Sub-signal VIFs: "
          + ", ".join(f"{k} {v:.1f}" for k, v in vp.items()) + ".", "",
          "## Decision", "", hz.ADOPTION_RULE, ""]
    for h, w in wf["horizons"].items():
        L.append(f"- {h}: {'adopted' if w['adopted'] else 'not adopted'}, {w['reason']}. "
                 + (f"The analyst uses ({w['weights']['momentum']:+.2f}, {w['weights']['reversion']:+.2f})."
                    if w["adopted"] else "The analyst keeps momentum alone (1, 0)."))
    L += ["", "## Caveats", "",
          "- Overlap: a year-long forward window spans about fifty samples, so the long horizon has only a handful of "
          "independent observations out of sample; its interval is wide for that reason.",
          "- The universe is today's stocks chosen by today's cap and volume (see strategy/universe.py): survivorship "
          "and look-ahead bias. The target is relative to the same stocks, which removes the market's direction but "
          "not the selection.",
          "- A significant full-sample t-statistic is not evidence the fit works going forward; only the out-of-sample "
          "row is. The coefficients change sign between windows when the relation is unstable, which is the "
          "non-stationarity that matters here, more than whether each feature series has a unit root.",
          "- Momentum sub-signals overlap (trend, 6-month return, 12-1 month return and nearness to the high move "
          "together), which is why the analyst fits two summary scores and not eight sub-signals."]
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", choices=["yahoo", "wrds"], default="yahoo")
    ap.add_argument("--period", default="10y", help="Yahoo history to load")
    ap.add_argument("--universe", default=str(ROOT / "data" / "universe.json"))
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    ap.add_argument("--weights", default=str(ROOT / "data" / "strategy_weights.json"))
    args = ap.parse_args(argv)

    u = load_universe(args.universe)
    members = membership(u)
    panel = load_panel(list(members), args.source, args.period)
    tickers = [t for t in members if t in panel.close.columns]
    samples = hz.build_samples(panel.close[tickers])
    sets = {"pooled": tickers, **{s: [t for t in tickers if members[t] == s] for s in SEGMENTS}}
    ev = evaluate(samples, sets)
    diag = diagnostics(samples)
    meta = {"tickers": tickers, "source": panel.source, "start": panel.close.index[0].strftime("%Y-%m-%d"),
            "end": panel.close.index[-1].strftime("%Y-%m-%d"), "fetched": date.today().isoformat()}
    wf = weights_file(ev, diag, meta)
    md = to_markdown(ev, diag, wf, meta)
    dest = pathlib.Path(args.out)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "horizon_weights.md").write_text(md)
    pathlib.Path(args.weights).write_text(json.dumps(wf, indent=2, allow_nan=False) + "\n")
    print(md)
    return wf


if __name__ == "__main__":
    main()
