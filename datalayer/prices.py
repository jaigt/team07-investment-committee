"""get_prices: daily prices from yfinance. Every call is logged."""
from __future__ import annotations
import os
from datalayer.cache import cache_path

import pandas as pd
import yfinance as yf

from common.sqlite_log import SqliteToolLog
from datalayer.source import price_source

CACHE_DIR = os.path.join("data", "cache")


class DataUnavailable(Exception):
    """A source returned no usable data. The failure is logged before this is raised."""


def _download(ticker: str, period: str, cache_dir: str) -> pd.DataFrame:
    path = cache_path(cache_dir, f"prices_{ticker}_{period}", "csv")
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)
    df = yf.Ticker(ticker).history(period=period, auto_adjust=True)
    if df is not None and not df.empty:
        df = df[[c for c in ("Open", "High", "Low", "Close", "Volume", "Dividends", "Stock Splits")
                 if c in df.columns]].copy()
        df.index = df.index.tz_localize(None).normalize()
        df.index.name = "Date"
        df.to_csv(path)
    return df


def splits_in(df: pd.DataFrame) -> list[tuple[str, float]]:
    """(date, ratio) for each stock split inside the price window, oldest first.
    Empty when the frame has no split column (older cache files, frozen snapshots)."""
    if "Stock Splits" not in df.columns:
        return []
    s = df["Stock Splits"].dropna()
    return [(d.strftime("%Y-%m-%d"), float(r)) for d, r in s[s > 0].sort_index().items()]


def unadjusted_closes(df: pd.DataFrame) -> pd.Series | None:
    """Closes as traded (still split-adjusted), undoing the dividend adjustment in "Close".

    yfinance's auto-adjusted close multiplies every day before an ex-dividend date d by
    1 - D / raw close the day before d, so walking back from the last day (where adjusted
    equals raw) the raw close is recovered exactly: raw = adjusted / later factors, and on
    the day before an ex-date raw = adjusted / later factors + D. Rows with no close keep
    their dividend. None when the frame has no "Dividends" column (older cache files, frozen
    snapshots), or when the day before an ex-date has no close, since the factor yfinance
    applied cannot then be recovered; callers fall back to the adjusted close."""
    if "Dividends" not in df.columns:
        return None
    df = df.sort_index()
    divs = df["Dividends"].fillna(0.0)
    raw, factor, pending = {}, 1.0, 0.0
    for day in reversed(df.index):
        adj = df.at[day, "Close"]
        if pd.isna(adj):
            if pending:
                return None
        elif pending:   # this is the trading day before an ex-date carrying `pending`
            raw[day] = float(adj) / factor + pending
            factor *= 1 - pending / raw[day]
        else:
            raw[day] = float(adj) / factor
        pending = float(divs[day])
    return pd.Series(raw, name="Close").sort_index()


_PERIOD = {"d": 1, "wk": 7, "mo": 31, "y": 366}


def _period_start(period: str, last: pd.Timestamp) -> pd.Timestamp | None:
    """First date of a Yahoo-style period ("5d", "1mo", "2y", "ytd", "max") counted back from `last`."""
    p = period.strip().lower()
    if p == "max":
        return None
    if p == "ytd":
        return pd.Timestamp(year=last.year, month=1, day=1)
    for unit in ("mo", "wk", "y", "d"):
        if p.endswith(unit) and p[:-len(unit)].isdigit():
            return last - pd.DateOffset(days=int(p[:-len(unit)]) * _PERIOD[unit])
    return None


def wrds_last_day(ticker: str) -> pd.Timestamp | None:
    """With answers on WRDS prices, the extract's last day for a ticker it holds; None otherwise (Yahoo mode, no
    extract, or a ticker the extract lacks, which every agent reads from Yahoo anyway)."""
    if price_source() != "wrds":
        return None
    from datalayer import wrds_extract, wrds_session
    cov = wrds_session.coverage(wrds_extract.DATA_DIR)
    if not cov or not cov.get("prices_through"):
        return None
    try:
        wrds_extract._mapping_row(wrds_extract.DATA_DIR, ticker)
    except Exception:
        return None
    return pd.Timestamp(cov["prices_through"])


def as_of_wrds_day(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Yahoo prices cut at the WRDS extract's last day when answers use WRDS prices, so an agent that must read
    Yahoo (the value analyst needs its dividend and split columns) prices the same day as the others. Unchanged in
    Yahoo mode or for a ticker the extract lacks."""
    last = wrds_last_day(ticker)
    if last is None:
        return df
    cut = df[df.index <= last]
    return cut if len(cut) else df


def _wrds_frame(ticker: str, period: str, log) -> pd.DataFrame | None:
    """The WRDS extract's prices in Yahoo's shape (Open, High, Low, Close, Volume), or None to use Yahoo instead.

    None when the extract is missing, has no rows for the ticker, or predates the open/high/low columns the
    technical agent needs. The WRDS loader logs its own failure; the caller then pulls from Yahoo.
    """
    from datalayer.wrds_extract import get_wrds_prices
    try:
        df = get_wrds_prices(ticker, log=log)
    except DataUnavailable:
        return None
    start = _period_start(period, df.index[-1])
    if start is not None:
        df = df[df.index >= start]
    if df.empty or df[["Open", "High", "Low"]].isna().all().any():
        return None
    return df[["Open", "High", "Low", "Close", "Volume"]]


def get_prices(ticker: str, period: str = "1y", log: SqliteToolLog | None = None,
               cache_dir: str = CACHE_DIR, source: str | None = None) -> pd.DataFrame:
    """Return daily OHLCV. Logs raw figures (derived=False) and the period
    return (derived=True) under the current run_id.

    `source` is "yahoo" or "wrds"; left out, the app's current price source (datalayer.source) decides. The value
    analyst asks for Yahoo explicitly because it needs the dividend and split columns the WRDS frame does not have."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "period": period}
    label = "yfinance"

    df = None
    if (source or price_source()) == "wrds":
        df = _wrds_frame(ticker, period, log)
        if df is not None:
            label = "wrds_extract"

    if df is None:
        try:
            df = _download(ticker, period, cache_dir)
        except Exception as e:
            log.record("get_prices", args, None, source="yfinance", status="error",
                       error=f"{type(e).__name__}: {e}")
            raise DataUnavailable(f"Could not fetch {ticker}: {e}") from e

    if df is None or df.empty:
        log.record("get_prices", args, None, source="yfinance", status="error",
                   error=f"No data returned for ticker {ticker}")
        raise DataUnavailable(f"No data returned for ticker {ticker}")

    close = df["Close"].dropna()
    first, last = float(close.iloc[0]), float(close.iloc[-1])
    end_date = close.index[-1].strftime("%Y-%m-%d")

    log.record("get_prices", args, {
        "ticker": ticker,
        "n_days": int(len(close)),
        "start_date": close.index[0].strftime("%Y-%m-%d"),
        "end_date": end_date,
        "first_close": first,
        "last_close": last,
        "period_high": float(close.max()),
        "period_low": float(close.min()),
    }, source=label, as_of_date=end_date)

    log.record("price_return", args, {
        "ticker": ticker,
        "period_return": last / first - 1,   # fraction, e.g. 0.1834
    }, source="agent", as_of_date=end_date, derived=True)

    return df
