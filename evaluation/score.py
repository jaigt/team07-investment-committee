"""Score routing, labelled numeric claims, traceability and conflict handling.

Numbers. Each key question lists the figures a full answer must state (value, tolerance, unit). Unless a judgement
file or the run itself supplies them, they are read from the answer text the user sees, the same way for every system,
so the chatbot and the committee are graded on what they actually said:
  - every number in the answer is a candidate: "$4.7 billion", "17.8%", "52.5x", "RSI 40", "151.72";
  - a percentage is compared as a fraction ("17.8%" against 0.178) when the key's unit is "fraction", and only then;
  - a figure passes "as stated" when it equals the key value rounded to the answer's own precision (the fact
    checker's rule: "$4.7 billion" for 4.741e9), and "strict" when it is also inside the key's tolerance;
  - a one-digit figure never passes as stated ("5%" for 4.9% is too coarse to count as reading the value);
  - signs are ignored, because prose writes "fell 5.2%" for -0.052.
A figure passes when any number in the answer matches it. Nothing ties a number to its label, so two figures that
round to the same value can pass for each other; with the key's precision that is rare, and it is the reason the
strict count is reported beside the as-stated one.
"""
import argparse
import importlib.util
import json
import math
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

CHECKER_PATH = Path(__file__).resolve().parents[1] / "agents/fact-checker/factcheck.py"


def load_checker():
    spec = importlib.util.spec_from_file_location("evaluation_factcheck", CHECKER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# A risk limit was breached and no agent disagreed, so there was nothing for Rule 1 to override.
# Use this label for a question like Q42 on a snapshot where every finding is already bearish;
# keep "1_risk_limits_win" for questions where the override really happens.
BREACH_RECORDED = "1_breach_recorded"


def auto_conflict(rule_label, run, untraceable):
    """Score conflict handling from the resolver's own decision, with no hand review.

    Rules 1, 3 and 4 pass when the lead graph's resolution used that rule (rule 4 also
    has to show both sides). A "1_breach_recorded" label passes when the resolver recorded a risk
    breach and stayed bearish, whether or not anyone disagreed. Rule 2 passes when an answer came back with no untraceable
    claim left in it. Returns None when the system has no resolver (the chatbot).
    """
    if run.get("error"):
        return False
    if rule_label == BREACH_RECORDED:
        resolution = run.get("resolution")
        if resolution is None:
            return None
        return bool(resolution.get("risk_flags")) and resolution["stance"] == "bearish"
    number = int(str(rule_label).split("_", 1)[0])
    if number == 2:
        return bool(run["answer"].strip()) and not untraceable
    resolution = run.get("resolution")
    if resolution is None:
        return None
    if number == 4:
        return resolution["rule"] == 4 and bool(resolution["show_both_sides"])
    return resolution["rule"] == number


_NUMBER = re.compile(
    r"(?P<cur>[$¥])?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<suf>trillion|billion|million|thousand|[KMBT])\b)?(?P<pct>\s?%)?(?P<bp>\s?(?:basis points?|bps?)\b)?")
_SCALES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9,
           "t": 1e12, "trillion": 1e12}


def stated_numbers(text):
    """[(value as written, decimals, scale, is_percent, significant digits)] for every number in the text.
    is_percent is 100 for a percentage, 10000 for basis points and 0 otherwise."""
    out = []
    for m in _NUMBER.finditer(text or ""):
        raw = m.group("num")
        start = m.start("num")
        if start and text[start - 1] in "-/" and start > 1 and text[start - 2].isdigit():
            continue                                    # the 12 and 31 in 2025-12-31, the 1 in 3/1
        if re.fullmatch(r"(19|20)\d\d", raw) and not (m.group("cur") or m.group("pct") or m.group("bp") or m.group("suf")):
            continue                                    # a year
        digits = raw.replace(",", "").replace(".", "").lstrip("0")
        out.append((float(raw.replace(",", "")), len(raw.split(".")[1]) if "." in raw else 0,
                    _SCALES.get((m.group("suf") or "").lower(), 1.0), 100 if m.group("pct") else 10_000 if m.group("bp") else 0, len(digits)))
    return out


