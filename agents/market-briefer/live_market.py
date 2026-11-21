"""Build the briefer's market dict from the live data layer (Anushka's datalayer package).

The briefer works on a dict shaped like data/mock/market.json:

    as_of, prices {ticker: last closes}, rates {"DGS10": [percent]},
    filings_8k [{ticker, date, headline}], earnings {ticker: next date}

build_market() fills it from get_prices, get_rates, get_filings and get_earnings_dates.
Rules, so nothing is invented:
  - a ticker whose prices cannot be fetched is left out and named in market["missing"]
  - rates, earnings dates and filings that cannot be fetched are simply absent
  - EDGAR gives the form and date of an 8-K but no headline, so headline is None
  - only 8-Ks filed within `filings_window_days` of as_of are listed
  - market["intraday"] is True while the market is open: the last price is then "is at", not "closed at"
  - closes are rounded to cents; yields are converted from fractions to percent (the mock's unit)
Every fetch is logged by the data layer under the current run_id.
"""
from __future__ import annotations
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from types import SimpleNamespace

from datalayer.cache import as_of as data_as_of

BENCHMARKS = ("SPY", "QQQ")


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
                 closes: int = 5, filings_window_days: int = 14, now: datetime | None = None) -> dict:
    """Raises DataUnavailable when not a single price could be fetched."""
    from datalayer.prices import DataUnavailable
    f = fetch or default_fetch()
    held = list(dict.fromkeys(tickers))

    prices, last_dates, weekly_returns = {}, {}, {}
    for t in dict.fromkeys([*held, *BENCHMARKS]):
        try:
            s = f.get_prices(t, "1mo", log)["Close"].dropna().sort_index()
        except DataUnavailable:
            continue
        if len(s) >= 2:                                   # a day return needs two closes
            prices[t] = [round(float(x), 2) for x in s.tail(max(closes, 2))]
            last_dates[t] = s.index[-1].strftime("%Y-%m-%d")
            eligible = s.loc[:s.index[-1] - timedelta(days=7)]
            if not eligible.empty:
                weekly_returns[t] = round(float(s.iloc[-1] / eligible.iloc[-1] - 1), 6)
    if not prices:
        raise DataUnavailable("no prices could be fetched")
    as_of = max(last_dates.values())

    try:
        start = (date.fromisoformat(as_of) - timedelta(days=30)).isoformat()
        observations = f.get_rates("DGS10", start, log)["rate"].dropna().sort_index()
        rates = {"DGS10": [round(float(x) * 100, 4) for x in observations.tail(max(closes, 6))]}
    except DataUnavailable:
        rates = {}

    earnings, filings = {}, []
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
            for r in f.get_filings(t, forms=("8-K",), limit=100, log=log):
                if cutoff <= r["filing_date"] <= filing_as_of.isoformat():
                    filings.append({"ticker": t, "date": r["filing_date"], "headline": None,
                                    "url": r.get("url")})
        except DataUnavailable:
            pass

    return {"as_of": as_of, "prices": prices, "rates": rates, "filings_8k": filings,
            "weekly_returns": weekly_returns, "price_dates": last_dates,
            "filings_window_days": filings_window_days,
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
