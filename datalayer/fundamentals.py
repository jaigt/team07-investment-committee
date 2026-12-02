"""get_fundamentals: annual SEC figures for every line item in Mosaic's taxonomy.

Returns the shape Mosaic's valuation engine reads:
    {"ticker": "AAPL", "metrics": {"revenue": [{"period_end": "2025-09-27", "value": ...}, ...], ...}}
with each series newest first, plus "ttm" (trailing-twelve-month parts), "sic"/"financial"
and the filer profile (accounting_standard, reporting_currency, annual_form, foreign_filer).
Real money in the reporting currency (US dollars for 10-K filers); per-share items per share;
share counts in shares. Foreign private issuers (20-F / 40-F, IFRS or US GAAP) are read in
their own reporting currency, with a narrower IFRS concept list (IFRS_TAXONOMY).

Per-share figures and share counts are returned as filed, with a "filed" date. The SEC
restates them for a stock split only in the years a later 10-K repeats, so an older year
can still be per pre-split share. The value analyst corrects that (split_adjust).

It reuses edgar.py's fetch, cache and annual-period selection; only the list of
XBRL tags is wider (datalayer/taxonomy.py, copied from Mosaic). Every call is logged.
"""
from __future__ import annotations

import re
from datetime import date

from common.sqlite_log import SqliteToolLog
from datalayer import edgar
from datalayer.prices import DataUnavailable
from datalayer.taxonomy import BALANCE, CASHFLOW, INCOME, PER_SHARE_KEYS, SHARE_COUNT_KEYS, TAXONOMY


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


def _unit(key: str, currency: str = "USD") -> str:
    return f"{currency}/shares" if key in PER_SHARE_KEYS else "shares" if key in SHARE_COUNT_KEYS else currency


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
        facts = edgar.with_predecessor(
            edgar._sec_json(edgar.FACTS_URL.format(cik=cik), f"sec_facts_{cik}", cache_dir), cik, cache_dir)
    except NotACompany:
        raise
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    namespaces = facts.get("facts", {})
    gaap, ifrs = namespaces.get("us-gaap") or {}, namespaces.get("ifrs-full") or {}
    if not gaap and not ifrs:
        fail(f"No US-GAAP or IFRS facts for {ticker}")

    profile = {"accounting_standard": "us-gaap", "reporting_currency": "USD", "annual_form": "10-K",
               "foreign_filer": False}
    series, tags, filed = _extract(gaap, TAXONOMY, "USD", ("10-K",))
    # A foreign private issuer files annual reports on 20-F or 40-F, under IFRS or US GAAP, in its
    # own reporting currency. A company can have both kinds of history (it switched forms), so the
    # one with the later annual period is used.
    for standard, ns, taxonomy in (("ifrs-full", ifrs, IFRS_TAXONOMY), ("us-gaap", gaap, TAXONOMY)):
        currency, form = reporting_currency(ns, taxonomy)
        if not currency:
            continue
        found = _extract(ns, taxonomy, currency, FOREIGN_FORMS)
        if _anchor(found[0]) and (not _anchor(series) or _anchor(found[0])[-1] > _anchor(series)[-1]):
            series, tags, filed = found
            profile = {"accounting_standard": standard, "reporting_currency": currency,
                       "annual_form": form, "foreign_filer": True}
            break
    anchor = _anchor(series)
    if not anchor:
        fail(f"No annual revenue or net income found for {ticker}")
    ends = anchor[-years:]

    by_year = {e: {k: v[e] for k, v in series.items() if e in v} for e in ends}
    ttm = {}
    if "eps_diluted" in tags and not profile["foreign_filer"]:
        parts = ttm_parts(gaap.get(tags["eps_diluted"], {}).get("units", {}).get("USD/shares", []), ends[-1])
        if parts:
            ttm["eps_diluted"] = parts
    sic = edgar.get_sic(cik, cache_dir)
    log.record("get_fundamentals", args,
               {"ticker": ticker, "cik": cik, "fiscal_year_end": ends[-1],
                "by_fiscal_year": by_year, "concepts_used": tags, "ttm": ttm,
                "sic": sic, "financial": edgar.is_financial_sic(sic), **profile},
               source="sec_edgar", as_of_date=ends[-1])
    return {"ticker": ticker, "sic": sic, "financial": edgar.is_financial_sic(sic), **profile,
            "metrics": {k: [{"period_end": e, "value": v[e], "source_concept": tags[k],
                             **({"filed": filed[k][e]} if k in filed else {})}
                            for e in reversed(ends) if e in v]
                        for k, v in series.items() if any(e in v for e in ends)},
            "ttm": ttm}


FOREIGN_FORMS = ("20-F", "40-F")

