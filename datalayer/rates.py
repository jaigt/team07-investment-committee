"""get_rates: FRED series. Percent values are stored as fractions (5.15 -> 0.0515)."""
from __future__ import annotations
import os
from datetime import date, timedelta

import pandas as pd
import requests
from dotenv import load_dotenv

from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable

load_dotenv()
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


def get_rates(series_id: str = "DGS10", start: str | None = None,
              log: SqliteToolLog | None = None) -> pd.DataFrame:
    """Return a DataFrame indexed by date with one column, 'rate' (a fraction)."""
    log = log or SqliteToolLog()
    start = start or (date.today() - timedelta(days=365)).isoformat()
    args = {"series_id": series_id, "start": start}   # never put the key in args
    key = os.getenv("FRED_API_KEY")

    def fail(msg: str):
        if key:
            msg = msg.replace(key, "***")
        log.record("get_rates", args, None, source="fred", status="error", error=msg)
        raise DataUnavailable(msg)

    if not key or key.startswith("your_"):
        fail("FRED_API_KEY is not set")
    try:
        r = requests.get(FRED_URL, params={
            "series_id": series_id, "api_key": key, "file_type": "json",
            "observation_start": start}, timeout=30)
        r.raise_for_status()
        obs = r.json()["observations"]
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    rows = [(o["date"], float(o["value"]) / 100)
            for o in obs if o["value"] not in (".", "")]
    if not rows:
        fail(f"No observations for series {series_id}")

    df = pd.DataFrame(rows, columns=["date", "rate"])
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")

    log.record("get_rates", args, {
        "series_id": series_id,
        "n_obs": int(len(df)),
        "start_date": df.index[0].strftime("%Y-%m-%d"),
        "end_date": df.index[-1].strftime("%Y-%m-%d"),
        "first_value": float(df["rate"].iloc[0]),
        "latest_value": float(df["rate"].iloc[-1]),
    }, source="fred", as_of_date=df.index[-1].strftime("%Y-%m-%d"))
    return df