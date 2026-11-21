"""Fact checker: drop any numeric claim that does not match a logged tool output.

Interface (stable, so the real SQLite log can replace the mock):
    log row = {"id", "run_id", "tool", "args", "output", "ts", "source",
               "as_of_date", "status", "derived"}   (output is any JSON value)

Rules:
- Only rows from the current run (run_id) with status "ok" can verify a claim.
- Only "checkable" numbers are verified: currency ($), percent (%), magnitude
  suffixes (K/M/B/T, thousand..trillion), decimals, or comma-grouped numbers.
  Bare integers ("6 agents", years) are ignored.
- A claim matches if some number in some logged output equals it at the
  precision the claim was written with ("$3.45 trillion" matches 3.45e12).
- Percent claims match FRACTIONS only ("18.4%" matches 0.184, never a raw 18.4),
  following the log's units rule. This stops counts like n_days=5 from
  verifying "5.0%". Keys that look like counts (n_*, *_count) never verify claims.
- Signs are ignored (direction words are not verified).
- Derived numbers are OFF by default, because a row with many values makes
  chance matches easy: "7.2%" can equal some a/b by luck, so an invented number
  would pass. The safe route is to compute the number in an agent tool and log
  it (derived=1). If check(..., allow_derived=True) is set, a claim with at
  least 3 significant digits may match a difference, ratio or percent change of
  two numbers from the SAME logged row, and the match is reported.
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
    r"(?P<cur>[$¥])?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<suf>trillion|billion|million|thousand|[KMBT])\b)?(?P<pct>\s?%)?",
)


@dataclass
class Claim:
    text: str
    value: float
    decimals: int
    scale: float
    percent: bool
    sig_digits: int = 0
    sentence: str = ""
    match: str = ""      # how it was verified, e.g. "#2 portfolio_brief: price" or "derived: ..."


@dataclass
class Result:
    verified: list[Claim] = field(default_factory=list)
    dropped: list[Claim] = field(default_factory=list)
    dropped_sentences: list[str] = field(default_factory=list)
    clean_text: str = ""

    def report(self) -> str:
        lines = [f"verified {len(self.verified)}, dropped {len(self.dropped)}"]
        lines += [f"  OK   {c.text}  <- {c.match}" for c in self.verified]
        lines += [f"  DROP {c.text}  (no logged value or simple combination matches)" for c in self.dropped]
        return "\n".join(lines)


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
            sig_digits=len(raw.replace(",", "").replace(".", "").lstrip("0")),
        ))
    return claims


def _items(obj, path: str = "") -> list[tuple[str, float]]:
    """All numbers in a JSON value, with their key paths (bools are not numbers)."""
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [(path, float(obj))]
    if isinstance(obj, dict):
        return [i for k, v in obj.items() for i in _items(v, f"{path}.{k}" if path else str(k))]
    if isinstance(obj, list):
        return [i for n, v in enumerate(obj) for i in _items(v, f"{path}[{n}]")]
    return []


def _flatten(obj) -> list[float]:
    return [v for _, v in _items(obj)]


def _round(x: float, decimals: int) -> Decimal:
    q = Decimal(1).scaleb(-decimals)
    return Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP)


def _eq(claim: Claim, value: float) -> bool:
    return _round(value / claim.scale, claim.decimals) == _round(claim.value, claim.decimals)


_COUNT_KEY = re.compile(r"(^|\.)(n_[a-z_]*|[a-z_]*_count)(\[\d+\])?$")


def _direct(claim: Claim, rows: list[dict]) -> str | None:
    for e in rows:
        for path, v in _items(e.get("output")):
            if _COUNT_KEY.search(path):
                continue
            v = abs(v)  # magnitude only: "fell 1.6%" matches a logged -0.016
            if _eq(claim, v * 100) if claim.percent else _eq(claim, v):
                return f"#{e.get('id')} {e.get('tool')}: {path}"
    return None


def _derived(claim: Claim, rows: list[dict]) -> str | None:
    if claim.sig_digits < 3:
        return None
    for e in rows:
        items = _items(e.get("output"))
        for pa, a in items:
            for pb, b in items:
                if pa == pb:
                    continue
                cands = {f"{pa} - {pb}": abs(a - b)}
                if b != 0:
                    cands[f"{pa} / {pb}"] = abs(a / b)
                    cands[f"({pa} - {pb}) / {pb}"] = abs((a - b) / b)
                for how, val in cands.items():
                    ok = _eq(claim, val * 100) if claim.percent else _eq(claim, val)
                    if ok:
                        return f"derived from #{e.get('id')} {e.get('tool')}: {how}"
    return None


def _find_match(claim: Claim, rows: list[dict], allow_derived: bool = False) -> str | None:
    return _direct(claim, rows) or (_derived(claim, rows) if allow_derived else None)


def usable_rows(log: list[dict], run_id: str | None = None) -> list[dict]:
    """Rows that may verify claims: this run only, successful calls only."""
    return [e for e in log
            if (run_id is None or e.get("run_id") == run_id) and e.get("status", "ok") == "ok"]


def check(draft: str, log: list[dict], run_id: str | None = None,
          allow_derived: bool = False) -> Result:
    rows = usable_rows(log, run_id)
    res = Result()
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", draft.strip()):
        bad = []
        for c in extract_claims(sentence):
            c.match = _find_match(c, rows, allow_derived) or ""
            (res.verified if c.match else bad).append(c)
        res.dropped += bad
        if bad:
            res.dropped_sentences.append(sentence)
        else:
            kept.append(sentence)
    res.clean_text = " ".join(kept)
    return res


def load_log(path: str) -> list[dict]:
    with open(path) as f:
        return json.load(f)


def load_log_sqlite(db_path: str, run_id: str | None = None) -> list[dict]:
    """Read rows from the data layer's SQLite `tool_log` table."""
    import sqlite3
    db = sqlite3.connect(db_path)
    q, p = "SELECT * FROM tool_log", ()
    if run_id is not None:
        q, p = q + " WHERE run_id = ?", (run_id,)
    cur = db.execute(q + " ORDER BY id", p)
    cols = [c[0] for c in cur.description]
    rows = []
    for r in cur.fetchall():
        d = dict(zip(cols, r))
        d["args"] = json.loads(d["args"])
        d["output"] = json.loads(d["output"]) if d["output"] else None
        d["derived"] = bool(d.get("derived"))
        rows.append(d)
    return rows
