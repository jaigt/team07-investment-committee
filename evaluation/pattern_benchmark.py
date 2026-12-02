"""Can the detector name a chart pattern from the price sequence alone? A check on a labelled public dataset.

FinChaPS-1D (Khorani et al., Mendeley Data, DOI 10.17632/h9nb3bdntg.1, CC BY 4.0) holds 271,180 sequences of 200
closing values, each labelled with one of nine classes. We draw an equal random sample from every class (1,200 each
by default, so 10,800 charts) and ask the detector what it sees.

What this does and does not show. The sequences are machine-generated: idealised waves with noise, not real
markets. A good score says the detector recognises textbook shapes; it does not say it works on real charts. Four of
the nine classes (single and triple tops, and their inverses) are shapes the detector has no pattern for, so they
are reported but cannot be scored as correct.

How a sequence is read. The detector looks at the sequence as it grows, the way the live analyst sees a stock each
day (every 10 bars from bar 60 to bar 200), and we collect every pattern it reports. Each sequence is first
rescaled to prices between 100 and 200, because the detector's rules are percentages of price. A sequence is
"recognised" if the right pattern is among those found. Because one chart can hold several patterns (the two lows
of a head and shoulders look like a double bottom), we also pick one answer, the widest pattern found, and score
that as the detector's single call.

    python -m evaluation.pattern_benchmark --csv path/to/FinChaPS-1D.csv
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agents" / "technical"))
sys.path.insert(0, str(ROOT))

import patterns as pt  # noqa: E402
from evaluation import pattern_hit_rate as hr  # noqa: E402

# dataset class -> the detector's pattern name (None: the detector has no such pattern)
CLASSES = {
    "Double": "double_top", "Inverse Double": "double_bottom",
    "Head And Shoulder": "head_and_shoulders", "Inverse Head And Shoulder": "inverse_head_and_shoulders",
    "Single": None, "Inverse Single": None, "Triple": None, "Inverse Triple": None, "Other": None,
}
UNSUPPORTED = ("Single", "Inverse Single", "Triple", "Inverse Triple")
SCORED = {n for n in CLASSES.values() if n}
LENGTH = 200
FIRST_END, END_STEP = 60, 10
PRICE_RANGE = (100.0, 200.0)


def to_prices(y: np.ndarray, low: float = PRICE_RANGE[0], high: float = PRICE_RANGE[1]) -> pd.DataFrame | None:
    """Rescale a sequence to prices between low and high, on business days. None if the sequence is flat."""
    span = float(y.max() - y.min())
    if span <= 0:
        return None
    p = low + (high - low) * (y - y.min()) / span
    return pd.DataFrame({"Close": p}, index=pd.bdate_range("2020-01-01", periods=len(p)))


def detect(prices: pd.DataFrame) -> list[dict]:
    """Every pattern of the four the detector knows, reported at any point as the sequence grows."""
    found = {}
    for end in range(FIRST_END, len(prices) + 1, END_STEP):
        sub = prices.iloc[:end]
        for p in pt.detect_patterns(sub)["patterns"]:
            if p["pattern"] not in SCORED:
                continue
            span = sub.index.get_loc(pd.Timestamp(p["end"])) - sub.index.get_loc(pd.Timestamp(p["start"]))
            key = (p["pattern"], p["start"], p["end"])
            found[key] = {"pattern": p["pattern"], "span": span, "status": p["status"]}
    return list(found.values())


def single_call(found: list[dict]) -> str | None:
    """The detector's one answer: the widest pattern found (a head and shoulders contains its own small double bottom)."""
    return max(found, key=lambda f: f["span"])["pattern"] if found else None


