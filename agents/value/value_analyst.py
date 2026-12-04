"""Value analyst: is it cheap against its own history and its peers?

    value_analyst(req, log) -> Finding          # the specialist the lead calls
    value_snapshot(ticker, log, run_id) -> dict # one ticker; logged as a derived row
    compute_metrics(fin, closes) -> dict        # pure math, no I/O

Python computes every number. Annual figures and the trailing-twelve-month EPS
come from SEC filings (datalayer.fundamentals), prices from yfinance (datalayer.prices).
Everything in the Finding's summary is in the logged value_snapshot row.

Built on Mosaic (mosaic_engine.py, copied unchanged): per-year margins, returns,
leverage and free cash flow, growth trends, and the price multiples (EV/EBITDA,
P/FCF, P/S, FCF yield) come from its engine. Added here: P/E against the
company's own history and against peers, the view, the wording and the logging.
Mosaic's DCF is computed by the engine but not reported.

The headline and peer P/Es use trailing-twelve-month diluted EPS when the latest
10-Q gives it, else the latest fiscal year's; past P/Es are fiscal-year-end close
over that year's EPS. Financial companies (SIC 6000-6799) get price-to-book and
return on equity in place of the cash-flow, EV and debt items. Foreign filers
(20-F / 40-F) get no price-based figure at all, nor does a company whose latest
reported period ended more than STALE_DAYS before the latest price; funds get no valuation.

Known limits:
- Peers come from data/peer_groups.json, a hand-written list.
- Market cap and price-to-book use the share count at the last fiscal year end, and
  price-to-book uses total shareholders' equity (preferred stock included).
- Past closes are dividend-adjusted when the cached price frame has no Dividends
  column (files cached before that column was kept); history_closes_dividend_adjusted says so.
- A company is treated as non-financial when its SEC submissions file cannot be read.
- Funds are recognised by a short list of tickers and by fund words in the SEC name.
- The IFRS concept list (datalayer.fundamentals.IFRS_TAXONOMY) has not been checked
  against a real IFRS filing.
"""
from __future__ import annotations

import json
import pathlib
import re
import statistics
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from common import sqlite_log
from common.contract import Finding, Request
from datalayer.fundamentals import NotACompany, get_fundamentals, ttm_value
from datalayer.prices import DataUnavailable, as_of_wrds_day, get_prices, splits_in, unadjusted_closes
import mosaic_engine as engine
from datalayer.holdings import about_own_holdings
from datalayer.taxonomy import PER_SHARE_KEYS, SHARE_COUNT_KEYS

_PEER_FILE = pathlib.Path(__file__).parents[2] / "data" / "peer_groups.json"
BAND = 0.10        # a P/E within 10% of the benchmark counts as "in line"
MAX_PEERS = 4
# Latest reported period older than this before the latest price: no P/E or other multiple.
# A filer that is up to date is at most about 16 months behind (12-month year plus up to
# 4 months to file a 20-F; 60-90 days for a 10-K); 18 months leaves room for a late or
# extended filing and still catches a company whose filings stopped or were not read.
STALE_DAYS = 548
MAX_TICKERS = 3    # a question comparing companies gets at most this many snapshots; the rest are named as left out
# Figures the data layer does not have. A question about one of them gets this sentence and no figure.
NOT_PROVIDED = {
    "dividend yield": "The valuation data does not provide dividend yield.",
    "market share": "The valuation data does not provide market-share figures.",
}
# Anything else in the question the analyst can answer, so it also gets a valuation: one group per
# kind of statement the summary can make. Bare "income", "ratio" and "cash" are left out because
# "dividend income", "payout ratio" and "cash dividend" are dividend questions.
_ANSWERABLE = re.compile(
    r"cheap|expensive|pricey|valu|worth|over-?priced|under-?priced|\bbuy\b|invest"            # the view
    r"|p/e|\bpe\b|p/b|p/s|p/fcf|price[- ]to|multiple|ebitda|enterprise value|\bev\b"          # multiples
    r"|earnings|\beps\b|trailing|\bttm\b|net income|operating income|profit|\bloss"           # earnings
    r"|revenue|sales|growth|growing|margin"                                                   # growth, margins
    r"|cash flow|\bfcf\b|capex|capital spending|capital expenditure"                          # cash flow
    r"|\bbook\b|return on|\broe\b|\broic\b"                                                   # book value, returns
    r"|debt|leverage|balance sheet|net cash|quality|fundamental|financials|health"            # balance sheet, checks
    r"|compar|versus|\bvs\b|peers?\b|competitors?|rivals?")                                   # comparisons


