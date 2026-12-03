"""Optional statistical check on the conflict vote (off by default).

    CONFLICT_STAT_CHECK=1 python ask.py "..."      # or resolve(..., stat_check=True)

Rishit's suggestion: before voting, test whether each agent's signal has beaten chance, and give less weight to one
that has not. Only the technical analyst has such a test (evaluation/signal_check.py: what the stock did after its
bullish and bearish calls, with no look-ahead). The value and risk agents have none, so their weights are left as
they are, and the trace says so.

A horizon's technical call passes when it points the right way twice over:
  - its bullish calls were followed by a better return than its bearish calls (bullish minus bearish above zero), and
  - its bullish calls beat the average day with a 95% interval entirely above zero.
Otherwise the technical weight at that horizon is multiplied by CONFLICT_STAT_FACTOR (default 0.5). Without a
horizon there is no evidence to pick, so nothing is changed. Pure: reads one JSON file, no data pull, no LLM.
"""
from __future__ import annotations

import json
import os
import pathlib

EVIDENCE = pathlib.Path(__file__).resolve().parents[2] / "evaluation" / "results" / "signal_check.json"
DEFAULT_FACTOR = 0.5


_override: bool | None = None       # set from the app's settings (POST /settings/conflict-check); lost on restart


def set_override(value: bool | None) -> None:
    """Turn the check on or off for this server process; None goes back to the environment setting."""
    global _override
    _override = None if value is None else bool(value)


def _env() -> bool:
    return os.environ.get("CONFLICT_STAT_CHECK", "").strip().lower() in ("1", "true", "yes", "on")


def enabled(flag: bool | None = None) -> bool:
    """The explicit argument wins, then the app's setting, then CONFLICT_STAT_CHECK (1, true, yes or on). Off by default."""
    if flag is not None:
        return bool(flag)
    return _override if _override is not None else _env()


def status() -> dict:
    """{enabled, source: off | env | app, factor, evidence: per horizon whether the technical call passes}."""
    ev = load()
    horizons = []
    for h in ("short", "medium", "long"):
        ok, why = technical_passes(h, ev)
        horizons.append({"horizon": h, "passes": ok, "why": why})
    on = enabled()
    return {"enabled": on, "source": "app" if _override is not None else "env" if _env() else "off",
            "factor": factor(), "evidence": {"through": ev.get("end"), "fetched": ev.get("fetched"), "horizons": horizons}}


def factor() -> float:
    try:
        x = float(os.environ.get("CONFLICT_STAT_FACTOR", DEFAULT_FACTOR))
    except ValueError:
        return DEFAULT_FACTOR
    return x if 0.0 <= x <= 1.0 else DEFAULT_FACTOR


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


def adjust(weights: dict, horizon: str, flag: bool | None = None, evidence: dict | None = None) -> tuple[dict, dict]:
    """(weights to vote with, note). The note is {} when the check is off or changes nothing.

    note = {"agent", "factor", "why", "unchecked": [agents with no test]} for the trace and the API.
    """
    if not enabled(flag) or horizon is None:
        return weights, {}
    ev = load() if evidence is None else evidence
    if not ev:
        return weights, {"why": "stat check on, but the signal-check evidence file is missing; weights unchanged"}
    ok, why = technical_passes(horizon, ev)
    unchecked = sorted(a for a in weights if a != "technical")
    if ok is None or ok:
        return weights, {"agent": "technical", "factor": 1.0, "why": why + (" (passes)" if ok else ""),
                         "unchecked": unchecked}
    f = factor()
    return {**weights, "technical": weights["technical"] * f}, {"agent": "technical", "factor": f, "why": why,
                                                              "unchecked": unchecked}