# Mosaic's canonical keys mapped to ifrs-full concepts. Debt and share counts are left out on
# purpose: IFRS splits borrowings over several concepts that are easy to half-count, and no
# price-based figure is computed for these filers, so a share count has no use.
IFRS_TAXONOMY = {
    "revenue": (INCOME, ["Revenue", "RevenueFromContractsWithCustomers"]),
    "cost_of_revenue": (INCOME, ["CostOfSales"]),
    "gross_profit": (INCOME, ["GrossProfit"]),
    "operating_income": (INCOME, ["ProfitLossFromOperatingActivities"]),
    "pretax_income": (INCOME, ["ProfitLossBeforeTax"]),
    "income_tax": (INCOME, ["IncomeTaxExpenseContinuingOperations"]),
    "net_income": (INCOME, ["ProfitLossAttributableToOwnersOfParent", "ProfitLoss"]),
    "eps_basic": (INCOME, ["BasicEarningsLossPerShare"]),
    "eps_diluted": (INCOME, ["DilutedEarningsLossPerShare"]),
    "rd_expense": (INCOME, ["ResearchAndDevelopmentExpense"]),
    "total_assets": (BALANCE, ["Assets"]),
    "current_assets": (BALANCE, ["CurrentAssets"]),
    "cash_and_equivalents": (BALANCE, ["CashAndCashEquivalents"]),
    "total_liabilities": (BALANCE, ["Liabilities"]),
    "current_liabilities": (BALANCE, ["CurrentLiabilities"]),
    "total_equity": (BALANCE, ["EquityAttributableToOwnersOfParent", "Equity"]),
    "operating_cash_flow": (CASHFLOW, ["CashFlowsFromUsedInOperatingActivities"]),
    "capex": (CASHFLOW, ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                         "PurchaseOfPropertyPlantAndEquipment"]),
}


def _extract(ns: dict, taxonomy: dict, currency: str, forms: tuple[str, ...]):
    series, tags, filed = {}, {}, {}
    for key, (statement, concepts) in taxonomy.items():
        tag, dated = edgar._annual_filed(ns, concepts, _unit(key, currency), flow=statement != BALANCE,
                                         forms=forms)
        if dated:
            series[key], tags[key] = {e: v for e, (_, v) in dated.items()}, tag
            if key in SHARE_BASED_KEYS:
                filed[key] = {e: f for e, (f, _) in dated.items()}
    return series, tags, filed


def _anchor(series: dict) -> list[str]:
    return sorted(set(series.get("revenue", {})) | set(series.get("net_income", {})))


def reporting_currency(ns: dict, taxonomy: dict) -> tuple[str | None, str | None]:
    """(currency, form) a foreign filer reports revenue and net income in on its 20-F or 40-F.
    The currency with the most distinct full-year periods wins, so a one-year US-dollar
    convenience translation, quarterly figures, or one period repeated across filings do
    not displace the reporting currency."""
    periods, forms = {}, {}
    for key in ("revenue", "net_income"):
        for concept in taxonomy[key][1]:
            for unit, entries in ns.get(concept, {}).get("units", {}).items():
                if not re.fullmatch(r"[A-Z]{3}", unit):
                    continue
                for e in entries:
                    form = str(e.get("form", ""))
                    if (form.startswith(FOREIGN_FORMS) and e.get("start") and e.get("end")
                            and 350 <= _days(e["start"], e["end"]) <= 380):
                        periods.setdefault(unit, set()).add((key, e["start"], e["end"]))
                        forms.setdefault(form[:4], set()).add((key, e["start"], e["end"]))
    if not periods:
        return None, None
    return (max(periods, key=lambda u: len(periods[u])), max(forms, key=lambda f: len(forms[f])))


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _latest_filed(entries: list[dict]) -> dict | None:
    """Same choice as the annual extraction (edgar.filing_rank, a full tie to the later fact)."""
    best = None
    for e in entries:
        if best is None or edgar.filing_rank(e) >= edgar.filing_rank(best):
            best = e
    return best


def ttm_parts(entries: list[dict], fy_end: str) -> list[dict] | None:
    """The three facts behind a trailing-twelve-month figure for a flow, newest quarter first:
    the fiscal year ending fy_end, the current year-to-date from the latest 10-Q, and the same
    year-to-date a year earlier. TTM = fiscal_year + year_to_date - prior_year_to_date.

    Facts are picked by their start and end dates, not by fp/fy: the SEC labels a 10-Q's
    prior-year comparative with the filing's fiscal period (MSFT's Jul-Sep 2025 quarter is
    tagged "Q1 2027" in its 2027 10-Q). None when the latest filing is the 10-K itself, or
    when a year-to-date or its comparative is missing."""
    dated = [e for e in entries if e.get("start") and e.get("end")]
    fy = _latest_filed([e for e in dated if e["end"] == fy_end and str(e.get("form", "")).startswith("10-K")
                        and 350 <= _days(e["start"], e["end"]) <= 380])
    if not fy:
        return None
    ytds = [e for e in dated if str(e.get("form", "")).startswith("10-Q") and e["end"] > fy_end
            and 0 < _days(fy_end, e["start"]) <= 4 and _days(e["start"], e["end"]) < 350]
    if not ytds:
        return None
    ytd = _latest_filed([e for e in ytds if e["end"] == max(x["end"] for x in ytds)])
    length = _days(ytd["start"], ytd["end"])
    prior = _latest_filed([e for e in dated if abs(_days(fy["start"], e["start"])) <= 3
                           and abs(_days(e["end"], ytd["end"]) - 364) <= 7
                           and abs(_days(e["start"], e["end"]) - length) <= 7])
    if not prior:
        return None
    return [{"part": name, "start": e["start"], "end": e["end"], "value": float(e["val"]),
             "form": e.get("form"), "filed": e.get("filed", "")}
            for name, e in (("year_to_date", ytd), ("prior_year_to_date", prior), ("fiscal_year", fy))]


def ttm_value(parts: list[dict]) -> float:
    by = {p["part"]: p["value"] for p in parts}
    return by["fiscal_year"] + by["year_to_date"] - by["prior_year_to_date"]
