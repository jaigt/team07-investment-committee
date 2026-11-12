"""Fact checker: drop any numeric claim that does not match a logged tool output.

Interface (stable, so the real SQLite log can replace the mock):
    log entry = {"id", "tool", "args", "output", "ts"}   (output is any JSON value)

Rules:
- Only "checkable" numbers are verified: currency ($), percent (%), magnitude
  suffixes (K/M/B/T, thousand..trillion), decimals, or comma-grouped numbers.
  Bare integers ("6 agents", years) are ignored.
- A claim matches if some number in some logged output equals it at the
  precision the claim was written with (so "$3.45 trillion" matches 3.45e12,
  "18.4%" matches 0.184 or 18.4).
- Signs are ignored (direction words are not verified).
- A sentence containing any unmatched checkable number is dropped.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

_SCALE = {
    "k": 1e3, "thousand": 1e3,
    "m": 1e6, "million": 1e6,
    "b": 1e9, "billion": 1e9,
    "t": 1e12, "trillion": 1e12,
}
_NUM = re.compile(
    r"(?P<cur>\$)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<suf>trillion|billion|million|thousand|[KMBT])\b)?(?P<pct>\s?%)?",
)


@dataclass
class Claim:
    text: str
    value: float
    decimals: int
    scale: float
    percent: bool
    sentence: str = ""


@dataclass
class Result:
    verified: list[Claim] = field(default_factory=list)
    dropped: list[Claim] = field(default_factory=list)
    clean_text: str = ""


def extract_claims(sentence: str) -> list[Claim]:
    claims = []
    for m in _NUM.finditer(sentence):
        raw = m.group("num")
        suf = (m.group("suf") or "").lower()
        checkable = bool(m.group("cur") or m.group("pct") or suf or "," in raw or "." in raw)
        if not checkable:
            continue
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        claims.append(Claim(
            text=m.group(0).strip(), value=float(raw.replace(",", "")),
            decimals=decimals, scale=_SCALE.get(suf, 1.0),
            percent=bool(m.group("pct")), sentence=sentence,
        ))
    return claims


def _flatten(obj) -> list[float]:
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in _flatten(v)]
    if isinstance(obj, list):
        return [n for v in obj for n in _flatten(v)]
    return []


def _round(x: float, decimals: int) -> Decimal:
    q = Decimal(1).scaleb(-decimals)
    return Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP)


def _matches(claim: Claim, logged: list[float]) -> bool:
    target = _round(claim.value, claim.decimals)
    for v in logged:
        v = abs(v)  # magnitude only: "fell 1.6%" matches a logged -1.6 (direction is not checked)
        candidates = [v / claim.scale]
        if claim.percent:
            candidates += [v * 100 / claim.scale]  # logged as a fraction
        if any(_round(c, claim.decimals) == target for c in candidates):
            return True
    return False


def check(draft: str, log: list[dict]) -> Result:
    logged = [n for e in log for n in _flatten(e.get("output"))]
    res = Result()
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", draft.strip()):
        claims = extract_claims(sentence)
        bad = [c for c in claims if not _matches(c, logged)]
        res.verified += [c for c in claims if c not in bad]
        res.dropped += bad
        if not bad:
            kept.append(sentence)
    res.clean_text = " ".join(kept)
    return res


def load_log(path: str) -> list[dict]:
    with open(path) as f:
        return json.load(f)
