"""Put the scored runs side by side and count key numbers stated in each answer's text.

A key number counts as stated when the answer prints a number within the key's tolerance, or
within the rounding of the digits printed when that rounding is at most 1% of the value.
Fractions are also read as percentages (and as basis points when the answer uses them), and signs are ignored. It reads text only, so a
number can match by coincidence in a long answer; it is not a reviewer's transcription.

    python -m evaluation.compare <key.json> [runs directory]

Reads every <system>.jsonl in the directory that has a <system>_scores.json beside it.
"""
import json
import re
import sys
from pathlib import Path

E = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("data/cache/evaluation")
KEY = json.loads(Path(sys.argv[1]).read_text())["labels"]
SYSTEMS = sorted(p.name[:-len("_scores.json")] for p in E.glob("*_scores.json"))
SCALE = {"trillion": 1e12, "billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "thousand": 1e3,
         "k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}
NUM = re.compile(r"(?<![\w.])[-+−]?\$?(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|bn|mn|[kmbt]\b)?", re.I)


def stated(text):
    """Every number in the text as (value, half a unit of its printed precision)."""
    out = []
    for m in NUM.finditer(text):
        raw = m.group(1).replace(",", "")
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        scale = SCALE.get((m.group(2) or "").lower(), 1)
        out.append((float(raw) * scale, 0.5 * 10 ** -decimals * scale))
    return out


def found(target, numbers, basis_points=False):
    value, tol = abs(target["value"]), target["abs_tol"]
    forms = [(value * 100, tol * 100), (value, tol)] if target["unit"] == "fraction" else [(value, tol)]
    if basis_points and target["unit"] == "fraction":
        forms.append((value * 1e4, tol * 1e4))
    return any(abs(shown - want) <= max(t, min(half, 0.01 * want)) + 1e-9
               for want, t in forms for shown, half in numbers)


def main():
    table = {}
    for name in SYSTEMS:
        runs = {r["id"]: r for r in map(json.loads, (E / f"{name}.jsonl").read_text().splitlines())}
        score = json.loads((E / f"{name}_scores.json").read_text())
        per_q = {}
        hit = total = 0
        for qid, label in KEY.items():
            numbers = stated(runs[qid]["answer"])
            flags = {n: found(t, numbers, "basis point" in runs[qid]["answer"]) for n, t in label["numbers"].items()}
            per_q[qid] = flags
            hit += sum(flags.values())
            total += len(flags)
        table[name] = {"summary": score["summary"], "numbers_found": hit, "numbers_total": total,
                       "per_question": per_q,
                       "all_found": sum(1 for f in per_q.values() if f and all(f.values())),
                       "with_numbers": sum(1 for f in per_q.values() if f),
                       "words": sum(len(r["answer"].split()) for r in runs.values()) / len(runs),
                       "empty": sum(not r["answer"].strip() for r in runs.values()),
                       "model": next((r.get("model") for r in runs.values() if r.get("model")), None)}
    (E / "comparison.json").write_text(json.dumps(table, indent=1))
    for name, t in table.items():
        s = t["summary"]
        print(f"{name:16} errors={s['errors']} routing={s['routing_exact']}/60 "
              f"numbers={t['numbers_found']}/{t['numbers_total']} scorer={s['numbers_matched']} q_all={t['all_found']}/{t['with_numbers']} "
              f"untraceable={s['untraceable_claims']}/{s['checkable_claims']} "
              f"conflicts={s['conflicts_passed']}/{s['conflicts_scored']} words={t['words']:.0f} empty={t['empty']} model={t['model']}")


if __name__ == "__main__":
    sys.exit(main())
