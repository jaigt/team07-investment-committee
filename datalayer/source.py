"""Which data source answers use for prices: "yahoo" (the default) or "wrds" (the saved WRDS extract).

The choice is kept in memory for the running server and starts from the PRICE_SOURCE environment variable. It only
changes where prices come from: fundamentals stay on SEC EDGAR, and the frozen evaluation snapshot is unaffected
because it is captured from Yahoo directly. A ticker the WRDS extract does not have falls back to Yahoo, and the
tool log says which source each price pull used.
"""
from __future__ import annotations

import os
import threading

PRICE_SOURCES = ("yahoo", "wrds")
_lock = threading.Lock()
_prices = os.getenv("PRICE_SOURCE", "yahoo").strip().lower()
if _prices not in PRICE_SOURCES:
    _prices = "yahoo"


def price_source() -> str:
    return _prices


def set_price_source(value: str) -> str:
    global _prices
    value = str(value).strip().lower()
    if value not in PRICE_SOURCES:
        raise ValueError(f"price source must be one of {', '.join(PRICE_SOURCES)}")
    with _lock:
        _prices = value
    return _prices