def _div(a, b):
    return a / b if a is not None and b else None


def _clean(x):
    return None if x is None or pd.isna(x) else float(x)


def split_adjust(fin: dict, splits: list[tuple[str, float]]) -> list[str]:
    """Put per-share figures and share counts filed before a split on today's share basis, in place.

    Prices from yfinance are already split-adjusted, but EDGAR keeps a figure as filed unless a
    later 10-K repeats the year. NVDA's fiscal 2022 EPS is still 3.85 per pre-split share, which
    read as a P/E of 6 instead of 59. The trailing-twelve-month parts are adjusted the same way,
    each by its own filing date. Returns the fiscal year ends that were changed."""
    def factor(r):
        f = 1.0
        for day, ratio in splits:
            if r.get("filed") and r["filed"] < day:
                f *= ratio
        return f

    changed = set()
    for key, rows in fin["metrics"].items():
        if key not in PER_SHARE_KEYS and key not in SHARE_COUNT_KEYS:
            continue
        for r in rows:
            f = factor(r)
            if f != 1.0:
                r["value"] = r["value"] / f if key in PER_SHARE_KEYS else r["value"] * f
                changed.add(r["period_end"])
    for key, parts in (fin.get("ttm") or {}).items():
        if key in PER_SHARE_KEYS:
            for r in parts:
                r["value"] = r["value"] / factor(r)
    return sorted(changed)


