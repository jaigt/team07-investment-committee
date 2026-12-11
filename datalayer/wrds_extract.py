"""Loaders for the saved WRDS extract (data/wrds/). Agents never query WRDS directly.

WRDS is the validation and backtest source, and an optional price source for answers (datalayer/source.py);
Yahoo is the default, and company financials always come from EDGAR.
get_wrds_prices continues CRSP with the comp.secd days saved after it (see _chain_secd).
Build the extract with scripts/fetch_wrds_extract.py. Every loader reads the dates it needs
from manifest.json, never from today's date. Fundamentals carry an available_date (the report
date, or the fiscal period end plus a filing lag) and the loaders can cut at as_of=.
"""
from __future__ import annotations
import json
import os

import pandas as pd

from common.sqlite_log import SqliteToolLog
from datalayer.prices import DataUnavailable

DATA_DIR = os.path.join("data", "wrds")
SOURCE = "wrds_extract"
ANNUAL_LAG_DAYS = 90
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

    # The first row of a window has no return; any later row without one is a gap.
    missing = df["ret"].iloc[1:]
    missing = [d.strftime("%Y-%m-%d") for d in missing.index[missing.isna()]]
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
        "missing_return_days": len(missing),
        "missing_return_dates": missing,
        "extract_date": manifest["extract_date"],
        "source_table": manifest.get("returns_table", "crsp.dsf_v2"),
    }, source=SOURCE, as_of_date=end)
    # A cumulative return over a series with gaps would silently skip those days, so it is withheld.
    log.record("wrds_cumulative_return", args, {
        "ticker": ticker,
        "cumulative_return": None if missing else float((1 + rets).prod() - 1),
        "complete": not missing,
        "missing_return_days": len(missing),
        "missing_return_dates": missing,
    }, source="agent", as_of_date=end, derived=True)
    return df[["price", "ret", "ret_ex_div"]]


