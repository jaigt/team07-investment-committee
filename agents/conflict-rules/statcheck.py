"""The statistical check inside the conflict vote. It is part of the resolver and always runs: there is no setting for it.

    resolve(findings, horizon, stat_check=False)   # only for tests and for measuring the vote without it

Rishit's suggestion: before voting, test whether each agent's signal has beaten chance, and give less weight to one
that has not. Two agents have such a test; the risk agent does not, because it is a limit check and not a forecast
(rule 1 already lets it win).
  - technical: evaluation/signal_check.py replays its call day by day and looks at the next month, quarter and year.
  - value: evaluation/value_check.py replays its cheap-or-expensive call month by month on WRDS and looks at the
    next year. Value is a slow signal, so it is judged on 12 months, at the medium and long horizons. At the short
    horizon it has no test and keeps its weight: a one-month question is not what it is built to answer.

An agent's call at a horizon passes when it points the right way twice over:
  - its bullish calls were followed by a better return than its bearish calls (bullish minus bearish above zero), and
  - its bullish calls beat the average with a 95% interval entirely above zero.
Otherwise that agent's weight at that horizon is multiplied by FACTOR (0.5). Without a horizon there is no evidence to
pick, so nothing is changed. Pure: reads two JSON files, no data pull, no LLM.
"""
from __future__ import annotations

import json
import pathlib

RESULTS = pathlib.Path(__file__).resolve().parents[2] / "evaluation" / "results"
EVIDENCE = RESULTS / "signal_check.json"             # technical
VALUE_EVIDENCE = RESULTS / "value_check.json"        # value
VALUE_WINDOW = {"medium": "12m", "long": "12m"}       # the forward window that judges value at each horizon
FACTOR = 0.5


def enabled(flag: bool | None = None) -> bool:
    """Always on. The argument exists so the rule tests and the before-and-after measurement can leave it out."""
    return True if flag is None else bool(flag)


def load(path: pathlib.Path | str = EVIDENCE) -> dict:
    """The saved signal-check table, or {} when missing or unreadable."""
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def technical_passes(horizon: str, evidence: dict) -> tuple[bool | None, str]:
    """(True or False, why); (None, why) when the evidence has no row for the horizon."""
    rows = [r for r in evidence.get("rows", []) if r.get("horizon") == horizon]
    bull = next((r for r in rows if r.get("stance") == "bullish"), None)
    if not bull:
        return None, f"no signal-check rows for the {horizon} horizon"
    spread, low = bull["bull_minus_bear"], bull["edge_low"]
    why = f"{horizon} horizon: bullish minus bearish {spread:+.2%}, bullish edge interval low end {low:+.2%}"
    return (spread > 0 and low > 0), why


def value_passes(horizon: str, evidence: dict) -> tuple[bool | None, str]:
    """(True or False, why); (None, why) when value has no test at the horizon or the evidence has no row for it."""
    window = VALUE_WINDOW.get(horizon)
    if window is None:
        return None, f"value is judged on a year or more, so it has no test at the {horizon} horizon"
    bull = next((r for r in evidence.get("rows", []) if r.get("window") == window and r.get("stance") == "bullish"), None)
    if not bull:
        return None, f"no value-check rows for the {window} window"
    spread, low = bull["bull_minus_bear"], bull["edge_low"]
    why = (f"{horizon} horizon: value's {window} bullish minus bearish {spread:+.2%}, "
           f"bullish edge interval low end {low:+.2%}")
    return (spread > 0 and low > 0), why


def adjust(weights: dict, horizon: str, flag: bool | None = None, evidence: dict | None = None,
           value_evidence: dict | None = None) -> tuple[dict, dict]:
    """(weights to vote with, note). The note is {} when the check is off or there is no horizon.

    note = {"checks": [{"agent", "factor", "why"} for each agent that has a test here], "unchecked": [agents with
    none]} for the trace and the API. An agent that passes has factor 1.0.
    """
    if not enabled(flag) or horizon is None:
        return weights, {}
    ev = load(EVIDENCE) if evidence is None else evidence
    vev = load(VALUE_EVIDENCE) if value_evidence is None else value_evidence
    if not ev and not vev:
        return weights, {"why": "stat check on, but the evidence files are missing; weights unchanged"}
    out, checks = dict(weights), []
    for agent, (ok, why) in (("technical", technical_passes(horizon, ev)), ("value", value_passes(horizon, vev))):
        if agent not in weights or ok is None:
            continue
        f = 1.0 if ok else FACTOR
        out[agent] = weights[agent] * f
        checks.append({"agent": agent, "factor": f, "why": why + (" (passes)" if ok else "")})
    tested = {c["agent"] for c in checks}
    return out, {"checks": checks, "unchecked": sorted(a for a in weights if a not in tested)}