def compute_metrics(fin: dict, closes: pd.Series | None) -> dict:
    """fin: Mosaic's financials shape (get_fundamentals). closes: daily closes, or None for a
    foreign filer, whose figures get no price-based multiple at all."""
    closes = closes.dropna().sort_index() if closes is not None else None
    pivot = engine.by_period(fin)
    m = engine.compute_metrics(fin)
    years = []
    for end in sorted(pivot):
        p, pp = pivot[end], m["per_period"][end]
        prev = years[-1] if years else {}
        eps = p.get("eps_diluted")
        ts = pd.Timestamp(end)
        close = _clean(closes.asof(ts)) if closes is not None and len(closes) and ts >= closes.index[0] else None
        years.append({
            "fiscal_year_end": end,
            "revenue": p.get("revenue"), "net_income": p.get("net_income"), "eps_diluted": eps,
            "free_cash_flow": pp["fcf"],
            "operating_cash_flow": p.get("operating_cash_flow"), "capex": p.get("capex"),
            "net_margin": pp["net_margin"], "operating_margin": pp["operating_margin"],
            "roe": pp["roe"], "roic": pp["roic_approx"],
            "net_debt": pp["net_debt"], "net_debt_to_ebitda": pp["net_debt_to_ebitda"],
            "capex_coverage": _div(p.get("operating_cash_flow"), p.get("capex")),
            "revenue_growth": _growth(p.get("revenue"), prev.get("revenue")),
            "net_income_growth": _growth(p.get("net_income"), prev.get("net_income")),
            "fcf_growth": _growth(pp["fcf"], prev.get("free_cash_flow")),
            "close": close,
            "pe": close / eps if close and eps and eps > 0 else None,
        })

    last, first = years[-1], years[0]
    price = float(closes.iloc[-1]) if closes is not None else None
    eps_fy = last["eps_diluted"]
    parts = (fin.get("ttm") or {}).get("eps_diluted")
    eps_ttm = ttm_value(parts) if parts else None
    eps, basis = (eps_ttm, "ttm") if eps_ttm is not None else (eps_fy, "fiscal_year")
    period_end = parts[0]["end"] if parts else last["fiscal_year_end"]
    age = (closes.index[-1] - pd.Timestamp(period_end)).days if closes is not None else None
    stale = age is not None and age > STALE_DAYS
    priced = None if stale else price      # stale figures get no price-based multiple
    pe = priced / eps if priced and eps and eps > 0 else None
    latest = pivot[last["fiscal_year_end"]]
    shares = latest.get("shares_outstanding") or latest.get("shares_diluted")
    shares_estimated = not shares
    if shares_estimated:      # no share count tagged: back it out of net income and diluted EPS
        est = _div(last["net_income"], eps_fy) if eps_fy else None
        shares = est if est and est > 0 else None
    multiples = dict(engine.compute_valuation(fin, price=priced, shares_outstanding=shares)["multiples"])
    multiples.pop("pe", None)   # ours is price / diluted EPS, so the history and peer P/Es use one definition
    past_pes = [y["pe"] for y in years if y["pe"] is not None]
    pe_median = statistics.median(past_pes) if len(past_pes) >= 2 else None
    prior_growth = years[-2]["revenue_growth"] if len(years) > 1 else None

    financial = bool(fin.get("financial"))
    if financial:   # a bank's debt and cash flows are its business: EV, EBITDA and FCF multiples do not apply
        for k in ("enterprise_value", "ev_ebitda", "p_fcf", "fcf_yield", "p_s"):
            multiples.pop(k, None)
    equity = latest.get("total_equity")
    mcap = multiples.get("market_cap")

    checks = {
        "profitable": _test(last["net_income"], lambda v: v > 0),
        "positive_fcf": _test(last["free_cash_flow"], lambda v: v > 0),
        "roe_at_least_10pct": _test(last["roe"], lambda v: v >= 0.10),
        "revenue_growing": _test(last["revenue_growth"], lambda v: v > 0),
        "net_margin_not_falling": _test(_sub(last["net_margin"], first["net_margin"]) if len(years) > 1 else None,
                                        lambda v: v >= 0),
    }
    if financial:
        del checks["positive_fcf"]
    known = [v for v in checks.values() if v is not None]
    return {
        "financial": financial,
        "sic": fin.get("sic"),
        "price_to_book": mcap / equity if mcap and equity and equity > 0 else None,
        "book_value": equity,
        "foreign_filer": bool(fin.get("foreign_filer")),
        "reporting_currency": fin.get("reporting_currency", "USD"),
        "accounting_standard": fin.get("accounting_standard", "us-gaap"),
        "annual_form": fin.get("annual_form", "10-K"),
        "as_of": closes.index[-1].strftime("%Y-%m-%d") if closes is not None else last["fiscal_year_end"],
        "price": price,
        "pe": pe,
        "pe_basis": basis,               # "ttm" or "fiscal_year": which diluted EPS the headline P/E uses
        "eps_used": eps,
        "eps_ttm": eps_ttm,
        "ttm_period_end": parts[0]["end"] if parts else None,
        "pe_fiscal_year": priced / eps_fy if priced and eps_fy and eps_fy > 0 else None,
        "stale_financials": stale,
        "financials_age_days": age,      # latest price date minus the end of the latest period used
        "earnings_negative": bool(eps is not None and eps <= 0),
        "pe_history_median": pe_median,
        "pe_history_years": len(past_pes),
        "pe_vs_history": pe / pe_median - 1 if pe and pe_median else None,
        "shares": shares, "shares_estimated": shares_estimated,
        "market_cap": multiples.get("market_cap"),
        "enterprise_value": multiples.get("enterprise_value"),
        "ev_ebitda": multiples.get("ev_ebitda"),
        "p_fcf": multiples.get("p_fcf"),
        "p_s": multiples.get("p_s"),
        "fcf_yield": multiples.get("fcf_yield"),
        "revenue_cagr": m["trends"].get("revenue_cagr"),
        "revenue_growth_change": _sub(last["revenue_growth"], prior_growth),
        "net_margin_change": _sub(last["net_margin"], first["net_margin"]) if len(years) > 1 else None,
        "margin_span_years": len(years) - 1,
        "quality_passed": sum(known), "quality_checks": len(known), "quality_detail": checks,
        "latest": last,
        "years": years,
    }


def _growth(new, old):
    return new / old - 1 if new is not None and old and old > 0 else None


def _sub(a, b):
    return a - b if a is not None and b is not None else None


def _test(v, pred):
    return None if v is None else bool(pred(v))


def peers_of(ticker: str) -> list[str]:
    groups = json.loads(_PEER_FILE.read_text())["groups"]
    for members in groups.values():
        if ticker in members:
            return [m for m in members if m != ticker][:MAX_PEERS]
    return []


