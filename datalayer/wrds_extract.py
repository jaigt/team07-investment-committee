"""Loaders for the saved WRDS extract (data/wrds/). Agents never query WRDS directly."""
from __future__ import annotations
import json
import os

import pandas as pd

from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable

DATA_DIR = os.path.join("data", "wrds")
SOURCE = "wrds_extract"
MISSING = "WRDS extract not found; run scripts/fetch_wrds_extract.py first"


def _failer(log: SqliteToolLog, tool: str, args: dict):
    def fail(msg: str):
        log.record(tool, args, None, source=SOURCE, status="error", error=msg)
        raise DataUnavailable(msg)
    return fail


def _path(data_dir: str, name: str) -> str:
    p = os.path.join(data_dir, name)
    if not os.path.exists(p):
        raise DataUnavailable(MISSING)
    return p


def _manifest(data_dir: str) -> dict:
    with open(_path(data_dir, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def _mapping_row(data_dir: str, ticker: str) -> pd.Series:
    m = pd.read_csv(_path(data_dir, "mapping.csv"), dtype={"gvkey": str, "ticker": str})
    row = m[m["ticker"].str.upper() == ticker.upper()]
    if row.empty:
        raise DataUnavailable(f"Ticker {ticker} is not in the WRDS extract")
    return row.iloc[0]


def _num(x):
    return None if pd.isna(x) else float(x)


def get_wrds_returns(ticker: str, log: SqliteToolLog | None = None,
                     data_dir: str = DATA_DIR) -> pd.DataFrame:
    """Daily CRSP data for a ticker: columns price, ret, ret_ex_div (returns are fractions)."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker}
    fail = _failer(log, "get_wrds_returns", args)
    try:
        manifest = _manifest(data_dir)
        row = _mapping_row(data_dir, ticker)
        df = pd.read_csv(_path(data_dir, "returns.csv"), parse_dates=["date"])
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    df = df[df["permno"] == int(row["permno"])].set_index("date").sort_index()
    rets = df["ret"].dropna()
    if rets.empty:
        fail(f"No CRSP return rows for ticker {ticker}")

    end = rets.index[-1].strftime("%Y-%m-%d")
    prices = df["price"].dropna()
    log.record("get_wrds_returns", args, {
        "ticker": ticker,
        "permno": int(row["permno"]),
        "n_days": int(len(rets)),
        "start_date": rets.index[0].strftime("%Y-%m-%d"),
        "end_date": end,
        "last_price": float(prices.iloc[-1]) if len(prices) else None,
        "last_daily_return": float(rets.iloc[-1]),
        "extract_date": manifest["extract_date"],
        "source_table": "crsp.dsf_v2",
    }, source=SOURCE, as_of_date=end)
    log.record("wrds_cumulative_return", args, {
        "ticker": ticker,
        "cumulative_return": float((1 + rets).prod() - 1),   # fraction over the whole window
    }, source="agent", as_of_date=end, derived=True)
    return df[["price", "ret", "ret_ex_div"]]


def get_wrds_fundamentals(ticker: str, years: int = 4, log: SqliteToolLog | None = None,
                          data_dir: str = DATA_DIR) -> pd.DataFrame:
    """Annual Compustat figures in real dollars, oldest first. Same keys as EDGAR get_financials."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "years": years}
    fail = _failer(log, "get_wrds_fundamentals", args)
    try:
        manifest = _manifest(data_dir)
        row = _mapping_row(data_dir, ticker)
        if pd.isna(row["gvkey"]):
            raise DataUnavailable(f"No Compustat link for {ticker} (ETFs, foreign listings and unlinked tickers have no fundamentals)")
        fund = pd.read_csv(_path(data_dir, "fundamentals.csv"), dtype={"gvkey": str})
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    fund = fund[fund["gvkey"] == row["gvkey"]].sort_values("datadate")
    if fund.empty:
        fail(f"No Compustat annual rows for {ticker}")
    fund = fund.tail(years)
    df = pd.DataFrame({
        "revenue": fund["sale"].fillna(fund["revt"]).values,
        "net_income": fund["ni"].values,
        "operating_income": fund["oiadp"].values,
        "operating_cash_flow": fund["oancf"].values,
        "capex": fund["capx"].values,
        "total_assets": fund["at"].values,
        "equity": fund["seq"].values,
        "eps_diluted": fund["epsfx"].values,
    }, index=pd.to_datetime(fund["datadate"].values))
    df.index.name = "fiscal_year_end"

    latest = df.iloc[-1]
    fy_end = df.index[-1].strftime("%Y-%m-%d")
    raw = {"ticker": ticker, "gvkey": row["gvkey"], "fiscal_year_end": fy_end,
           **{c: _num(latest[c]) for c in df.columns}}
    if len(df) > 1:
        prior = df.iloc[-2]
        raw["prior_fiscal_year_end"] = df.index[-2].strftime("%Y-%m-%d")
        for c in ("revenue", "net_income", "operating_income", "operating_cash_flow"):
            raw[f"prior_{c}"] = _num(prior[c])
    raw["extract_date"] = manifest["extract_date"]
    raw["source_table"] = "comp.funda"
    log.record("get_wrds_fundamentals", args, raw, source=SOURCE, as_of_date=fy_end)

    rev, ni, oi = raw["revenue"], raw["net_income"], raw["operating_income"]
    ocf, capex = raw["operating_cash_flow"], raw["capex"]
    derived = {"ticker": ticker, "fiscal_year_end": fy_end}
    if rev and raw.get("prior_revenue"):
        derived["revenue_growth"] = rev / raw["prior_revenue"] - 1
    if rev and ni is not None:
        derived["net_margin"] = ni / rev
    if rev and oi is not None:
        derived["operating_margin"] = oi / rev
    if ocf is not None and capex is not None:
        derived["free_cash_flow"] = ocf - capex
    log.record("wrds_financial_ratios", args, derived, source="agent",
               as_of_date=fy_end, derived=True)
    return df