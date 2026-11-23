"""What a question asks for, read from its words: how far back, which filings, which yields, which indices.

Everything here is a pure function of the question text and today's date. With no such words in the
question every field is its default, which is what the evaluation key was written against:
a 7-day return, 14 days of 8-Ks, earnings in the next 14 days, the 10-year yield, SPY.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

DEFAULT_RETURN_DAYS = 7
DEFAULT_FILING_DAYS = 14
DEFAULT_EARNINGS_DAYS = 14
MAX_DAYS = 3650

_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
          "thirty": 30, "sixty": 60, "ninety": 90, "couple": 2}
_NUM = r"(\d+|" + "|".join(_WORDS) + r")"
_UNIT_DAYS = {"day": 1, "week": 7, "month": 30, "quarter": 91, "year": 365}
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"

# a lookback needs a marker word, so "the 10-year yield" is never read as ten years
_MARKED = re.compile(r"\b(?:last|past|previous|prior|preceding|within)(?:\s+the)?(?:\s+(?:last|past|previous))?"
                     r"\s+" + _NUM + r"(?:\s+of)?[\s-]*(day|week|month|quarter|year)s?\b", re.IGNORECASE)
_HYPHEN = re.compile(r"\b" + _NUM + r"-(day|week|month)\b", re.IGNORECASE)          # '30-day', not '10-year'
_LAST_UNIT = re.compile(r"\b(?:last|past|previous)\s+(week|month|quarter|year)\b", re.IGNORECASE)
_THIS_UNIT = re.compile(r"\bthis\s+(week|month|quarter|year)\b|\b(ytd|year[\s-]to[\s-]date)\b", re.IGNORECASE)
_SINCE_ISO = re.compile(r"\bsince\s+(\d{4})-(\d{2})-(\d{2})\b", re.IGNORECASE)
_SINCE_DAY_MONTH = re.compile(r"\bsince\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH
                              + r"(?:,?\s+(\d{4}))?", re.IGNORECASE)
_SINCE_MONTH_DAY = re.compile(r"\bsince\s+" + _MONTH + r"(?:\s+(\d{1,2})(?:st|nd|rd|th)?)?(?:,?\s+(\d{4}))?",
                              re.IGNORECASE)

FILING_WORDS = re.compile(r"\b(?:filings?|files?|filed|8-?Ks?|10-?Ks?|10-?Qs?|form\s*4|proxy)\b", re.IGNORECASE)
_RETURN_WORDS = re.compile(r"\b(?:moved?|performed?|performance|return|returns|gain|gained|lost|loss|up|down|"
                           r"change[ds]?)\b", re.IGNORECASE)

_FORMS = (("8-K", re.compile(r"\b8-?Ks?\b", re.IGNORECASE)),
          ("10-K", re.compile(r"\b10-?Ks?\b|\bannual reports?\b", re.IGNORECASE)),
          ("10-Q", re.compile(r"\b10-?Qs?\b|\bquarterly reports?\b", re.IGNORECASE)),
          ("4", re.compile(r"\bform\s*4s?\b|\binsider\b", re.IGNORECASE)),
          ("DEF 14A", re.compile(r"\bproxy\b|\bDEF\s*14A\b", re.IGNORECASE)))
FORM_LABEL = {"8-K": "8-K", "10-K": "10-K", "10-Q": "10-Q", "4": "Form 4", "DEF 14A": "proxy statement"}

_YIELDS = (("DGS3MO", re.compile(r"\b3[\s-]*(?:month|mo)\b|\bthree[\s-]*month\b", re.IGNORECASE)),
           ("DGS2", re.compile(r"\b(?:2|two)[\s-]*(?:year|yr)\b", re.IGNORECASE)),
           ("DGS5", re.compile(r"\b(?:5|five)[\s-]*(?:year|yr)\b", re.IGNORECASE)),
           ("DGS10", re.compile(r"\b(?:10|ten)[\s-]*(?:year|yr)\b", re.IGNORECASE)),
           ("DGS30", re.compile(r"\b(?:30|thirty)[\s-]*(?:year|yr)\b", re.IGNORECASE)))
YIELD_LABEL = {"DGS3MO": "3-month", "DGS2": "2-year", "DGS5": "5-year", "DGS10": "10-year", "DGS30": "30-year"}
_CURVE = re.compile(r"\byield curve\b|\b2s10s\b", re.IGNORECASE)

# ETFs that stand in for an index; the answer names the ETF
INDICES = (("DIA", re.compile(r"\bdow\b|\bdjia\b", re.IGNORECASE)),
           ("QQQ", re.compile(r"\bnasdaq\b", re.IGNORECASE)),
           ("IWM", re.compile(r"\brussell(?:\s*2000)?\b", re.IGNORECASE)),
           ("VTI", re.compile(r"\btotal (?:us )?market\b", re.IGNORECASE)),
           ("^VIX", re.compile(r"\bvix\b|\bvolatility index\b", re.IGNORECASE)))
INDEX_LABEL = {"DIA": "the Dow (DIA)", "QQQ": "the Nasdaq-100 (QQQ)", "IWM": "the Russell 2000 (IWM)",
               "VTI": "the total US market (VTI)", "^VIX": "the VIX"}

_NEXT = re.compile(r"\b(?:next|coming|upcoming|following)\s+" + _NUM + r"?\s*(day|week|month|quarter)s?\b",
                   re.IGNORECASE)


@dataclass(frozen=True)
class Scope:
    return_days: int = DEFAULT_RETURN_DAYS
    filing_days: int = DEFAULT_FILING_DAYS
    earnings_days: int = DEFAULT_EARNINGS_DAYS
    forms: tuple = ("8-K",)
    yields: tuple = ("DGS10",)
    indices: tuple = ()

    @property
    def price_period(self) -> str:
        """The shortest yfinance period that still holds the return lookback and its base close."""
        need = self.return_days + 10
        for limit, period in ((25, "1mo"), (80, "3mo"), (170, "6mo"), (350, "1y"), (700, "2y"), (1750, "5y")):
            if need <= limit:
                return period
        return "10y"


def _number(token: str) -> int:
    return int(token) if token.isdigit() else _WORDS[token.lower()]


def _quarter_start(today: date) -> date:
    return date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)


def _since(today: date, month: int, day: int, year: int | None) -> int | None:
    try:
        start = date(year or today.year, month, day)
        if year is None and start > today:
            start = date(today.year - 1, month, day)
    except ValueError:
        return None
    days = (today - start).days
    return days if days >= 1 else None


def lookback_days(question: str, today: date) -> int | None:
    """How many calendar days back the question reaches, or None if it names no period."""
    q = question or ""
    m = _MARKED.search(q) or _HYPHEN.search(q)
    if m:
        return max(1, min(_number(m.group(1)) * _UNIT_DAYS[m.group(2).lower()], MAX_DAYS))
    m = _LAST_UNIT.search(q)
    if m:
        return _UNIT_DAYS[m.group(1).lower()]
    m = _SINCE_ISO.search(q)
    if m:
        return _since(today, int(m.group(2)), int(m.group(3)), int(m.group(1)))
    m = _SINCE_DAY_MONTH.search(q)
    if m:
        return _since(today, _MONTHS[m.group(2).lower()[:3]], int(m.group(1)), int(m.group(3)) if m.group(3) else None)
    m = _SINCE_MONTH_DAY.search(q)
    if m:
        return _since(today, _MONTHS[m.group(1).lower()[:3]], int(m.group(2)) if m.group(2) else 1,
                      int(m.group(3)) if m.group(3) else None)
    m = _THIS_UNIT.search(q)
    if m:
        unit = (m.group(1) or "year").lower()
        if unit == "week":
            return 7                                   # the key's "this week" is the last 7 calendar days
        start = {"month": today.replace(day=1), "quarter": _quarter_start(today),
                 "year": date(today.year, 1, 1)}[unit]
        return max(1, (today - start).days)
    return None


def _earnings_days(question: str) -> int:
    m = _NEXT.search(question or "")
    if not m:
        return DEFAULT_EARNINGS_DAYS
    n = _number(m.group(1)) if m.group(1) else 1
    return max(1, min(n * _UNIT_DAYS[m.group(2).lower()], MAX_DAYS))


def scope_for(question: str | None, today: date) -> Scope:
    q = question or ""
    back = lookback_days(q, today)
    is_filing = bool(FILING_WORDS.search(q))
    forms = tuple(code for code, pattern in _FORMS if pattern.search(q))
    if not forms:
        generic = re.search(r"\b(?:filings?|files?|filed)\b", q, re.IGNORECASE)
        forms = ("8-K", "10-K", "10-Q") if generic else ("8-K",)
    yields = tuple(code for code, pattern in _YIELDS if pattern.search(q))
    if _CURVE.search(q):
        yields = tuple(dict.fromkeys(("DGS2", *yields, "DGS10")))
    if not yields:
        yields = ("DGS10",)
    uses_back_for_return = back is not None and (not is_filing or bool(_RETURN_WORDS.search(q)))
    return Scope(
        return_days=back if uses_back_for_return else DEFAULT_RETURN_DAYS,
        filing_days=back if (is_filing and back is not None) else DEFAULT_FILING_DAYS,
        earnings_days=_earnings_days(q),
        forms=forms,
        yields=yields,
        indices=tuple(code for code, pattern in INDICES if pattern.search(q)),
    )