def _peer_pe(ticker: str, log) -> tuple[float, str] | None:
    """(P/E, "ttm" or "fiscal_year"), on trailing-twelve-month EPS when the filings give it."""
    try:
        fin = get_fundamentals(ticker, years=1, log=log)
        if fin.get("foreign_filer"):
            return None     # EPS in another currency and per ordinary share, against a US price
        prices = as_of_wrds_day(get_prices(ticker, period="5y", log=log, source="yahoo"), ticker)
    except DataUnavailable:
        return None
    latest = (fin["metrics"].get("eps_diluted") or [{}])[0]
    parts = (fin.get("ttm") or {}).get("eps_diluted") or []
    filed = min([r.get("filed") or "9999" for r in [latest, *parts]])
    if filed < prices.index[0].strftime("%Y-%m-%d"):
        return None     # a split between the filing and the first price would go unseen
    closes = prices["Close"].dropna()
    period_end = parts[0]["end"] if parts else latest.get("period_end")
    if not period_end or (closes.index[-1] - pd.Timestamp(period_end)).days > STALE_DAYS:
        return None
    split_adjust(fin, splits_in(prices))
    eps, basis = (ttm_value(parts), "ttm") if parts else (latest.get("value"), "fiscal_year")
    return (float(closes.iloc[-1]) / eps, basis) if eps and eps > 0 else None


def value_snapshot(ticker: str, log, run_id: str, with_peers: bool = True, peer_cache: dict | None = None) -> dict:
    """Compute and log one ticker's valuation. Raises DataUnavailable (already logged by the data layer)."""
    sqlite_log.use_run(run_id)   # the data layer logs under the current run, not an explicit run_id
    fin = get_fundamentals(ticker, years=5, log=log)
    if fin.get("foreign_filer"):
        # The US price is for an ADR or a share quoted in dollars against accounts in another
        # currency and share count, so no price is read and no multiple is computed.
        out = {"ticker": ticker, **compute_metrics(fin, None), "split_adjusted_years": [],
               "history_closes_dividend_adjusted": None}
    else:
        # Yahoo for the dividend and split columns; in WRDS mode cut at the extract's last day, so the P/E is
        # priced on the same day as the technical and risk figures in the answer.
        prices = as_of_wrds_day(get_prices(ticker, period="5y", log=log, source="yahoo"), ticker)
        adjusted = split_adjust(fin, splits_in(prices))
        raw = unadjusted_closes(prices)
        out = {"ticker": ticker, **compute_metrics(fin, prices["Close"] if raw is None else raw),
               "split_adjusted_years": adjusted, "history_closes_dividend_adjusted": raw is None}

    out["peers"], out["peer_pes"], out["peer_median_pe"], out["pe_vs_peers"] = [], {}, None, None
    out["peer_pe_basis"] = {}
    if with_peers and not out["foreign_filer"] and not out["stale_financials"]:
        out["peers"] = peers_of(ticker)
        if peer_cache is None:
            pes = {p: _peer_pe(p, log) for p in out["peers"]}
        else:      # a portfolio sweep: one peer P/E per ticker, however many holdings share the peer
            for p in out["peers"]:
                if p not in peer_cache:
                    peer_cache[p] = _peer_pe(p, log)
            pes = {p: peer_cache[p] for p in out["peers"]}
        out["peer_pes"] = {p: v[0] for p, v in pes.items() if v is not None}
        out["peer_pe_basis"] = {p: v[1] for p, v in pes.items() if v is not None}
        if len(out["peer_pes"]) >= 2:
            out["peer_median_pe"] = statistics.median(out["peer_pes"].values())
            if out["pe"]:
                out["pe_vs_peers"] = out["pe"] / out["peer_median_pe"] - 1

    row = log.record("value_snapshot", {"ticker": ticker}, out, run_id=run_id,
                     source="agent", as_of_date=out["as_of"], derived=True)
    out["row_id"] = row["id"]
    return out


