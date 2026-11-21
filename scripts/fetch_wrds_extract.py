"""One-off WRDS extract. Run: python scripts/fetch_wrds_extract.py [--years 5] [--tickers AAPL MSFT]
Saves CSVs under data/wrds/ (never commit them). Agents read these files; they never query WRDS."""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
from datetime import date, timedelta

import pandas as pd
import wrds
from dotenv import load_dotenv

OUT_DIR = os.path.join("data", "wrds")
QUESTIONS = os.path.join("evaluation", "queries", "questions_draft.csv")
MONEY = ["sale", "revt", "ni", "oiadp", "oancf", "capx", "at", "seq"]   # USD millions in Compustat
FAR = "9999-12-31"
TICKER_RE = r"[A-Z0-9-]{1,10}"
GVKEY_RE = r"\d{6}"


def tickers_from_questions(path: str) -> list[str]:
    found = set()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for t in (row.get("tickers") or "").split(";"):
                t = t.strip().upper()
                if t and "." not in t:          # skip non-US listings such as 7203.T
                    found.add(t)
    return sorted(found)


def sql_strings(values, pattern: str) -> str:
    for v in values:
        if not re.fullmatch(pattern, str(v)):
            raise ValueError(f"unexpected value {v!r}")
    return ",".join(f"'{v}'" for v in values)


def sql_ints(values) -> str:
    return ",".join(str(int(v)) for v in values)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--tickers", nargs="*")
    args = ap.parse_args()
    load_dotenv()

    tickers = sorted({t.upper() for t in args.tickers}) if args.tickers else tickers_from_questions(QUESTIONS)
    start = (date.today() - timedelta(days=int(args.years * 365.25))).isoformat()
    start_fyear = date.today().year - args.years - 1
    os.makedirs(OUT_DIR, exist_ok=True)
    print(f"Tickers requested ({len(tickers)}): {tickers}\nReturns from {start}")

    db = wrds.Connection(wrds_username=os.getenv("WRDS_USERNAME"))
    try:
        # 1. ticker -> permno (latest name record per ticker)
        ticker_list = sql_strings(tickers, TICKER_RE)
        names = db.raw_sql(
            "select permno, ticker, issuernm, nameenddt from crsp.stocknames_v2 "
            f"where ticker in ({ticker_list})")
        names["nameenddt"] = names["nameenddt"].astype(str)
        names = names[names["nameenddt"] >= start]
        dup = names.groupby("ticker")["permno"].nunique()
        for t in dup[dup > 1].index:
            print(f"WARNING: {t} maps to several permnos; using the most recent name record")
        names = names.sort_values(["ticker", "nameenddt", "permno"]).groupby("ticker").tail(1)
        mapping = names[["ticker", "permno", "issuernm"]].copy()
        mapping["permno"] = mapping["permno"].astype(int)
        permnos = list(mapping["permno"])
        missing_crsp = sorted(set(tickers) - set(mapping["ticker"]))
        if not permnos:
            raise SystemExit("No tickers found in CRSP; nothing to extract.")

        # 2. daily returns
        ret = db.raw_sql(
            "select permno, dlycaldt, dlyprc, dlyret, dlyretx from crsp.dsf_v2 "
            f"where permno in ({sql_ints(permnos)}) and dlycaldt >= '{start}' "
            "order by permno, dlycaldt")
        ret = ret.rename(columns={"dlycaldt": "date", "dlyprc": "price",
                                  "dlyret": "ret", "dlyretx": "ret_ex_div"})
        ret["price"] = ret["price"].abs()
        ret["date"] = pd.to_datetime(ret["date"]).dt.strftime("%Y-%m-%d")

        # 3. permno -> gvkey (primary links, newest first)
        link = db.raw_sql(
            "select gvkey, lpermno, linkprim, linktype, linkenddt from crsp.ccmxpf_lnkhist "
            f"where lpermno in ({sql_ints(permnos)}) and linktype in ('LC','LU') "
            "and linkprim in ('P','C')")
        link["linkenddt"] = link["linkenddt"].astype(str).replace(
            {"None": FAR, "NaT": FAR, "nan": FAR})
        link["prim_rank"] = (link["linkprim"] != "P").astype(int)
        link = (link.sort_values(["lpermno", "prim_rank", "linkenddt"],
                                 ascending=[True, True, False])
                    .groupby("lpermno").head(1))
        mapping = (mapping.merge(link[["lpermno", "gvkey"]], left_on="permno",
                                 right_on="lpermno", how="left").drop(columns="lpermno"))

        # 4. annual fundamentals (Compustat North America, standard filters)
        gvkeys = sorted(mapping["gvkey"].dropna().unique())
        fund = pd.DataFrame()
        n_non_usd = 0
        if gvkeys:
            fund = db.raw_sql(
                "select gvkey, datadate, fyear, curcd, conm, sale, revt, ni, oiadp, oancf, "
                "capx, at, seq, epsfx from comp.funda "
                f"where gvkey in ({sql_strings(gvkeys, GVKEY_RE)}) "
                "and indfmt='INDL' and datafmt='STD' and popsrc='D' and consol='C' "
                f"and fyear >= {start_fyear} order by gvkey, datadate")
            n_non_usd = int((fund["curcd"] != "USD").sum())
            fund = fund[fund["curcd"] == "USD"].copy()
            for c in MONEY:
                fund[c] = fund[c] * 1_000_000          # USD millions -> dollars
            fund["datadate"] = pd.to_datetime(fund["datadate"]).dt.strftime("%Y-%m-%d")
    finally:
        db.close()

    mapping.to_csv(os.path.join(OUT_DIR, "mapping.csv"), index=False)
    ret.to_csv(os.path.join(OUT_DIR, "returns.csv"), index=False)
    fund.to_csv(os.path.join(OUT_DIR, "fundamentals.csv"), index=False)

    with_fund = sorted(mapping.merge(fund[["gvkey"]].drop_duplicates(), on="gvkey")["ticker"]) if len(fund) else []
    manifest = {
        "extract_date": date.today().isoformat(),
        "returns_start_requested": start,
        "returns_first_date": ret["date"].min(),
        "returns_last_date": ret["date"].max(),
        "n_return_rows": int(len(ret)),
        "tables": ["crsp.dsf_v2", "crsp.stocknames_v2", "crsp.ccmxpf_lnkhist", "comp.funda"],
        "tickers_requested": tickers,
        "tickers_missing_crsp": missing_crsp,
        "tickers_with_fundamentals": with_fund,
        "non_usd_fundamental_rows_dropped": n_non_usd,
        "notes": "Compustat money fields converted from USD millions to dollars. "
                 "Returns are fractions. Prices are absolute values. Do not commit this folder.",
    }
    with open(os.path.join(OUT_DIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nSaved to {OUT_DIR}/")
    print(f"Return rows: {len(ret)} ({manifest['returns_first_date']} to {manifest['returns_last_date']})")
    print(f"Fundamentals rows: {len(fund)}")
    print(f"Not found in CRSP: {missing_crsp}")
    print(f"Found in CRSP but no fundamentals (ETFs, foreign, unlinked): "
          f"{sorted(set(mapping['ticker']) - set(with_fund))}")
    print(f"Lowest price in extract: {ret['price'].min()} (should be above 0)")


if __name__ == "__main__":
    main()