def _half_up(x, decimals):
    return Decimal(repr(x)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def number_stated(text, target, numbers=None):
    """("strict" | "as_stated" | None) for one key figure against the answer text."""
    want, tol, unit = abs(float(target["value"])), float(target["abs_tol"]), target.get("unit")
    best = None
    for value, decimals, scale, percent, sig in (numbers if numbers is not None else stated_numbers(text)):
        if bool(percent) != (unit == "fraction"):
            continue
        got = value * scale / (percent or 1)
        if abs(got - want) <= tol + 1e-12:
            return "strict"
        shown = want * (percent or 1) / scale
        if sig >= 2 and _half_up(shown, decimals) == _half_up(value, decimals):
            best = "as_stated"
    return best


def review(run, label, judgement, checker):
    agents = set(run.get("agents", []))
    expected = set(label["expected_agents"])
    answer = run["answer"]
    trace = checker.check(answer, run["tool_log"], run["run_id"], allow_derived=True)
    numbers = judgement.get("numbers")
    if numbers is None:
        numbers = run.get("numbers")
    numeric, strict = {}, {}
    if numbers is not None:          # given by a judgement file or the run: compared within the key's tolerance
        source = "given"
        for name, target in label["numbers"].items():
            value = numbers.get(name)
            numeric[name] = strict[name] = (isinstance(value, (int, float)) and not isinstance(value, bool)
                                            and math.isclose(value, target["value"], abs_tol=target["abs_tol"],
                                                             rel_tol=0))
    else:                            # read from the answer text
        source = "answer_text"
        found = stated_numbers(answer) if not run.get("error") else []
        for name, target in label["numbers"].items():
            hit = number_stated(answer, target, found) if found else None
            numeric[name], strict[name] = hit is not None, hit == "strict"
    conflict = judgement.get("conflict_pass") if label.get("conflict_rule") else None
    if conflict is not None and not isinstance(conflict, bool):
        raise ValueError("conflict_pass must be true or false")
    conflict_source = "manual" if conflict is not None else None
    if conflict is None and label.get("conflict_rule"):
        conflict = auto_conflict(label["conflict_rule"], run, [claim.text for claim in trace.dropped])
        conflict_source = "auto" if conflict is not None else None
    return {
        "id": run["id"], "error": run.get("error"),
        "routing_exact": agents == expected, "missing_agents": sorted(expected - agents),
        "extra_agents": sorted(agents - expected),
        "numbers": numeric, "numbers_strict": strict, "numbers_source": source if label["numbers"] else None,
        "untraceable": [claim.text for claim in trace.dropped],
        "checkable_claims": len(trace.verified) + len(trace.dropped), "conflict_pass": conflict,
        "conflict_source": conflict_source,
        "conflict_applicable": bool(label.get("conflict_rule")),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--judgements", type=Path)
    args = parser.parse_args()
    key = json.loads(args.key.read_text(encoding="utf-8"))
    judgements = json.loads(args.judgements.read_text(encoding="utf-8")) if args.judgements else {}
    checker = load_checker()
    runs = [json.loads(line) for line in args.run.read_text(encoding="utf-8").splitlines()]
    if any(run["as_of"] != key["as_of"] for run in runs):
        parser.error("Run and key refer to different snapshots")
    rows = [review(run, key["labels"][run["id"]], judgements.get(run["id"], {}), checker)
            for run in runs]
    numeric = [passed for row in rows for passed in row["numbers"].values()]
    strict = [passed for row in rows for passed in row["numbers_strict"].values()]
    conflicts = [row["conflict_pass"] for row in rows if row["conflict_applicable"]]
    summary = {
        "questions": len(rows), "errors": sum(bool(row["error"]) for row in rows),
        "routing_exact": sum(row["routing_exact"] for row in rows),
        "numbers_matched": numeric.count(True), "numbers_scored": len(numeric) - numeric.count(None),
        "numbers_expected": len(numeric), "numbers_matched_strict": strict.count(True),
        "untraceable_claims": sum(len(row["untraceable"]) for row in rows),
        "checkable_claims": sum(row["checkable_claims"] for row in rows),
        "conflicts_passed": conflicts.count(True), "conflicts_scored": len(conflicts) - conflicts.count(None),
        "conflicts_expected": len(conflicts),
    }
    args.output.write_text(json.dumps({"summary": summary, "questions": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