def view(snap: dict) -> tuple[str, float]:
    """Stance and confidence from the two P/E comparisons. Cheaper than a benchmark by
    more than BAND is one vote bullish, pricier is one vote bearish."""
    votes = [(-1 if d > BAND else 1 if d < -BAND else 0)
             for d in (snap["pe_vs_history"], snap["pe_vs_peers"]) if d is not None]
    if not votes:
        return "neutral", 0.3
    score = sum(votes)
    stance = "bullish" if score > 0 else "bearish" if score < 0 else "neutral"
    return stance, {0: 0.5, 1: 0.6, 2: 0.8}[abs(score)] - (0.1 if len(votes) == 1 else 0.0)


# --- wording. Numbers are rounded half-up, the same way the fact checker rounds, so
# --- a figure written here always matches the logged value it came from.

def _r(x: float, decimals: int) -> str:
    return str(Decimal(repr(x)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def _pct(x: float, decimals: int = 1) -> str:
    return _r(abs(x) * 100, decimals) + "%"


def _signed_pct(x: float) -> str:
    return ("-" if x < 0 else "") + _pct(x)


def _money(x: float, currency: str = "USD") -> str:
    """$1.2 billion, or TWD 1.2 billion in another reporting currency. The fact checker matches
    the number and its scale word, not the currency, so the code here is the only currency check."""
    sign = "$" if currency == "USD" else f"{currency} "
    for scale, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if abs(x) >= scale:
            return f"{sign}{_r(abs(x) / scale, 2)} {word}"
    return f"{sign}{_r(abs(x), 0)}"


def _moved(x: float, up: str, down: str) -> str:
    return up if x >= 0 else down


def _peer_basis(basis: dict) -> str:
    ttm = [p for p, b in basis.items() if b == "ttm"]
    fy = [p for p, b in basis.items() if b != "ttm"]
    if not ttm:
        return " on latest fiscal-year earnings"
    if not fy:
        return " on trailing-twelve-month earnings"
    return f" (trailing twelve months for {_and(ttm)}, latest fiscal year for {_and(fy)})"


def summarize(s: dict) -> str:
    t, last, out = s["ticker"], s["latest"], []
    ttm = s.get("pe_basis") == "ttm"
    if s.get("foreign_filer"):
        out.append(_foreign_line(s))
    elif s.get("stale_financials"):
        end = s["ttm_period_end"] or last["fiscal_year_end"]
        out.append(f"{t}'s latest reported period ended {end}, more than 18 months before the latest price "
                   f"({s['as_of']}), so I do not compute a P/E or other price multiples from it and give no "
                   f"cheap-or-expensive view; the figures below are from that period.")
    elif s["earnings_negative"]:
        when = (f"over the twelve months to {s['ttm_period_end']}" if ttm else "in its latest fiscal year")
        cents = _r(abs(s["eps_used"]), 2)
        if cents == "0.00":
            out.append(f"{t} broke even {when} (diluted EPS rounds to zero), so a P/E ratio is not meaningful.")
        else:
            out.append(f"{t} lost money {when} (diluted EPS of -${cents}), so a P/E ratio is not meaningful.")
    elif s["pe"]:
        if ttm:
            out.append(f"{t} trades at {_r(s['pe'], 1)}x its trailing-twelve-month diluted EPS of "
                       f"${_r(s['eps_used'], 2)} (the four quarters to {s['ttm_period_end']}).")
        else:
            out.append(f"{t} trades at {_r(s['pe'], 1)}x its latest fiscal-year earnings.")
        if s["pe_vs_history"] is not None:
            out.append(f"That is {_pct(s['pe_vs_history'], 0)} {_moved(s['pe_vs_history'], 'above', 'below')} "
                       f"its own median of {_r(s['pe_history_median'], 1)}x over the last {s['pe_history_years']} fiscal years.")
        if s["pe_vs_peers"] is not None:
            out.append(f"Its peers ({', '.join(s['peer_pes'])}) have a median P/E of {_r(s['peer_median_pe'], 1)}x"
                       f"{_peer_basis(s.get('peer_pe_basis') or {})}, "
                       f"so {t} is {_pct(s['pe_vs_peers'], 0)} {_moved(s['pe_vs_peers'], 'above', 'below')} them.")
        elif not s["peers"]:
            out.append(f"I have no peer group for {t}, so there is no peer comparison.")
        if s["pe_vs_history"] is not None and s["pe_vs_peers"] is not None:
            own, peer = (("cheap" if d < -BAND else "expensive" if d > BAND else "in line") for d in (s["pe_vs_history"], s["pe_vs_peers"]))
            w = lambda word: f"{word} {'with' if word == 'in line' else 'against'}"
            out.append(f"On P/E that reads as {w(own)} both its own history and its peers." if own == peer else
                       f"On P/E that reads as {w(own)} its own history and {w(peer)} its peers.")
    if last["revenue_growth"] is not None:
        g = f"Revenue {_moved(last['revenue_growth'], 'grew', 'fell')} {_pct(last['revenue_growth'])} in the latest fiscal year"
        if last["net_income"] is not None and last["net_income"] < 0:
            g += f" and the company made a net loss of {_money(last['net_income'], s.get('reporting_currency', 'USD'))}"
        elif last["net_income_growth"] is not None:
            g += (f" and net income {_moved(last['net_income_growth'], 'grew', 'fell')} "
                  f"{_pct(last['net_income_growth'])} to {_money(last['net_income'], s.get('reporting_currency', 'USD'))}")
        out.append(g + ".")
        if s["revenue_growth_change"] is not None:
            prior = s["years"][-2]["revenue_growth"]
            out.append(f"Revenue growth is {_moved(s['revenue_growth_change'], 'speeding up', 'slowing down')}: "
                       f"the year before it {_moved(prior, 'grew', 'fell')} {_pct(prior)}.")
    if last["net_margin"] is not None:
        m = f"Net margin is {_signed_pct(last['net_margin'])}"
        before = s["years"][-2]["net_margin"] if len(s["years"]) > 1 else None
        if before is not None and s["margin_span_years"] > 1:    # with one year of span, "earlier" below is the same figure
            m += f" ({_signed_pct(before)} the year before)"
        if s["net_margin_change"] is not None:
            n = s["margin_span_years"]
            m += (f", {_moved(s['net_margin_change'], 'up', 'down')} from {_signed_pct(s['years'][0]['net_margin'])} "
                  f"{n} fiscal year{'s' if n > 1 else ''} earlier")
        if last["operating_margin"] is not None:
            m += f"; operating margin is {_signed_pct(last['operating_margin'])}"
            earlier = [y["operating_margin"] for y in s["years"][-3:-1]]
            if len(earlier) == 2 and None not in earlier:   # the last three fiscal years, oldest first
                m += f" ({_signed_pct(earlier[0])} two years before and {_signed_pct(earlier[1])} the year before)"
        out.append(m + ".")
    if s.get("foreign_filer"):
        out += _roe_line(s)
        if not s.get("financial"):
            out += _cash_flow_lines(s)
    elif s.get("financial"):
        out += _financial_lines(s)
    else:
        out += _cash_flow_lines(s)
    labels = ", ".join(QUALITY_LABELS[k] for k in s["quality_detail"])
    out.append(f"It passes {s['quality_passed']} of {s['quality_checks']} quality checks ({labels}).")
    return " ".join(out)


QUALITY_LABELS = {"profitable": "profitable", "positive_fcf": "positive free cash flow",
                  "roe_at_least_10pct": "return on equity", "revenue_growing": "revenue growth",
                  "net_margin_not_falling": "margin trend"}


def _cash_flow_lines(s: dict) -> list[str]:
    last, out = s["latest"], []
    if last["free_cash_flow"] is not None:
        cur = s.get("reporting_currency", "USD")
        f = f"Free cash flow was {'-' if last['free_cash_flow'] < 0 else ''}{_money(last['free_cash_flow'], cur)}"
        if last["fcf_growth"] is not None:
            f += (f", {_moved(last['fcf_growth'], 'up', 'down')} {_pct(last['fcf_growth'])} from "
                  f"{_money(s['years'][-2]['free_cash_flow'], cur)} the year before")
        if last["capex_coverage"] is not None:
            f += (f", and operating cash flow of {_money(last['operating_cash_flow'], cur)} covers capital "
                  f"spending of {_money(last['capex'], cur)} {_r(last['capex_coverage'], 1)} times")
        out.append(f + ".")
    mult = [f"{_r(s[k], 1)}x {label}" for k, label in (("ev_ebitda", "EV/EBITDA"), ("p_fcf", "free cash flow"), ("p_s", "sales"))
            if s[k] is not None and s[k] > 0]
    if mult:
        out.append(f"On other multiples it trades at {', '.join(mult)}.")
    if last["roic"] is not None:
        out.append(f"Return on invested capital is about {_signed_pct(last['roic'])}.")
    if last["net_debt"] is not None:
        if last["net_debt"] <= 0:
            out.append("It holds more cash than debt.")
        elif last["net_debt_to_ebitda"] is not None and last["net_debt_to_ebitda"] > 0:
            out.append(f"Net debt is {_r(last['net_debt_to_ebitda'], 1)} times EBITDA.")
    return out


def _foreign_line(s: dict) -> str:
    standard = "IFRS" if s["accounting_standard"] == "ifrs-full" else "US GAAP"
    cur = s["reporting_currency"]
    where = (f"its accounts are in {cur} while its US listing is priced in dollars and may stand for a different "
             f"number of ordinary shares (an ADR)" if cur != "USD" else
             "its US listing may stand for a different number of ordinary shares (an ADR)")
    return (f"{s['ticker']} is a foreign filer (Form {s['annual_form']}, {standard}): {where}, so I do not compute "
            f"P/E, EV/EBITDA, P/S, P/FCF or market cap, and give no cheap-or-expensive view.")


def _roe_line(s: dict) -> list[str]:
    roe, book = s["latest"]["roe"], s.get("book_value")
    if roe is None or (book is not None and book <= 0):   # a ratio over negative equity reads as nonsense
        return []
    return [f"Return on equity is {_signed_pct(roe)}."]


def _financial_lines(s: dict) -> list[str]:
    t, last, out = s["ticker"], s["latest"], []
    if s["price_to_book"] is not None:
        out.append(f"{t} is a financial company, so it is valued on book value: it trades at "
                   f"{_r(s['price_to_book'], 1)}x book value.")
    elif s.get("stale_financials"):
        out.append(f"{t} is a financial company, valued on book value, but with figures this old there is no "
                   f"price-to-book either.")
    elif s.get("book_value") is not None and s["book_value"] <= 0:
        out.append(f"{t} is a financial company, valued on book value, but its book value is "
                   f"{'zero' if s['book_value'] == 0 else 'negative'}, so price-to-book is not meaningful.")
    else:
        out.append(f"{t} is a financial company, so it is valued on book value, which the filings do not give here.")
    out += _roe_line(s)
    out.append("Free cash flow, EV/EBITDA, price to free cash flow and sales, and debt ratios are left out, "
               "because a lender's debt and cash flows are its business.")
    return out


def not_provided(question: str) -> tuple[list[str], bool]:
    """Sentences for the figures asked about that the data does not have, and whether
    the question asks only about those (then it gets no valuation)."""
    q = question.lower()
    found = [phrase for phrase in NOT_PROVIDED if phrase in q]
    rest = q
    for phrase in found:
        rest = rest.replace(phrase, " ")
    return [NOT_PROVIDED[p] for p in found], bool(found) and not _ANSWERABLE.search(rest)


def value_analyst(req: Request, log) -> Finding:
    declines, only_those = not_provided(req.question)
    if only_those:
        return Finding("value", "neutral", 0.0, " ".join(declines))
    if not req.tickers and req.portfolio and about_own_holdings(req.question):
        return portfolio_sweep(req, log, declines)
    tickers, left_out = req.tickers[:MAX_TICKERS], req.tickers[MAX_TICKERS:]
    if left_out:
        declines.insert(0, f"I compare at most three companies at a time, so I left out {_and(left_out)}.")
    if not tickers:
        return Finding("value", "neutral", 0.0, "I need a ticker to value.")
    snaps, missing = [], []
    for t in tickers:
        try:
            snaps.append(value_snapshot(t, log, req.run_id))
        except NotACompany:
            missing.append(f"{t} is a fund, not a company: it files no company financial statements, "
                           f"so there is no valuation of it here.")
        except DataUnavailable as e:
            missing.append(f"I could not get SEC financials for {t}, so I cannot value it ({e}).")
    if not snaps:
        return Finding("value", "neutral", 0.0, " ".join(missing + declines))

    parts = [summarize(s) for s in snaps] + missing
    if len(snaps) == 1:
        stance, conf = view(snaps[0])
    else:   # a comparison between companies is not a buy or sell view on either
        stance, conf = "neutral", 0.5
        priced = sorted((s for s in snaps if s["pe"]), key=lambda s: s["pe"])
        if len(priced) == len(snaps) == 2:
            parts.append(f"On earnings, {priced[0]['ticker']} looks cheaper than {priced[-1]['ticker']}.")
        elif len(priced) == len(snaps):
            parts.append(f"On earnings, {priced[0]['ticker']} looks cheapest and {priced[-1]['ticker']} "
                         f"most expensive, with {_and([s['ticker'] for s in priced[1:-1]])} in between.")
    parts += declines
    return Finding(agent="value", stance=stance, confidence=conf, summary=" ".join(parts),
                   evidence=_evidence(log, req.run_id, snaps),
                   would_change="The P/E moving back toward its own history and its peers.")


def portfolio_sweep(req: Request, log, declines: list[str]) -> Finding:
    """Value each stock in the user's saved portfolio and sort them by the live `view`: cheap (bullish), in line,
    expensive (bearish). Every figure comes from a logged value_snapshot. No overall buy or sell view: the stance is
    neutral, because a list of holdings is not one call."""
    from datalayer import holdings as dh
    tickers, left_out = dh.sweep_tickers(req.portfolio, log)
    if not tickers:
        return Finding("value", "neutral", 0.0, "Your saved portfolio has no holdings to value.")
    snaps, skipped, peer_cache = [], [], {}
    for t in tickers:
        try:
            snaps.append(value_snapshot(t, log, req.run_id, peer_cache=peer_cache))
        except NotACompany:
            skipped.append(f"{t} (a fund)")
        except DataUnavailable:
            skipped.append(f"{t} (no SEC financials)")
    groups = {"bullish": [], "neutral": [], "bearish": []}
    no_pe = []
    for s in snaps:
        if not s.get("pe"):
            no_pe.append(s["ticker"])
            continue
        groups[view(s)[0]].append(s)

    def line(s):
        bits = [f"{s['ticker']} at {_r(s['pe'], 1)}x"]
        if s["pe_vs_history"] is not None:
            bits.append(f"{_pct(s['pe_vs_history'], 0)} {_moved(s['pe_vs_history'], 'above', 'below')} its own median "
                        f"of {_r(s['pe_history_median'], 1)}x")
        if s["pe_vs_peers"] is not None:
            bits.append(f"{_pct(s['pe_vs_peers'], 0)} {_moved(s['pe_vs_peers'], 'above', 'below')} its peers' "
                        f"{_r(s['peer_median_pe'], 1)}x")
        return ", ".join(bits)

    order = lambda xs: sorted(xs, key=lambda s: (s["pe_vs_history"] if s["pe_vs_history"] is not None else 0))
    parts = ["I valued the stocks in your portfolio on P/E against their own history and their peers; cheap means "
             "clearly below a benchmark, expensive clearly above it."]
    for stance, head in (("bullish", "Cheap"), ("neutral", "In line or mixed"), ("bearish", "Expensive")):
        if groups[stance]:
            parts.append(f"{head}: " + "; ".join(line(s) for s in order(groups[stance])) + ".")
    if not groups["bullish"]:
        parts.append("None of them looks cheap on these two measures.")
    if no_pe:
        parts.append(f"No P/E for {_and(no_pe)} (a loss, or financials too old to price).")
    if skipped:
        parts.append(f"Not valued: {_and(skipped)}.")
    if left_out:
        parts.append(f"I value at most twenty holdings at a time, so I left out {_and(left_out)}.")
    parts += declines
    return Finding(agent="value", stance="neutral", confidence=0.5 if snaps else 0.0, summary=" ".join(parts),
                   evidence=_evidence(log, req.run_id, snaps),
                   would_change="A holding's P/E moving back toward its own history and its peers.")


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _evidence(log, run_id: str, snaps: list[dict]) -> list[int]:
    """This run's rows for the tickers we touched: the snapshots plus the data pulls behind them."""
    ours = {t for s in snaps for t in [s["ticker"], *s["peers"]]}
    tools = {"value_snapshot", "get_fundamentals", "get_prices", "price_return"}
    return [r["id"] for r in log.for_run(run_id)
            if r["tool"] in tools and r["status"] == "ok" and r["args"].get("ticker") in ours]
