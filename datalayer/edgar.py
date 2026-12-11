"""EDGAR: ticker->CIK lookup, get_filings, get_financials (US-GAAP SEC filers only)."""
from __future__ import annotations
import json
import os
import time
from datetime import date

from datalayer.cache import as_of, cache_path

import pandas as pd
import requests
from dotenv import load_dotenv

from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable

load_dotenv()
CACHE_DIR = os.path.join("data", "cache")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
# XOM redomiciled in July 2026. Its predecessor filed the earlier annual reports.
ANNUAL_PREDECESSORS = {"0002115436": "0000034088"}

# name: (candidate us-gaap tags, unit, is_flow_over_a_year)
CONCEPTS = {
    "revenue": (["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                 "RevenueFromContractWithCustomerIncludingAssessedTax",
                 "SalesRevenueNet"], "USD", True),
    "net_income": (["NetIncomeLoss", "ProfitLoss"], "USD", True),
    "operating_income": (["OperatingIncomeLoss"], "USD", True),
    "operating_cash_flow": (["NetCashProvidedByUsedInOperatingActivities"], "USD", True),
    "capex": (["PaymentsToAcquirePropertyPlantAndEquipment",
               "PaymentsToAcquireProductiveAssets"], "USD", True),
    "total_assets": (["Assets"], "USD", False),
    "equity": (["StockholdersEquity",
                "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
               "USD", False),
    "eps_diluted": (["EarningsPerShareDiluted"], "USD/shares", True),
}


def _headers() -> dict:
    ua = os.getenv("SEC_USER_AGENT")
    if not ua or ua.startswith("Your Name"):
        raise DataUnavailable("SEC_USER_AGENT is not set in .env (EDGAR needs a real name and email)")
    return {"User-Agent": ua}


def _sec_json(url: str, cache_name: str, cache_dir: str = CACHE_DIR) -> dict:
    """GET a SEC JSON document, cached per day."""
    path = cache_path(cache_dir, cache_name, "json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    r = requests.get(url, headers=_headers(), timeout=60)
    if r.status_code == 404:
        raise DataUnavailable(f"SEC has no data at {url}")
    r.raise_for_status()
    data = r.json()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    time.sleep(0.15)   # stay well under the SEC's 10 requests/second limit
    return data


def get_company(ticker: str, cache_dir: str = CACHE_DIR) -> dict:
    """{"cik": zero-padded CIK, "title": the SEC's name for the filer}."""
    data = _sec_json(TICKERS_URL, "sec_tickers", cache_dir)
    t = ticker.upper().replace(".", "-")
    for row in data.values():
        if row["ticker"].upper() == t:
            return {"cik": f"{int(row['cik_str']):010d}", "title": row.get("title", "")}
    raise DataUnavailable(f"Ticker {ticker} not found in the SEC ticker list (not an SEC filer?)")


def get_cik(ticker: str, cache_dir: str = CACHE_DIR) -> str:
    return get_company(ticker, cache_dir)["cik"]


def get_sic(cik: str, cache_dir: str = CACHE_DIR) -> int | None:
    """The filer's SIC industry code from its submissions JSON (the file get_filings reads).
    None when it cannot be read or is blank; callers treat that as "not known"."""
    try:
        sub = _sec_json(SUBMISSIONS_URL.format(cik=cik), f"sec_submissions_{cik}", cache_dir)
        return int(sub["sic"]) if str(sub.get("sic") or "").isdigit() else None
    except Exception:
        return None


def is_financial_sic(sic: int | None) -> bool:
    """SIC 6000-6799: banks, credit, brokers, insurers, real estate and holding companies."""
    return sic is not None and 6000 <= sic <= 6799


def with_predecessor(facts: dict, cik: str, cache_dir: str = CACHE_DIR) -> dict:
    """facts with the predecessor filer's facts added, for a CIK in ANNUAL_PREDECESSORS. The new
    registrant has only its own 10-Qs, so annual figures and the fiscal-year leg of a trailing
    twelve months come from the old CIK. Raises what _sec_json raises."""
    old = ANNUAL_PREDECESSORS.get(cik)
    if not old:
        return facts
    merged = {ns: {tag: {**body, "units": {u: list(es) for u, es in body.get("units", {}).items()}}
                   for tag, body in tags.items()}
              for ns, tags in facts.get("facts", {}).items()}
    for ns, tags in _sec_json(FACTS_URL.format(cik=old), f"sec_facts_{old}", cache_dir).get("facts", {}).items():
        for tag, body in tags.items():
            units = merged.setdefault(ns, {}).setdefault(tag, {"units": {}}).setdefault("units", {})
            for unit, entries in body.get("units", {}).items():
                units[unit] = list(entries) + units.get(unit, [])
    return {**facts, "facts": merged}


def _failer(log: SqliteToolLog, tool: str, args: dict):
    def fail(msg: str):
        log.record(tool, args, None, source="sec_edgar", status="error", error=msg)
        raise DataUnavailable(msg)
    return fail


def get_filings(ticker: str, forms=("10-K", "10-Q", "8-K"), limit: int = 10,
                log: SqliteToolLog | None = None, cache_dir: str = CACHE_DIR) -> list[dict]:
    """Most recent filings of the given forms, newest first, with document links."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "forms": list(forms), "limit": limit}
    fail = _failer(log, "get_filings", args)
    try:
        cik = get_cik(ticker, cache_dir)
        sub = _sec_json(SUBMISSIONS_URL.format(cik=cik), f"sec_submissions_{cik}", cache_dir)
        recent = sub["filings"]["recent"]
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    matches = []
    for i, form in enumerate(recent["form"]):
        if form in forms:
            acc = recent["accessionNumber"][i]
            matches.append({
                "form": form,
                "filing_date": recent["filingDate"][i],
                "report_date": recent["reportDate"][i] or None,
                "url": (f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                        f"{acc.replace('-', '')}/{recent['primaryDocument'][i]}"),
            })
    if not matches:
        fail(f"No {'/'.join(forms)} filings found for {ticker}")

    out = {"ticker": ticker, "cik": cik, "n_filings": min(len(matches), limit),
           "filings": matches[:limit]}
    seen = set()
    for m in matches:
        if m["form"] not in seen:
            seen.add(m["form"])
            out[f"latest_{m['form'].lower().replace('-', '')}_date"] = m["filing_date"]
    log.record("get_filings", args, out, source="sec_edgar",
               as_of_date=as_of().isoformat())
    return matches[:limit]


def _annual(gaap: dict, tags: list[str], unit: str, flow: bool):
    """Annual (10-K) values by period end for the best-matching tag."""
    tag, best = _annual_filed(gaap, tags, unit, flow)
    return tag, {k: v[1] for k, v in best.items()}


def filing_rank(e: dict) -> tuple[str, bool]:
    """Which of two facts for the same period wins: the later filing, and on the same day the
    amendment (10-K/A, 10-Q/A). Callers let a full tie go to the later fact in the list, so
    every reader of companyfacts picks the same figure."""
    return e.get("filed", ""), str(e.get("form", "")).endswith("/A")


def _annual_filed(gaap: dict, tags: list[str], unit: str, flow: bool, forms: tuple[str, ...] = ("10-K",)):
    """Like _annual, but each value comes with the date it was filed: {period_end: (filed, value)}.
    forms: the annual report forms to read (foreign filers use 20-F or 40-F)."""
    best_tag, best = None, {}
    for tag in tags:
        entries = gaap.get(tag, {}).get("units", {}).get(unit, [])
        series, ranks = {}, {}
        for e in entries:
            if not str(e.get("form", "")).startswith(forms) or not e.get("end"):
                continue
            if flow:
                if not e.get("start"):
                    continue
                days = (date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])).days
                if not 350 <= days <= 380:      # full fiscal years only
                    continue
            elif e.get("start"):
                continue
            if e["end"] not in ranks or filing_rank(e) >= ranks[e["end"]]:   # latest filing wins (restatements)
                series[e["end"]], ranks[e["end"]] = (e.get("filed", ""), float(e["val"])), filing_rank(e)
        if series and (not best or max(series) > max(best)):
            best_tag, best = tag, series
    return best_tag, best


def _num(x):
    return None if pd.isna(x) else float(x)


def get_financials(ticker: str, years: int = 4, log: SqliteToolLog | None = None,
                   cache_dir: str = CACHE_DIR) -> pd.DataFrame:
    """Annual figures in real dollars, one row per fiscal year end (oldest first).
    capex is reported as a positive payment. EPS is dollars per share."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "years": years}
    fail = _failer(log, "get_financials", args)
    try:
        cik = get_cik(ticker, cache_dir)
        facts = _sec_json(FACTS_URL.format(cik=cik), f"sec_facts_{cik}", cache_dir)
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    gaap = facts.get("facts", {}).get("us-gaap")
    if not gaap:
        fail(f"No US-GAAP facts for {ticker} (IFRS / foreign filers are not supported yet)")

    series, tags = {}, {}
    for name, (cands, unit, flow) in CONCEPTS.items():
        tags[name], series[name] = _annual(gaap, cands, unit, flow)

    anchor = sorted(set(series["revenue"]) | set(series["net_income"]))
    if not anchor and cik in ANNUAL_PREDECESSORS:
        cik = ANNUAL_PREDECESSORS[cik]
        try:
            facts = _sec_json(FACTS_URL.format(cik=cik), f"sec_facts_{cik}", cache_dir)
            gaap = facts["facts"]["us-gaap"]
        except Exception as exc:
            fail(f"{type(exc).__name__}: {exc}")
        for name, (cands, unit, flow) in CONCEPTS.items():
            tags[name], series[name] = _annual(gaap, cands, unit, flow)
        anchor = sorted(set(series["revenue"]) | set(series["net_income"]))
    if not anchor:
        fail(f"No annual revenue or net income found for {ticker}")
    ends = anchor[-years:]
    df = pd.DataFrame({n: [series[n].get(e) for e in ends] for n in CONCEPTS},
                      index=pd.to_datetime(ends))
    df.index.name = "fiscal_year_end"

    latest = df.iloc[-1]
    fy_end = df.index[-1].strftime("%Y-%m-%d")
    raw = {"ticker": ticker, "cik": cik, "fiscal_year_end": fy_end,
           **{n: _num(latest[n]) for n in CONCEPTS}}
    prior = df.iloc[-2] if len(df) > 1 else None
    if prior is not None:
        raw["prior_fiscal_year_end"] = df.index[-2].strftime("%Y-%m-%d")
        for n in ("revenue", "net_income", "operating_income", "operating_cash_flow"):
            raw[f"prior_{n}"] = _num(prior[n])
    raw["concepts_used"] = tags
    log.record("get_financials", args, raw, source="sec_edgar", as_of_date=fy_end)

    rev, ni, oi = raw["revenue"], raw["net_income"], raw["operating_income"]
    ocf, capex = raw["operating_cash_flow"], raw["capex"]
    derived = {"ticker": ticker, "fiscal_year_end": fy_end}
    prev_rev = raw.get("prior_revenue")
    if rev and prev_rev:
        derived["revenue_growth"] = rev / prev_rev - 1
    if rev and ni is not None:
        derived["net_margin"] = ni / rev
    if rev and oi is not None:
        derived["operating_margin"] = oi / rev
    if ocf is not None and capex is not None:
        derived["free_cash_flow"] = ocf - capex
    log.record("financial_ratios", args, derived, source="agent",
               as_of_date=fy_end, derived=True)
    return df
