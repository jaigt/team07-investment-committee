"""get_earnings_dates: past and upcoming earnings dates from yfinance."""
from __future__ import annotations
import json

from datalayer.cache import as_of, cache_path

import yfinance as yf

from common.sqlite_log import SqliteToolLog
from datalayer.prices import CACHE_DIR, DataUnavailable


def get_earnings_dates(ticker: str, limit: int = 8,
                       log: SqliteToolLog | None = None, *, cache_dir=CACHE_DIR) -> dict:
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "limit": limit}

    def fail(msg: str):
        log.record("get_earnings_dates", args, None, source="yfinance",
                   status="error", error=msg)
        raise DataUnavailable(msg)

    try:
        path = cache_path(cache_dir, f"earnings_{ticker}_{limit}", "json")
        if path.exists():
            dates = json.loads(path.read_text(encoding="utf-8"))
        else:
            df = yf.Ticker(ticker).get_earnings_dates(limit=limit)
            dates = [] if df is None else sorted({d.strftime("%Y-%m-%d") for d in df.index})
            if dates:
                path.write_text(json.dumps(dates), encoding="utf-8")
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")
    if not dates:
        fail(f"No earnings dates returned for ticker {ticker}")
    today = as_of().isoformat()
    upcoming = [d for d in dates if d >= today]
    past = [d for d in dates if d < today]
    out = {"ticker": ticker,
           "next_earnings_date": upcoming[0] if upcoming else None,
           "last_earnings_date": past[-1] if past else None,
           "dates": dates}
    log.record("get_earnings_dates", args, out, source="yfinance", as_of_date=today)
    return out