def get_wrds_prices(ticker: str, start: str | None = None, end: str | None = None,
                    log: SqliteToolLog | None = None, data_dir: str = DATA_DIR) -> pd.DataFrame:
    """Daily frame shaped like datalayer.prices.get_prices for backtests.

    Index: ascending DatetimeIndex named Date. Close: total-return adjusted price, built from
    the CRSP daily return and scaled so the last close in the whole extract equals the last
    actual price (so slicing with start/end never changes a value). Price: the price as traded,
    for dollar volume (Close x Volume would understate it before splits and dividends). Volume: shares. Cap: market
    cap in USD, NaN where unknown. Days with no return are carried flat and counted in the log."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "start": start, "end": end}
    fail = _failer(log, "get_wrds_prices", args)
    try:
        manifest = _manifest(data_dir)
        row = _mapping_row(data_dir, ticker)
        df = pd.read_csv(_path(data_dir, "returns.csv"), parse_dates=["date"])
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    df = df[df["permno"] == int(row["permno"])].set_index("date").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    priced = df["price"].dropna()
    if priced.empty:
        fail(f"No CRSP price rows for ticker {ticker}")

    n_flat = int(df["ret"].iloc[1:].isna().sum())
    index = (1 + df["ret"].fillna(0.0)).cumprod()
    anchor = priced.index[-1]
    close = (index * (priced.iloc[-1] / index.loc[anchor])).where(index.index <= anchor)
    out = pd.DataFrame({
        "Close": close,
        "Price": df["price"].abs(),
        "Volume": df["volume"] if "volume" in df else float("nan"),
        "Cap": df["cap_usd"] if "cap_usd" in df else float("nan"),
    }).dropna(subset=["Close"])
    out.index.name = "Date"
    factor = out["Close"] / out["Price"]        # adjusted close over the price as traded: puts open, high and low on the same basis
    for name, col in (("Open", "open"), ("High", "high"), ("Low", "low")):
        out[name] = df[col].abs().reindex(out.index) * factor if col in df else float("nan")
    crsp_last = out.index[-1]
    out, n_secd = _chain_secd(out, ticker, data_dir)
    if start:
        out = out[out.index >= pd.Timestamp(start)]
    if end:
        out = out[out.index <= pd.Timestamp(end)]
    if out.empty:
        fail(f"No WRDS price rows for {ticker} between {start} and {end}")

    last = out.index[-1].strftime("%Y-%m-%d")
    log.record("get_wrds_prices", args, {
        "ticker": ticker,
        "n_days": int(len(out)),
        "start_date": out.index[0].strftime("%Y-%m-%d"),
        "end_date": last,
        "last_close": float(out["Close"].iloc[-1]),
        "days_without_return": n_flat,
        "extract_date": manifest["extract_date"],
        "source_table": manifest.get("returns_table", "crsp.dsf_v2"),
        "crsp_last_date": crsp_last.strftime("%Y-%m-%d"),
        "secd_days_added": n_secd,
    }, source=SOURCE, as_of_date=last)
    return out


def _chain_secd(out: pd.DataFrame, ticker: str, data_dir: str) -> tuple[pd.DataFrame, int]:
    """Append the Compustat daily prices that come after CRSP's last day, scaled onto the CRSP close.

    CRSP's daily file ends before the extract does; the extractor saves the later days from comp.secd in a separate
    file, starting with CRSP's last day. That shared day links the two: the secd series is multiplied by
    (CRSP close / secd close) on it, so there is no jump at the join. Without the file, the ticker's rows, or the
    shared day, nothing is appended (the series simply ends where CRSP does). The extract has no market cap after
    CRSP's last day, so the last cap CRSP reported is carried over the added days (empty if CRSP never had one);
    cap-based segments in the backtest would otherwise hold no stocks on those days.
    """
    path = os.path.join(data_dir, "prices_comp_secd.csv")
    if not os.path.exists(path):
        return out, 0
    secd = pd.read_csv(path, parse_dates=["date"])
    secd = secd[secd["ticker"].astype(str).str.upper() == ticker.upper()].dropna(subset=["adj_price"])
    secd = secd.drop_duplicates("date", keep="last").set_index("date").sort_index()
    last = out.index[-1]
    if last not in secd.index or secd.loc[last, "adj_price"] <= 0:
        return out, 0
    scale = float(out.loc[last, "Close"] / secd.loc[last, "adj_price"])
    new = secd[secd.index > last]
    if new.empty:
        return out, 0
    cap = out["Cap"].dropna()
    added = pd.DataFrame({
        "Close": new["adj_price"] * scale,
        "Price": new["price_raw"],
        "Volume": new["volume"] if "volume" in new else float("nan"),
        "Cap": float(cap.iloc[-1]) if len(cap) else float("nan"),
        "Open": new["adj_open"] * scale if "adj_open" in new else float("nan"),
        "High": new["adj_high"] * scale if "adj_high" in new else float("nan"),
        "Low": new["adj_low"] * scale if "adj_low" in new else float("nan"),
    }, index=new.index)
    added.index.name = "Date"
    return pd.concat([out, added]), int(len(added))


def _cut(df: pd.DataFrame, as_of: str | None) -> pd.DataFrame:
    """Rows whose available_date is on or before as_of (all rows when as_of is None)."""
    if as_of is None:
        return df
    return df[pd.to_datetime(df["available_date"]) <= pd.Timestamp(as_of)]


def get_wrds_fundamentals(ticker: str, years: int = 4, log: SqliteToolLog | None = None,
                          data_dir: str = DATA_DIR, as_of: str | None = None) -> pd.DataFrame:
    """Annual Compustat figures in real dollars, oldest first. Same keys as EDGAR get_financials.

    With as_of, only fiscal years already available on that date are returned. Extracts without
    an available_date column get the 90-day annual filing lag applied here."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "years": years, "as_of": as_of}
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
    if "available_date" not in fund.columns:
        fund["available_date"] = (pd.to_datetime(fund["datadate"]) + pd.Timedelta(days=ANNUAL_LAG_DAYS)
                                  ).dt.strftime("%Y-%m-%d")
    fund = _cut(fund, as_of)
    if fund.empty:
        fail(f"No Compustat annual rows for {ticker}" + (f" available by {as_of}" if as_of else ""))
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
        "available_date": fund["available_date"].values,
    }, index=pd.to_datetime(fund["datadate"].values))
    df.index.name = "fiscal_year_end"

    latest = df.iloc[-1]
    fy_end = df.index[-1].strftime("%Y-%m-%d")
    raw = {"ticker": ticker, "gvkey": row["gvkey"], "fiscal_year_end": fy_end,
           **{c: _num(latest[c]) for c in df.columns if c != "available_date"},
           "available_date": latest["available_date"]}
    if len(df) > 1:
        prior = df.iloc[-2]
        raw["prior_fiscal_year_end"] = df.index[-2].strftime("%Y-%m-%d")
        for c in ("revenue", "net_income", "operating_income", "operating_cash_flow"):
            raw[f"prior_{c}"] = _num(prior[c])
    raw["extract_date"] = manifest["extract_date"]
    raw["source_table"] = "comp.funda"
    raw["available_basis"] = "datadate + filing lag (comp.funda has no report date)"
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


