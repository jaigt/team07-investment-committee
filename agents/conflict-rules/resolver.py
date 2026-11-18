"""Conflict rules 1, 3 and 4 for the lead analyst graph.

    build_graph(resolver=resolve)      # called as resolve(findings, horizon)

Rule 2 (untraceable claims dropped) is the fact checker and has already run on
every finding before it gets here. Rules are tried in order:

  1. Risk limits win. Any finding with risk_flags is a breached user limit. If
     another agent disagrees with it, the risk objection stands.
  3. The user's horizon sets weights. Only when the user gave a horizon. Each
     agent's vote is weight(horizon, agent) x confidence. If one side wins by a
     clear margin, that side wins.
  4. Otherwise show both sides: no horizon given, or the weighted vote is too
     close to call.

Returns {"stance", "rule", "show_both_sides"} plus "trace" (why), which the tool
trace can show. rule is None when the agents do not actually disagree.
No LLM and no data pull here: it only uses stance, confidence and risk_flags.
"""
from __future__ import annotations

# How much each agent counts at each horizon. Short trades lean on the trend,
# long holds lean on valuation, risk always carries weight. The briefer has no
# view on direction, so it never votes.
WEIGHTS = {
    "short":  {"technical": 3.0, "risk": 2.0, "value": 1.0},
    "medium": {"technical": 1.5, "risk": 2.0, "value": 1.5},
    "long":   {"value": 3.0, "risk": 2.0, "technical": 1.0},
}
# A side wins rule 3 only if it holds at least this share of the weighted vote
# between the two sides; closer than that is "too close to call".
MARGIN = 0.20

_SIGN = {"bullish": 1, "bearish": -1, "neutral": 0}


def _split(findings) -> bool:
    stances = {f.stance for f in findings} - {"neutral"}
    return len(stances) > 1


def _agreed(findings) -> str:
    stances = {f.stance for f in findings} - {"neutral"}
    return stances.pop() if len(stances) == 1 else "neutral"


def resolve(findings, horizon=None) -> dict:
    findings = list(findings)
    if not findings:
        return {"stance": "neutral", "rule": None, "show_both_sides": False,
                "trace": "no findings"}

    # Rule 1: risk limits win.
    flags = [fl for f in findings for fl in f.risk_flags]
    if flags:
        dissent = [f.agent for f in findings
                   if not f.risk_flags and f.stance != "bearish"]
        if dissent:
            return {"stance": "bearish", "rule": 1, "show_both_sides": False,
                    "trace": f"risk limit breached ({', '.join(flags)}); overrides {', '.join(dissent)}"}
        return {"stance": "bearish", "rule": None, "show_both_sides": False,
                "trace": f"risk limit breached ({', '.join(flags)}); no agent disagrees"}

    if not _split(findings):
        return {"stance": _agreed(findings), "rule": None, "show_both_sides": False,
                "trace": "agents agree"}

    # Rule 3: the user's horizon sets weights. No horizon -> skip to rule 4.
    if horizon is not None:
        w = WEIGHTS.get(horizon)
        if w is None:
            raise ValueError(f"unknown horizon {horizon!r}")
        up = sum(w.get(f.agent, 0.0) * f.confidence for f in findings if f.stance == "bullish")
        down = sum(w.get(f.agent, 0.0) * f.confidence for f in findings if f.stance == "bearish")
        total = up + down
        if total > 0 and abs(up - down) / total >= MARGIN:
            stance = "bullish" if up > down else "bearish"
            return {"stance": stance, "rule": 3, "show_both_sides": False,
                    "trace": f"{horizon} horizon: bullish {up:.2f} vs bearish {down:.2f}"}
        trace = f"{horizon} horizon too close: bullish {up:.2f} vs bearish {down:.2f}"
    else:
        trace = "no horizon given"

    # Rule 4: still split, show both sides.
    return {"stance": "neutral", "rule": 4, "show_both_sides": True, "trace": trace}
