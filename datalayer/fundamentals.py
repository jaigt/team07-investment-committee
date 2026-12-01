"""get_fundamentals: annual SEC figures for every line item in Mosaic's taxonomy.

Returns the shape Mosaic's valuation engine reads:
    {"ticker": "AAPL", "metrics": {"revenue": [{"period_end": "2025-09-27", "value": ...}, ...], ...}}
with each series newest first. Real dollars; per-share items in dollars per share;
share counts in shares. US-GAAP filers only, like get_financials.

Per-share figures and share counts are returned as filed, with a "filed" date. The SEC
restates them for a stock split only in the years a later 10-K repeats, so an older year
can still be per pre-split share. The value analyst corrects that (split_adjust).

It reuses edgar.py's fetch, cache and annual-period selection; only the list of
XBRL tags is wider (mosaic/taxonomy.py). Every call is logged.
"""
from __future__ import annotations

import re

from common.sqlite_log import SqliteToolLog
from datalayer import edgar
from datalayer.prices import DataUnavailable
from mosaic.taxonomy import BALANCE, PER_SHARE_KEYS, SHARE_COUNT_KEYS, TAXONOMY


SHARE_BASED_KEYS = PER_SHARE_KEYS | SHARE_COUNT_KEYS

# Funds the SEC name test below misses: VTI and QQQ are not in the SEC's company ticker list,
# and commodity trusts like GLD have no fund word in their name.
KNOWN_FUNDS = frozenset({"SPY", "VOO", "IVV", "VTI", "QQQ", "DIA", "IWM", "VEA", "VWO", "VXUS", "VT",
                         "BND", "AGG", "TLT", "GLD", "IAU", "SLV", "XLF", "XLK", "XLE", "XLV", "ARKK"})
_FUND_NAME = re.compile(r"\b(ETF|ETN|FUND|INDEX)\b", re.IGNORECASE)


class NotACompany(DataUnavailable):
    """The ticker is a fund or trust, which files no company financial statements."""


def is_fund(ticker: str, sec_title: str = "") -> bool:
    return ticker.upper() in KNOWN_FUNDS or bool(_FUND_NAME.search(sec_title))


def _unit(key: str) -> str:
    return "USD/shares" if key in PER_SHARE_KEYS else "shares" if key in SHARE_COUNT_KEYS else "USD"


def get_fundamentals(ticker: str, years: int = 5, log: SqliteToolLog | None = None,
                     cache_dir: str = edgar.CACHE_DIR) -> dict:
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "years": years}
    fail = edgar._failer(log, "get_fundamentals", args)

    def not_a_company():
        msg = f"{ticker} is a fund, which files no company financial statements"
        log.record("get_fundamentals", args, None, source="sec_edgar", status="error", error=msg)
        raise NotACompany(msg)

    if is_fund(ticker):
        not_a_company()
    try:
        company = edgar.get_company(ticker, cache_dir)
        if is_fund(ticker, company["title"]):
            not_a_company()
        cik = company["cik"]
        facts = edgar._sec_json(edgar.FACTS_URL.format(cik=cik), f"sec_facts_{cik}", cache_dir)
    except NotACompany:
        raise
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    gaap = facts.get("facts", {}).get("us-gaap")
    if not gaap:
        fail(f"No US-GAAP facts for {ticker} (IFRS / foreign filers are not supported yet)")

    series, tags, filed = {}, {}, {}
    for key, (statement, concepts) in TAXONOMY.items():
        tag, dated = edgar._annual_filed(gaap, concepts, _unit(key), flow=statement != BALANCE)
        if dated:
            series[key], tags[key] = {e: v for e, (_, v) in dated.items()}, tag
            if key in SHARE_BASED_KEYS:
                filed[key] = {e: f for e, (f, _) in dated.items()}

    anchor = sorted(set(series.get("revenue", {})) | set(series.get("net_income", {})))
    if not anchor:
        fail(f"No annual revenue or net income found for {ticker}")
    ends = anchor[-years:]

    by_year = {e: {k: v[e] for k, v in series.items() if e in v} for e in ends}
    log.record("get_fundamentals", args,
               {"ticker": ticker, "cik": cik, "fiscal_year_end": ends[-1],
                "by_fiscal_year": by_year, "concepts_used": tags},
               source="sec_edgar", as_of_date=ends[-1])
    return {"ticker": ticker,
            "metrics": {k: [{"period_end": e, "value": v[e], "source_concept": tags[k],
                             **({"filed": filed[k][e]} if k in filed else {})}
                            for e in reversed(ends) if e in v]
                        for k, v in series.items() if any(e in v for e in ends)}}