QUARTERLY_FIELDS = {
    "revenue": "saleq", "net_income": "niq", "operating_income": "oiadpq",
    "total_assets": "atq", "equity": "seqq", "eps_diluted": "epsfxq", "cash": "cheq",
    "short_term_debt": "dlcq", "long_term_debt": "dlttq", "shares_outstanding": "cshoq",
    "dividends_per_share": "dvpsxq",
}


def _quarterly_from_ytd(q: pd.DataFrame, col: str) -> pd.Series:
    """Compustat reports cash-flow items year to date; subtract the prior quarter of the same year."""
    q = q.sort_values(["fyearq", "fqtr"])
    prev = q.groupby("fyearq")[col].shift()
    consecutive = q.groupby("fyearq")["fqtr"].diff() == 1
    out = q[col].where(q["fqtr"] == 1, (q[col] - prev).where(consecutive))
    return out.reindex(q.index)


def get_wrds_fundamentals_q(ticker: str, quarters: int = 8, as_of: str | None = None,
                            log: SqliteToolLog | None = None,
                            data_dir: str = DATA_DIR) -> pd.DataFrame:
    """Quarterly Compustat figures in real dollars, oldest first, indexed by quarter end.

    Only rows with available_date <= as_of are returned, so a backtest sees what the market had.
    available_basis says whether the date is the report date (rdq) or the quarter end plus a
    filing lag. operating_cash_flow and capex are single-quarter values, undone from the
    year-to-date figures Compustat stores. shares_outstanding is in shares."""
    log = log or SqliteToolLog()
    args = {"ticker": ticker, "quarters": quarters, "as_of": as_of}
    fail = _failer(log, "get_wrds_fundamentals_q", args)
    try:
        manifest = _manifest(data_dir)
        row = _mapping_row(data_dir, ticker)
        if pd.isna(row["gvkey"]):
            raise DataUnavailable(f"No Compustat link for {ticker} (ETFs, foreign listings and unlinked tickers have no fundamentals)")
        q = pd.read_csv(_path(data_dir, "fundamentals_q.csv"), dtype={"gvkey": str})
    except DataUnavailable as e:
        fail(str(e))
    except Exception as e:
        fail(f"{type(e).__name__}: {e}")

    q = q[q["gvkey"] == row["gvkey"]].sort_values("datadate").copy()
    q["operating_cash_flow"] = _quarterly_from_ytd(q, "oancfy")
    q["capex"] = _quarterly_from_ytd(q, "capxy")
    q = _cut(q, as_of)
    if q.empty:
        fail(f"No Compustat quarterly rows for {ticker}" + (f" available by {as_of}" if as_of else ""))
    q = q.tail(quarters)

    df = pd.DataFrame({k: q[v].values for k, v in QUARTERLY_FIELDS.items()},
                      index=pd.to_datetime(q["datadate"].values))
    df["operating_cash_flow"] = q["operating_cash_flow"].values
    df["capex"] = q["capex"].values
    df["fiscal_quarter"] = q["datafqtr"].values
    df["available_date"] = q["available_date"].values
    df["available_basis"] = q["available_basis"].values
    df.index.name = "quarter_end"

    latest = df.iloc[-1]
    qe = df.index[-1].strftime("%Y-%m-%d")
    raw = {"ticker": ticker, "gvkey": row["gvkey"], "quarter_end": qe,
           "fiscal_quarter": latest["fiscal_quarter"],
           "available_date": latest["available_date"], "available_basis": latest["available_basis"],
           **{c: _num(latest[c]) for c in list(QUARTERLY_FIELDS) + ["operating_cash_flow", "capex"]},
           "as_of": as_of, "extract_date": manifest["extract_date"], "source_table": "comp.fundq"}
    log.record("get_wrds_fundamentals_q", args, raw, source=SOURCE,
               as_of_date=latest["available_date"])
    return df
