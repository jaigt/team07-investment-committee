"""Read the user's investment horizon out of the question text (rule 3 input).

    infer_horizon("I want to trade Tesla over the next two weeks")   -> "short"
    infer_horizon("Should I hold it for 10 years?")                   -> "long"
    infer_horizon("Is Crocs cheap?")                                  -> None

None means the user gave no horizon, so rule 3 is skipped and rule 4 applies.
No LLM and no guessing: only a stated length of time tied to the user's own
action (trade, hold, invest, retire ...) or an explicit phrase like "long term"
counts. Lookbacks ("over the past year") and dates about the company ("earnings
next year") never count. If the question gives two different horizons, we
return None rather than pick one.

Buckets: under 90 days -> short, 90 days up to 3 years -> medium, 3+ years -> long.
"""
from __future__ import annotations

import re

_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
        "couple": 2, "few": 3}
_DAYS = {"day": 1, "week": 7, "month": 30, "quarter": 91, "year": 365, "decade": 3650}

# "10 years", "two weeks", "a year", "a couple of months", "next month", "this year"
_DURATION = re.compile(
    r"\b(?:(?P<n>\d+(?:\.\d+)?|a couple of|a few|a|an|one|two|three|four|five|six|seven|"
    r"eight|nine|ten|eleven|twelve)\s+|(?P<rel>next|this|coming)\s+)"
    r"(?P<unit>day|week|month|quarter|year|decade)s?\b", re.I)
# the user's own action: the duration only counts if it sits near one of these
_ACTION = re.compile(r"\b(trade|trading|hold|holding|invest|investing|keep|own|retire|retiring|sell|add)\b", re.I)
_LOOKBACK = re.compile(r"(past|last|previous|prior|since|over the)\s*$|\bago\b", re.I)
_WINDOW = 45   # characters between the action word and the duration

_PHRASES = [
    (re.compile(r"\blong[- ]term\b|\bbuy and hold\b|\bfor the long haul\b", re.I), "long"),
    (re.compile(r"\bshort[- ]term\b|\bday[- ]?trad|\bswing trad|\bintraday\b", re.I), "short"),
    (re.compile(r"\bmedium[- ]term\b|\bmid[- ]term\b", re.I), "medium"),
]


def _bucket(days: float) -> str:
    return "short" if days < 90 else ("medium" if days < 3 * 365 else "long")


def _durations(q: str) -> set[str]:
    found = set()
    for m in _DURATION.finditer(q):
        before = q[:m.start()]
        if _LOOKBACK.search(before[-12:]) or _LOOKBACK.search(q[m.end():m.end() + 6]):
            continue
        near = q[max(0, m.start() - _WINDOW):m.end() + _WINDOW]
        if not _ACTION.search(near):
            continue
        n = m.group("n")
        if m.group("rel"):
            count = 1.0
        elif n.isdigit() or n.replace(".", "", 1).isdigit():
            count = float(n)
        else:
            count = float(_NUM[n.lower().replace("a couple of", "couple").replace("a few", "few")])
        found.add(_bucket(count * _DAYS[m.group("unit").lower()]))
    return found


def infer_horizon(question: str) -> str | None:
    found = _durations(question)
    for pat, label in _PHRASES:
        if pat.search(question):
            found.add(label)
    return found.pop() if len(found) == 1 else None
