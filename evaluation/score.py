"""Score routing, labelled numeric claims, traceability and conflict handling."""
import argparse
import importlib.util
import json
import math
import sys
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


def review(run, label, judgement, checker):
    agents = set(run.get("agents", []))
    expected = set(label["expected_agents"])
    answer = run["answer"]
    trace = checker.check(answer, run["tool_log"], run["run_id"], allow_derived=True)
    numbers = judgement.get("numbers")
    if numbers is None:
        numbers = run.get("numbers")
    numeric = {}
    for name, target in label["numbers"].items():
        value = numbers.get(name) if numbers is not None else None
        numeric[name] = (None if numbers is None else
                         isinstance(value, (int, float)) and not isinstance(value, bool)
                         and math.isclose(value, target["value"], abs_tol=target["abs_tol"], rel_tol=0))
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
        "numbers": numeric, "untraceable": [claim.text for claim in trace.dropped],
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
    conflicts = [row["conflict_pass"] for row in rows if row["conflict_applicable"]]
    summary = {
        "questions": len(rows), "errors": sum(bool(row["error"]) for row in rows),
        "routing_exact": sum(row["routing_exact"] for row in rows),
        "numbers_matched": numeric.count(True), "numbers_scored": len(numeric) - numeric.count(None),
        "numbers_expected": len(numeric),
        "untraceable_claims": sum(len(row["untraceable"]) for row in rows),
        "checkable_claims": sum(row["checkable_claims"] for row in rows),
        "conflicts_passed": conflicts.count(True), "conflicts_scored": len(conflicts) - conflicts.count(None),
        "conflicts_expected": len(conflicts),
    }
    args.output.write_text(json.dumps({"summary": summary, "questions": rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
