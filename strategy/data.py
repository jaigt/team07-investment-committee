"""Daily closes for a list of tickers, on one shared date index.

    load_panel(tickers, source="yahoo")   # datalayer.prices.get_prices, 10 years, cached under data/cache
    load_panel(tickers, source="wrds")    # datalayer.wrds_extract.get_wrds_prices (the saved extract)

Yahoo's close is adjusted for splits and dividends and the WRDS loader returns a total-return Close, so returns are
total returns from either source. Dates are the union of every ticker's trading days, with no filling: a day a stock
did not trade is missing, not repeated.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

import pandas as pd


@dataclass
class Panel:
    close: pd.DataFrame            # dates x tickers
    source: str


class _NoLog:
    def record(self, *args, **kwargs) -> dict:
        return {"id": 0}


def _yahoo(ticker: str, period: str) -> pd.DataFrame | None:
    from datalayer.prices import DataUnavailable, get_prices
    try:
        return get_prices(ticker, period, log=_NoLog())
    except DataUnavailable as e:
        print(f"skipping {ticker}: {e}", file=sys.stderr)
        return None


def _wrds(ticker: str, period: str) -> pd.DataFrame | None:
    from datalayer.prices import DataUnavailable
    from datalayer.wrds_extract import get_wrds_prices
    try:
        return get_wrds_prices(ticker, start=None, end=None, log=_NoLog())
    except DataUnavailable as e:
        print(f"skipping {ticker}: {e}", file=sys.stderr)
        return None


SOURCES = {"yahoo": ("Yahoo Finance via datalayer.prices.get_prices", _yahoo),
           "wrds": ("WRDS extract via datalayer.wrds_extract.get_wrds_prices", _wrds)}


def from_frames(frames: dict[str, pd.DataFrame], source: str = "frames") -> Panel:
    """Panel from {ticker: daily frame with a Close column}."""
    frames = {t: f.sort_index() for t, f in frames.items() if f is not None and not f.empty}
    close = pd.DataFrame({t: f["Close"] for t, f in frames.items()}).sort_index()
    return Panel(close=close, source=source)


def load_panel(tickers: list[str], source: str = "yahoo", period: str = "10y") -> Panel:
    label, fetch = SOURCES[source]
    return from_frames({t: fetch(t, period) for t in dict.fromkeys(tickers)}, source=label)