def load(csv: str, per_class: int, seed: int, part: str = "all") -> pd.DataFrame:
    """A random, equal sample from every class. `part` splits each class's sample in half: "train" is the half
    used to tune the detector, "test" the half kept back to score it, "all" both."""
    df = pd.read_csv(csv, dtype={f"Y{i}": "float32" for i in range(1, LENGTH + 1)})
    sample = df.groupby("Class", group_keys=False).sample(n=per_class, random_state=seed).reset_index(drop=True)
    if part == "all":
        return sample
    rank = sample.groupby("Class").cumcount()
    return (sample[rank < per_class // 2] if part == "train" else sample[rank >= per_class // 2]).reset_index(drop=True)


def evaluate(sample: pd.DataFrame, price_range: tuple[float, float] = PRICE_RANGE) -> pd.DataFrame:
    rows = []
    for _, r in sample.iterrows():
        prices = to_prices(r.iloc[:LENGTH].to_numpy(dtype=float), *price_range)
        found = detect(prices) if prices is not None else []
        rows.append({"true_class": r["Class"], "expected": CLASSES[r["Class"]],
                     "found": sorted({f["pattern"] for f in found}), "call": single_call(found)})
    return pd.DataFrame(rows)


def summarize(results: pd.DataFrame) -> pd.DataFrame:
    out = []
    for cls in CLASSES:
        g = results[results.true_class == cls]
        if g.empty:
            continue
        exp = CLASSES[cls]
        row = {"class": cls, "charts": len(g), "any_pattern_found": float((g.found.map(len) > 0).mean())}
        if exp:
            row["recognised"] = float(g.found.map(lambda f: exp in f).mean())
            row["single_call_correct"] = float((g.call == exp).mean())
        out.append(row)
    return pd.DataFrame(out)


def confusion(results: pd.DataFrame) -> pd.DataFrame:
    """Rows: true class. Columns: the detector's single call (or none)."""
    calls = results.call.fillna("none")
    return pd.crosstab(results.true_class, calls).reindex(index=list(CLASSES), fill_value=0)


def call_precision(results: pd.DataFrame) -> dict[str, tuple[int, int]]:
    """For each pattern the detector names as its single call: (charts truly of that class, charts it named so)."""
    out = {}
    for name in sorted(SCORED):
        named = results[results.call == name]
        right = int((named.expected == name).sum())
        out[name] = (right, len(named))
    return out


def sensitivity_table(runs: dict[float, pd.DataFrame]) -> list[str]:
    """How the scores move when the same sequences are rescaled to a narrower or wider price range."""
    lines = ["", "## Does the price scaling change the answer?", "",
             "The detector's rules are percentages of price, so the same sequence looks like a bigger or smaller move "
             "depending on the price range it is rescaled to. Prices run from 100 up to the number shown. A range of "
             "130 means the whole 200-bar sequence moves about 30%; 400 means 300%.", "",
             "| Class | " + " | ".join(f"Recognised / single call correct, 100 to {h:g}" for h in runs) + " |",
             "|---|" + "---:|" * len(runs)]
    for cls, name in CLASSES.items():
        if name:
            cells = []
            for res in runs.values():
                g = res[res.true_class == cls]
                cells.append(f"{g.found.map(lambda f: name in f).mean():.0%} / {(g.call == name).mean():.0%}")
            lines.append(f"| {cls} | " + " | ".join(cells) + " |")
    return lines


def to_markdown(results: pd.DataFrame, meta: dict, runs: dict[float, pd.DataFrame] | None = None) -> str:
    s = summarize(results)
    lines = ["# Can the detector name the pattern from the chart alone? (FinChaPS-1D benchmark)", "",
             f"{len(results):,} charts, {meta['per_class']:,} drawn at random (seed {meta['seed']}) from each of the nine "
             f"classes of FinChaPS-1D (Khorani et al., CC BY 4.0, DOI 10.17632/h9nb3bdntg.1). Run {meta['run']}, "
             f"prices rescaled to {meta['low']:.0f} to {meta['high']:.0f}. **The charts are machine-generated, idealised "
             "waves with noise. This tests recognition of textbook shapes, not of real market charts.**", "",
             *(["The detector's settings were tuned on one half of the sample. **These scores are from the other half, "
                "which tuning never saw.**", ""] if meta.get("part") == "test" else []),
             "## Charts of a shape the detector knows", "",
             "| Class | Detector's pattern | Charts | Recognised (right pattern among those found) | Single call correct | Anything found |",
             "|---|---|---:|---:|---:|---:|"]
    for _, r in s.iterrows():
        if CLASSES[r["class"]]:
            lines.append(f"| {r['class']} | {CLASSES[r['class']]} | {r['charts']:,} | {r['recognised']:.1%} | "
                         f"{r['single_call_correct']:.1%} | {r['any_pattern_found']:.1%} |")
    lines += ["", "## Charts of a shape the detector has no pattern for", "",
              "| Class | Charts | Detector reported some pattern anyway |", "|---|---:|---:|"]
    for _, r in s.iterrows():
        if r["class"] in UNSUPPORTED:
            lines.append(f"| {r['class']} | {r['charts']:,} | {r['any_pattern_found']:.1%} |")
    other = s[s["class"] == "Other"].iloc[0]
    lines += ["", "## Charts with no pattern", "",
              f"False alarms: the detector reported one of its four patterns on {other['any_pattern_found']:.1%} of "
              f"{int(other['charts']):,} \"Other\" charts.", "", "## What the detector called each chart (single call)", ""]
    conf = confusion(results)
    cols = [c for c in ["double_top", "double_bottom", "head_and_shoulders", "inverse_head_and_shoulders", "none"] if c in conf]
    lines += ["| True class | " + " | ".join(cols) + " |", "|---|" + "---:|" * len(cols)]
    for cls, row in conf.iterrows():
        lines.append(f"| {cls} | " + " | ".join(f"{int(row.get(c, 0)):,}" for c in cols) + " |")
    lines += ["", "## When it names a pattern, how often is it right?", "", "| Pattern named | Times named | Of which the chart really was that class |",
              "|---|---:|---:|"]
    for name, (right, named) in call_precision(results).items():
        lines.append(f"| {name} | {named:,} | {right / named:.1%} |" if named else f"| {name} | 0 | n/a |")
    if runs:
        lines += sensitivity_table(runs)
    lines += ["", "Limits: synthetic data; one scaling choice (the detector's rules are percentages of price, so the "
              "rescaling matters); single call = the widest pattern found; four of nine classes are outside the "
              "detector's repertoire by design."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> pd.DataFrame:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--csv", required=True, help="FinChaPS-1D.csv")
    ap.add_argument("--per-class", type=int, default=1200)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--part", choices=["all", "train", "test"], default="all",
                    help="train = the half used to tune the detector; test = the half kept back for scoring")
    ap.add_argument("--low", type=float, default=PRICE_RANGE[0])
    ap.add_argument("--high", type=float, default=PRICE_RANGE[1])
    ap.add_argument("--also-high", type=float, nargs="*", default=[130.0, 400.0],
                    help="re-run the same charts rescaled to 100 up to each of these, to show the effect of the scaling")
    ap.add_argument("--out", default=str(ROOT / "evaluation" / "results"))
    args = ap.parse_args(argv)

    sample = load(args.csv, args.per_class, args.seed, args.part)
    results = evaluate(sample, (args.low, args.high))
    runs = {args.high: results} | {h: evaluate(sample, (args.low, h)) for h in args.also_high}
    runs = dict(sorted(runs.items()))
    meta = {"per_class": args.per_class // 2 if args.part != "all" else args.per_class, "part": args.part, "seed": args.seed, "low": args.low, "high": args.high,
            "run": date.today().isoformat()}
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    md = to_markdown(results, meta, runs)
    (out / "pattern_benchmark.md").write_text(md)
    print(md)
    return summarize(results)


if __name__ == "__main__":
    main()
