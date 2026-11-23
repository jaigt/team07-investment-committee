"""Build the briefer's market dict from the live data layer (Anushka's datalayer package).

The briefer works on a dict shaped like data/mock/market.json:

    as_of, prices {ticker: last closes}, rates {"DGS10": [percent]},
    filings_8k [{ticker, date, headline}], earnings {ticker: next date}

build_market() fills it from get_prices, get_rates, get_filings and get_earnings_dates.
Rules, so nothing is invented:
  - a ticker whose prices cannot be fetched is left out and named in market["missing"]
  - rates, earnings dates and filings that cannot be fetched are simply absent
  - EDGAR gives the form and date of an 8-K but no headline, so headline is None
  - only filings of the asked forms (8-K unless the question names others) filed within `filings_window_days`
    of as_of are listed; `filings_truncated` names tickers where the newest 200 all fall inside the window
  - market["intraday"] is True while the market is open: the last price is then "is at", not "closed at"
  - closes are rounded to cents; yields are converted from fractions to percent (the mock's unit)
Every fetch is logged by the data layer under the current run_id.
"""
from __future__ import annotations
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from types import SimpleNamespace

from datalayer.cache import as_of as data_as_of

BENCHMARKS = ("SPY", "QQQ")
DEFAULT_RETURN_DAYS = 7
FILINGS_LIMIT = 200


def is_intraday(as_of: str, now: datetime | None = None) -> bool:
    """True while the US market is open and the last bar is today's, so the price is not a close yet."""
    now = (now or datetime.now(ZoneInfo("America/New_York"))).astimezone(ZoneInfo("America/New_York"))
    return (as_of == now.date().isoformat() and now.weekday() < 5
            and time(9, 30) <= now.time() < time(16, 0))


def default_fetch() -> SimpleNamespace:
    """The real data-layer functions. Imported here so the mock path needs no network libraries."""
    from datalayer.earnings import get_earnings_dates
    from datalayer.edgar import get_filings
    from datalayer.prices import get_prices
    from datalayer.rates import get_rates
    return SimpleNamespace(get_prices=get_prices, get_rates=get_rates,
                           get_filings=get_filings, get_earnings_dates=get_earnings_dates)


def build_market(tickers: list[str], log, *, fetch: SimpleNamespace | None = None,
                 closes: int = 5, filings_window_days: int | None = None, scope=None,
                 now: datetime | None = None) -> dict:
    """Raises DataUnavailable when not a single price could be fetched.
    `scope` (question_scope.Scope) carries what the question asked for; without it the defaults apply:
    a 7-day return, 14 days of 8-Ks, earnings in the next 14 days, the 10-year yield, SPY and QQQ."""
    from datalayer.prices import DataUnavailable
    from question_scope import Scope
    scope = scope or Scope()
    if filings_window_days is not None:
        scope = replace(scope, filing_days=filings_window_days)
    filings_window_days = scope.filing_days
    f = fetch or default_fetch()
    held = list(dict.fromkeys(tickers))

    prices, last_dates, weekly_returns = {}, {}, {}
    for t in dict.fromkeys([*held, *BENCHMARKS, *scope.indices]):
        try:
            s = f.get_prices(t, scope.price_period, log)["Close"].dropna().sort_index()
        except DataUnavailable:
            continue
        if len(s) >= 2:                                   # a day return needs two closes
            prices[t] = [round(float(x), 2) for x in s.tail(max(closes, 2))]
            last_dates[t] = s.index[-1].strftime("%Y-%m-%d")
            eligible = s.loc[:s.index[-1] - timedelta(days=scope.return_days)]
            if not eligible.empty:
                weekly_returns[t] = round(float(s.iloc[-1] / eligible.iloc[-1] - 1), 6)
    if not prices:
        raise DataUnavailable("no prices could be fetched")
    as_of = max(last_dates.values())

    rates, rate_changes = {}, {}
    for series in scope.yields:
        try:
            start = (date.fromisoformat(as_of) - timedelta(days=max(30, scope.return_days + 10))).isoformat()
            observations = f.get_rates(series, start, log)["rate"].dropna().sort_index()
        except DataUnavailable:
            continue
        rates[series] = [round(float(x) * 100, 4) for x in observations.tail(max(closes, 6))]
        if scope.return_days != DEFAULT_RETURN_DAYS:
            base = observations.loc[:observations.index[-1] - timedelta(days=scope.return_days)]
            if not base.empty:
                rate_changes[series] = {"days": scope.return_days, "from": base.index[-1].strftime("%Y-%m-%d"),
                                        "change_bp": round((float(observations.iloc[-1]) - float(base.iloc[-1])) * 10000)}

    earnings, filings, truncated = {}, [], []
    filing_as_of = data_as_of()
    cutoff = (filing_as_of - timedelta(days=filings_window_days)).isoformat()
    for t in held:
        try:
            nxt = f.get_earnings_dates(t, log=log)["next_earnings_date"]
            if nxt:
                earnings[t] = nxt
        except DataUnavailable:
            pass
        try:
            found = f.get_filings(t, forms=scope.forms, limit=FILINGS_LIMIT, log=log)
            for r in found:
                if cutoff <= r["filing_date"] <= filing_as_of.isoformat():
                    filings.append({"ticker": t, "date": r["filing_date"], "form": r.get("form", "8-K"),
                                    "headline": None, "url": r.get("url")})
            if len(found) >= FILINGS_LIMIT and min(r["filing_date"] for r in found) > cutoff:
                truncated.append(t)             # the newest FILINGS_LIMIT are all inside the window: older ones may be missing
        except DataUnavailable:
            pass

    return {"as_of": as_of, "prices": prices, "rates": rates, "filings_8k": filings,
            "weekly_returns": weekly_returns, "price_dates": last_dates,
            "return_days": scope.return_days, "rate_changes": rate_changes,
            "filings_window_days": filings_window_days, "filing_forms": list(scope.forms),
            "filings_truncated": truncated, "earnings_window_days": scope.earnings_days,
            "requested_indices": list(scope.indices),
            "earnings": earnings, "source": "datalayer", "intraday": is_intraday(as_of, now),
            "missing": [t for t in held if t not in prices]}


def holdings_from_db(portfolio: str, log) -> dict | None:
    """The saved holdings of `portfolio` in the briefer's shape, or None if none are saved."""
    from datalayer.holdings import get_holdings
    rows = get_holdings(portfolio, log)
    if not rows:
        return None
    return {"portfolio": portfolio,
            "holdings": [{"ticker": r["ticker"], "shares": r["shares"]} for r in rows]}
