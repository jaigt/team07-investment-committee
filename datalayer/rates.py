"""get_rates: FRED series. Percent values are stored as fractions (5.15 -> 0.0515)."""
from __future__ import annotations
import os
from datetime import timedelta

from datalayer.cache import as_of, cache_path

import pandas as pd
import requests
from dotenv import load_dotenv

from common.sqlite_log import SqliteToolLog
from datalayer.prices import CACHE_DIR, DataUnavailable

load_dotenv()
FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


def get_rates(series_id: str = "DGS10", start: str | None = None,
              log: SqliteToolLog | None = None, *, cache_dir=CACHE_DIR) -> pd.DataFrame:
    """Return a DataFrame indexed by date with one column, 'rate' (a fraction)."""
    log = log or SqliteToolLog()
    start = start or (as_of() - timedelta(days=365)).isoformat()
    args = {"series_id": series_id, "start": start}   # never put the key in args
    key = os.getenv("FRED_API_KEY")

    def fail(msg: str):
        if key:
            msg = msg.replace(key, "***")
        log.record("get_rates", args, None, source="fred", status="error", error=msg)
        raise DataUnavailable(msg)

    try:
        path = cache_path(cache_dir, f"rates_{series_id}", "csv")
        if path.exists():
            df = pd.read_csv(path, index_col="date", parse_dates=True)
        else:
            if not key or key.startswith("your_"):
                raise DataUnavailable("FRED_API_KEY is not set")
            response = requests.get(FRED_URL, params={
                "series_id": series_id, "api_key": key, "file_type": "json",
            }, timeout=30)
            response.raise_for_status()
            rows = [(o["date"], float(o["value"]) / 100)
                    for o in response.json()["observations"] if o["value"] not in (".", "")]
            df = pd.DataFrame(rows, columns=["date", "rate"])
            df["date"] = pd.to_datetime(df["date"])
            df = df.set_index("date").sort_index()
            if not df.empty:
                df.to_csv(path)
        df = df.loc[start:as_of().isoformat()]
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")
    if df.empty:
        fail(f"No observations for series {series_id}")

    log.record("get_rates", args, {
        "series_id": series_id,
        "n_obs": int(len(df)),
        "start_date": df.index[0].strftime("%Y-%m-%d"),
        "end_date": df.index[-1].strftime("%Y-%m-%d"),
        "first_value": float(df["rate"].iloc[0]),
        "latest_value": float(df["rate"].iloc[-1]),
    }, source="fred", as_of_date=df.index[-1].strftime("%Y-%m-%d"))
    return df
