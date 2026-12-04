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
     close to call. The answer still reports a "lean": which side the
     confidence-weighted vote favors (None if it is a dead heat). It is shown as
     "on balance", never as the verdict, and both views are still presented.
     With no horizon every agent weighs the same (weight 1 x confidence).

Returns {"stance", "rule", "show_both_sides"} plus "trace" (why), which the tool
trace can show. rule is None when the agents do not actually disagree. Rules 3
and 4 also return the vote itself: "votes" (each side's points), "ballots" (one
line per analyst) and "win_share" (the share of the points rule 3 asks for).
No LLM and no data pull here: it only uses stance, confidence and risk_flags.
"""
from __future__ import annotations

import statcheck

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
WIN_SHARE = (1 + MARGIN) / 2     # the same bar as a share of the points: the winning side needs 60%

# A lean needs at least this share of the vote; below it the vote is a dead heat.
LEAN_MARGIN = 0.05


def _votes(findings, weights=None):
    """Weighted bullish and bearish totals. weights=None: every agent counts 1."""
    def w(f):
        return 1.0 if weights is None else weights.get(f.agent, 0.0)
    up = sum(w(f) * f.confidence for f in findings if f.stance == "bullish")
    down = sum(w(f) * f.confidence for f in findings if f.stance == "bearish")
    return up, down


def _ballots(findings, base=None, used=None, check=None):
    """One row per analyst that voted: strength x weight = points. base is the horizon's weights, used the weights
    after the stat check; `note` says in plain words why a weight was cut."""
    plain = {c["agent"]: c.get("plain", "") for c in (check or {}).get("checks", [])}
    rows = []
    for f in findings:
        if f.stance not in ("bullish", "bearish"):
            continue
        b = 1.0 if base is None else base.get(f.agent, 0.0)
        w = b if used is None else used.get(f.agent, 0.0)
        if b <= 0:
            continue
        rows.append({"agent": f.agent, "stance": f.stance, "confidence": f.confidence, "base_weight": b,
                     "weight": w, "points": round(w * f.confidence, 3), "note": plain.get(f.agent, "") if w != b else ""})
    return rows


def _lean(up, down):
    total = up + down
    if total <= 0 or abs(up - down) / total < LEAN_MARGIN:
        return None
    return "bullish" if up > down else "bearish"


def _split(findings) -> bool:
    stances = {f.stance for f in findings} - {"neutral"}
    return len(stances) > 1


def _agreed(findings) -> str:
    stances = {f.stance for f in findings} - {"neutral"}
    return stances.pop() if len(stances) == 1 else "neutral"


def resolve(findings, horizon=None, stat_check: bool | None = None) -> dict:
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
                    "risk_flags": flags,
                    "trace": f"risk limit breached ({', '.join(flags)}); overrides {', '.join(dissent)}"}
        return {"stance": "bearish", "rule": None, "show_both_sides": False,
                "risk_flags": flags,
                "trace": f"risk limit breached ({', '.join(flags)}); no agent disagrees"}

    if not _split(findings):
        return {"stance": _agreed(findings), "rule": None, "show_both_sides": False,
                "trace": "agents agree"}

    # Rule 3: the user's horizon sets weights. No horizon -> skip to rule 4.
    w = base = check = None
    if horizon is not None:
        base = WEIGHTS.get(horizon)
        if base is None:
            raise ValueError(f"unknown horizon {horizon!r}")
        w, check = statcheck.adjust(base, horizon, stat_check)
        note = {"stat_check": check} if check else {}
        cut = [c for c in check.get("checks", []) if c["factor"] != 1.0]
        tail = "; stat check: " + "; ".join(f"{c['agent']} weight x{c['factor']:g} ({c['why']})" for c in cut) if cut else ""
        up, down = _votes(findings, w)
        total = up + down
        if total > 0 and abs(up - down) / total >= MARGIN - 1e-9:      # 'at least', so a margin of exactly MARGIN wins
            stance = "bullish" if up > down else "bearish"
            return {"stance": stance, "rule": 3, "show_both_sides": False, **note,
                    "votes": {"bullish": round(up, 3), "bearish": round(down, 3)},
                    "ballots": _ballots(findings, base, w, check), "win_share": WIN_SHARE,
                    "trace": f"{horizon} horizon: bullish {up:.2f} vs bearish {down:.2f}{tail}"}
        trace = f"{horizon} horizon too close: bullish {up:.2f} vs bearish {down:.2f}{tail}"
    else:
        trace, note = "no horizon given", {}

    # Rule 4: still split, show both sides, but report which way the vote leans.
    up, down = _votes(findings, w)
    lean = _lean(up, down)
    return {"stance": "neutral", "rule": 4, "show_both_sides": True, "lean": lean, **note,
            "votes": {"bullish": round(up, 3), "bearish": round(down, 3)},
            "ballots": _ballots(findings, base, w, check), "win_share": WIN_SHARE if horizon is not None else None,
            "trace": trace}
