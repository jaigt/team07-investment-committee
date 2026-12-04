"""The statistical check inside the conflict vote. It is part of the resolver and always runs: there is no setting for it.

    resolve(findings, horizon, stat_check=False)   # only for tests and for measuring the vote without it

Rishit's suggestion: before voting, test whether each agent's signal has beaten chance, and give less weight to one
that has not. Two agents have such a test; the risk agent does not, because it is a limit check and not a forecast
(rule 1 already lets it win).
  - technical: evaluation/signal_check.py replays its call day by day and looks at the next month, quarter and year.
  - value: evaluation/value_check.py replays its cheap-or-expensive call month by month on WRDS and looks at the
    next year. Value is a slow signal, so it is judged on 12 months, at the medium and long horizons. At the short
    horizon it has no test and keeps its weight: a one-month question is not what it is built to answer.

Technical: its call at a horizon passes when it points the right way twice over (bullish calls followed by a better
return than bearish ones, and bullish calls beating the average with a 95% interval entirely above zero); otherwise
its weight at that horizon is multiplied by FACTOR (0.5). Its test has thousands of stock-days, so a fail is informative.

Value: the same pass rule cannot pass on about 90 overlapping month-ends unless cheap stocks beat the average by
several points a year, so a fail there mostly means "could not tell". Value's weight is cut only on evidence against
the call: a bullish-minus-bearish 95% interval entirely below zero. Inconclusive keeps the weight, and the trace says
so. (Decided after review of the first run, which was inconclusive: interval -8.4% to +6.9%.) Without a horizon there is no evidence to
pick, so nothing is changed. A missing evidence file is named in the
note, so a bad deploy does not read like "no test at this horizon". Pure: reads two JSON files, no data pull, no LLM.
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
    """(False, why) only on evidence against the call; (True, why) when it passes or is inconclusive, both of which
    keep the weight; (None, why) when value has no test at the horizon or the evidence has no row for it."""
    window = VALUE_WINDOW.get(horizon)
    if window is None:
        return None, f"value is judged on a year or more, so it has no test at the {horizon} horizon"
    bull = next((r for r in evidence.get("rows", []) if r.get("window") == window and r.get("stance") == "bullish"), None)
    if not bull:
        return None, f"no value-check rows for the {window} window"
    spread, low, s_lo, s_hi = bull["bull_minus_bear"], bull["edge_low"], bull["spread_low"], bull["spread_high"]
    why = (f"{horizon} horizon: value's {window} bullish minus bearish {spread:+.2%} "
           f"(95% interval {s_lo:+.2%} to {s_hi:+.2%})")
    if spread > 0 and low > 0:
        return True, why
    if s_hi < 0:
        return False, why + ", evidence against the call"
    return True, why + ", inconclusive, weight kept"


PERIOD = {"short": "month", "medium": "quarter", "long": "year"}     # the technical test's forward window in words
CALLS = {"technical": ("an uptrend", "a downtrend"), "value": ("cheap", "expensive")}


def _plain(agent: str, horizon: str, evidence: dict) -> str:
    """Why a weight was cut, for a reader who has not seen the evaluation. Only called on a failed check."""
    key, want, period = (("horizon", horizon, PERIOD[horizon]) if agent == "technical"
                         else ("window", VALUE_WINDOW[horizon], "year"))
    bull = next(r for r in evidence["rows"] if r.get(key) == want and r.get("stance") == "bullish")
    spread, (up, down) = bull["bull_minus_bear"], CALLS[agent]
    years = f"{str(evidence.get('start', ''))[:4]} to {str(evidence.get('end', ''))[:4]}".strip()
    when = f"on {years} prices" if len(years) == 12 else "on past prices"
    return (f"Tested {when}, stocks it called {up} returned {abs(spread) * 100:.1f} percentage points "
            f"{'less' if spread <= 0 else 'more'} over the next {period} than stocks it called {down}, "
            f"so its calls have not beaten the average and its vote counts half.")


def adjust(weights: dict, horizon: str, flag: bool | None = None, evidence: dict | None = None,
           value_evidence: dict | None = None) -> tuple[dict, dict]:
    """(weights to vote with, note). The note is {} when the check is off or there is no horizon.

    note = {"checks": [{"agent", "factor", "why", "plain"} for each agent that has a test here], "unchecked": [agents with
    none], "missing": [evidence files that could not be read]} for the trace and the API. Factor 1.0 = weight kept.
    """
    if not enabled(flag) or horizon is None:
        return weights, {}
    ev = load(EVIDENCE) if evidence is None else evidence
    vev = load(VALUE_EVIDENCE) if value_evidence is None else value_evidence
    missing = [name for name, d in (("signal_check.json (technical)", ev), ("value_check.json (value)", vev)) if not d]
    out, checks = dict(weights), []
    for agent, d, test in (("technical", ev, technical_passes), ("value", vev, value_passes)):
        if agent not in weights or not d:
            continue
        ok, why = test(horizon, d)
        if ok is None:
            continue
        f = 1.0 if ok else FACTOR
        out[agent] = weights[agent] * f
        checks.append({"agent": agent, "factor": f,
                       "why": why + (" (passes)" if ok and agent == "technical" else ""),
                       "plain": "" if ok else _plain(agent, horizon, d)})
    tested = {c["agent"] for c in checks}
    note = {"checks": checks, "unchecked": sorted(a for a in weights if a not in tested)}
    if missing:
        note["missing"] = missing
        note["why"] = "evidence file missing, weights for that agent unchanged: " + ", ".join(missing)
    return out, note
