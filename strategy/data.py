"""Daily closes, dollar volumes and (WRDS only) market caps for a list of tickers, on one shared date index.

    load_panel(tickers, source="yahoo")   # datalayer.prices.get_prices, 10 years, cached under data/cache
    load_panel(tickers, source="wrds")    # datalayer.wrds_extract.get_wrds_prices (the saved extract)

Yahoo's close is adjusted for splits and dividends, so returns are total returns; dollar volume uses the close as
traded. The WRDS loader returns a total-return Close (used for returns), Volume and Cap; dollar volume uses its
"Price" column (as traded) if it has one, and otherwise Close x Volume, which understates dollar volume before
splits and dividends. Dates are the union of every ticker's trading days, with no filling: a day a stock did not trade
is missing, not repeated.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

import pandas as pd

from strategy.liquidity import dollar_volume


@dataclass
class Panel:
    close: pd.DataFrame            # dates x tickers
    dollar_volume: pd.DataFrame    # dates x tickers
    cap: pd.DataFrame | None       # dates x tickers, WRDS only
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
    """Panel from {ticker: daily frame with Close and Volume (and Cap)}."""
    frames = {t: f.sort_index() for t, f in frames.items() if f is not None and not f.empty}
    close = pd.DataFrame({t: f["Close"] for t, f in frames.items()}).sort_index()
    dv = pd.DataFrame({t: dollar_volume(f) if "Volume" in f else pd.Series(float("nan"), index=f.index)
                       for t, f in frames.items()}).reindex(close.index)
    cap = None
    if frames and all("Cap" in f for f in frames.values()):
        cap = pd.DataFrame({t: f["Cap"] for t, f in frames.items()}).reindex(close.index)
    return Panel(close=close, dollar_volume=dv, cap=cap, source=source)


def load_panel(tickers: list[str], source: str = "yahoo", period: str = "10y") -> Panel:
    label, fetch = SOURCES[source]
    return from_frames({t: fetch(t, period) for t in dict.fromkeys(tickers)}, source=label)
