"""get_factors: Ken French daily Fama-French 3 factors. Percent -> fraction."""
from __future__ import annotations
import io
import os
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests

from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable

URL = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
       "F-F_Research_Data_Factors_daily_CSV.zip")
CACHE_DIR = os.path.join("data", "cache")


def _fetch_text(cache_dir: str) -> str:
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"french_factors_{date.today():%Y%m%d}.txt")
    if os.path.exists(path):
        with open(path, encoding="latin-1") as f:
            return f.read()
    r = requests.get(URL, timeout=60)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    text = z.read(z.namelist()[0]).decode("latin-1")
    with open(path, "w", encoding="latin-1") as f:
        f.write(text)
    return text


def _parse(text: str) -> pd.DataFrame:
    rows = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 5 and len(parts[0]) == 8 and parts[0].isdigit():
            rows.append(parts)
    df = pd.DataFrame(rows, columns=["date", "mkt_rf", "smb", "hml", "rf"])
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    return df.set_index("date").astype(float) / 100


def get_factors(start: str | None = None, log: SqliteToolLog | None = None,
                cache_dir: str = CACHE_DIR) -> pd.DataFrame:
    """Daily factors as fractions: columns mkt_rf, smb, hml, rf."""
    log = log or SqliteToolLog()
    start = start or (date.today() - timedelta(days=5 * 365)).isoformat()
    args = {"dataset": "F-F_Research_Data_Factors_daily", "start": start}

    def fail(msg: str):
        log.record("get_factors", args, None, source="ken_french",
                   status="error", error=msg)
        raise DataUnavailable(msg)

    try:
        df = _parse(_fetch_text(cache_dir))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")
    df = df.loc[start:]
    if df.empty:
        fail(f"No factor rows on or after {start}")

    end_date = df.index[-1].strftime("%Y-%m-%d")
    latest = df.iloc[-1]
    log.record("get_factors", args, {
        "n_days": int(len(df)),
        "start_date": df.index[0].strftime("%Y-%m-%d"),
        "end_date": end_date,
        "latest_mkt_rf": float(latest["mkt_rf"]),
        "latest_smb": float(latest["smb"]),
        "latest_hml": float(latest["hml"]),
        "latest_rf": float(latest["rf"]),
    }, source="ken_french", as_of_date=end_date)
    return df