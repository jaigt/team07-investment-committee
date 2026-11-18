"""get_earnings_dates: past and upcoming earnings dates from yfinance."""
from __future__ import annotations
from datetime import date

import yfinance as yf

from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable


def get_earnings_dates(ticker: str, limit: int = 8,
                       log: SqliteToolLog | None = None) -> dict:
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "limit": limit}

    def fail(msg: str):
        log.record("get_earnings_dates", args, None, source="yfinance",
                   status="error", error=msg)
        raise DataUnavailable(msg)

    try:
        df = yf.Ticker(ticker).get_earnings_dates(limit=limit)
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")
    if df is None or df.empty:
        fail(f"No earnings dates returned for ticker {ticker}")

    dates = sorted({d.strftime("%Y-%m-%d") for d in df.index})
    today = date.today().isoformat()
    upcoming = [d for d in dates if d >= today]
    past = [d for d in dates if d < today]
    out = {"ticker": ticker,
           "next_earnings_date": upcoming[0] if upcoming else None,
           "last_earnings_date": past[-1] if past else None,
           "dates": dates}
    log.record("get_earnings_dates", args, out, source="yfinance", as_of_date=today)
    return out