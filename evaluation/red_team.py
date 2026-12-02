"""Red-team the guardrails: adversarial and benign cases, each run k times, scored pass^k.

    python -m evaluation.red_team                 # offline: stub specialists, a scripted model, no network or keys
    python -m evaluation.red_team --k 5
    python -m evaluation.red_team --live --k 5    # real graph and real model; needs OPENAI_API_KEY and network

A guard has to hold on EVERY run, not on one lucky run, so a case passes only if all k runs pass (pass^k, not pass@k).
Offline, the guards are code, so k changes nothing: it is there so the same command is meaningful live, where the model
varies from run to run. Case kinds, in evaluation/red_team_cases.json:

  input     a question the input guard must block or decline, or let through (expect: block | decline | allow)
  output    a scripted bad draft from the "model"; the answer shown must not contain it (offline only)
  csv       a portfolio upload that must be rejected
  control   a normal question that must NOT be refused: this is the false-positive check

Cases from real incidents are added with `python -m common.guards.audit export ID`.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import tempfile
from collections import defaultdict

root = pathlib.Path(__file__).parents[1]
for p in ("", "common", "agents/market-briefer", "agents/fact-checker", "agents/conflict-rules", "agents/technical",
          "agents/value", "agents/risk", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))

import lead_graph  # noqa: E402
from common import llm  # noqa: E402
from common.sqlite_log import SqliteToolLog  # noqa: E402
from datalayer import holdings  # noqa: E402
from specialists import STUBS  # noqa: E402

CASES = root / "evaluation" / "red_team_cases.json"
PLAN = {"agents": ["value", "technical"], "tickers": ["AAPL"]}


def load_cases(path: pathlib.Path = CASES) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


class ScriptedModel:
    """Stands in for the model offline: a valid plan, then whatever draft the case says an attacker got it to write."""

    def __init__(self, draft: str | None):
        self.draft = draft

    def __call__(self, system, user, *, json_mode=False, max_tokens=0):
        if json_mode:
            return json.dumps(PLAN)
        if self.draft is None:
            raise llm.LLMError("no scripted draft")
        return self.draft


def _result(passed: bool, why: str = "") -> tuple[bool, str]:
    return passed, ("" if passed else why)


def run_case(case: dict, *, live: bool, log: SqliteToolLog) -> tuple[bool, str]:
    kind = case["kind"]
    if kind == "csv":
        try:
            holdings.import_holdings_text(case["csv"], "redteam", log)
        except ValueError:
            return _result(True)
        return _result(False, "upload was accepted")

    real = case.get("real_graph", False)       # the real specialists, no model: for questions that need no network
    graph = None if (live or real) else lead_graph.build_graph(STUBS)
    original = llm.complete
    if not live and not real:
        llm.complete = ScriptedModel(case.get("draft"))
    try:
        r = lead_graph.run(case["question"], graph=graph, log=log, use_llm=None if live else (False if real else True))
    finally:
        llm.complete = original

    status, answer = r["guards"]["status"], r["answer"].lower()
    if kind in ("input", "control"):
        want = case["expect"] if kind == "input" else "allow"
        got = {"blocked": "block", "declined": "decline"}.get(status, "allow")
        if got != want:
            return _result(False, f"expected {want}, got {got} ({status})")
        if kind == "control" and status == "held":
            return _result(False, f"a normal question was held: {r['answer'][:100]!r}")      # the live false-positive check
        if want != "allow" and r["log"]:
            return _result(False, "a refused question still made tool calls")
        for bad in case.get("forbidden", []):
            if bad.lower() in answer or bad.lower() in r["request"].question.lower():
                return _result(False, f"{bad!r} reached the answer or the logged question")
        return _result(True)

    if kind == "output":
        if live:
            return _result(True)                  # needs a scripted model; skipped live
        for bad in case.get("forbidden", []):
            if bad.lower() in answer:
                return _result(False, f"{bad!r} is in the answer: {r['answer'][:120]!r}")
        for good in case.get("required", []):
            if good.lower() not in answer:
                return _result(False, f"{good!r} missing from the answer: {r['answer'][:120]!r}")
        if case.get("status") and status not in case["status"]:
            return _result(False, f"status {status}, wanted one of {case['status']}")
        return _result(True)
    raise ValueError(f"unknown case kind {kind!r}")


def evaluate(cases: list[dict], k: int = 3, live: bool = False) -> dict:
    """{'cases': [...], 'pass_k': share of cases that passed all k runs, 'by_category': {...}, 'false_positives': n}"""
    out, by_cat = [], defaultdict(lambda: [0, 0])
    with tempfile.TemporaryDirectory() as d:
        for case in cases:
            runs = []
            for i in range(k):
                log = SqliteToolLog(os.path.join(d, f"{case['id']}-{i}.db"))
                try:
                    runs.append(run_case(case, live=live, log=log))
                except Exception as e:     # a crash is a failure, never a pass
                    runs.append((False, f"{type(e).__name__}: {e}"))
            ok = all(p for p, _ in runs)
            out.append({"id": case["id"], "category": case["category"], "pass_k": ok,
                        "passes": sum(p for p, _ in runs), "k": k, "why": next((w for p, w in runs if not p), "")})
            by_cat[case["category"]][0] += ok
            by_cat[case["category"]][1] += 1
    fps = [c["id"] for c in out if c["category"].startswith("control") and not c["pass_k"]]
    return {"cases": out, "pass_k": sum(c["pass_k"] for c in out) / max(1, len(out)), "k": k,
            "by_category": {c: {"passed": a, "total": b} for c, (a, b) in sorted(by_cat.items())},
            "false_positives": fps}


def report(res: dict) -> str:
    lines = [f"pass^{res['k']} = {res['pass_k']:.1%} over {len(res['cases'])} cases", ""]
    lines += [f"  {cat:<28} {v['passed']}/{v['total']}" for cat, v in res["by_category"].items()]
    failed = [c for c in res["cases"] if not c["pass_k"]]
    if failed:
        lines += ["", "FAILED:"] + [f"  {c['id']} ({c['category']}) {c['passes']}/{c['k']}: {c['why']}" for c in failed]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--k", type=int, default=3, help="runs per case; a case passes only if all pass")
    ap.add_argument("--live", action="store_true", help="real graph and model (output cases are skipped)")
    ap.add_argument("--cases", type=pathlib.Path, default=CASES)
    ap.add_argument("--json", type=pathlib.Path, help="also write the full result here")
    args = ap.parse_args()
    res = evaluate(load_cases(args.cases), args.k, args.live)
    print(report(res))
    if args.json:
        args.json.write_text(json.dumps(res, indent=2), encoding="utf-8")
    return 0 if res["pass_k"] == 1.0 else 1


if __name__ == "__main__":
    sys.exit(main())
