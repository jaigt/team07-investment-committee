"""WRDS extract. Needs a WRDS login (WRDS_USERNAME in .env).

    python scripts/fetch_wrds_extract.py --start 2021-01-01 --end 2026-11-30 [--tickers AAPL MSFT] [--with-secd]

Saves CSVs and manifest.json under data/wrds/ (never commit them). The files feed validation, the
horizon-weight fit, and answers when the price source is set to WRDS; the app's Data sources panel runs this
same extract (datalayer/wrds_session.py). The window comes from --start/--end
(default end is today, default start is five years before the end) and is written to the
manifest, which is the only place downstream code reads it from.

  returns.csv              crspq.dsf_v2 daily price, return, volume, market cap
  prices_comp_secd.csv     only with --with-secd: comp.secd prices after the CRSP file ends,
                           adjusted prccd / ajexdi * trfd. Source-labelled, never merged
                           into returns.csv.
  fundamentals_q.csv       comp.fundq quarterly, one row per quarter, with available_date
  fundamentals.csv         comp.funda annual, available_date = fiscal year end + filing lag
Default tickers: the evaluation questions, plus data/universe.json when it exists.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import sys
from datetime import date, timedelta

import pandas as pd
from dotenv import load_dotenv

OUT_DIR = os.path.join("data", "wrds")
QUESTIONS = os.path.join("evaluation", "queries", "questions.csv")
UNIVERSE = os.path.join("data", "universe.json")
FAR = "9999-12-31"
TICKER_RE = r"[A-Z0-9-]{1,10}"
GVKEY_RE = r"\d{6}"
DATE_RE = r"\d{4}-\d{2}-\d{2}"

# Compustat reports money in USD millions; shares (cshoq) are in millions too.
ANNUAL_MONEY = ["sale", "revt", "ni", "oiadp", "oancf", "capx", "at", "seq"]
ANNUAL_COLS = ANNUAL_MONEY + ["epsfx"]
QUARTERLY_MONEY = ["saleq", "revtq", "niq", "oiadpq", "oancfy", "capxy", "atq", "seqq",
                   "cheq", "dlcq", "dlttq", "cshoq"]
QUARTERLY_COLS = QUARTERLY_MONEY + ["epsfxq", "dvpsxq"]   # per-share fields are not scaled
ANNUAL_LAG_DAYS = 90      # 10-K deadline is 60-90 days after year end
QUARTERLY_LAG_DAYS = 60   # 10-Q deadline is 40-45 days after quarter end, plus margin


def tickers_from_questions(path: str) -> list[str]:
    found = set()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for t in (row.get("tickers") or "").split(";"):
                t = t.strip().upper()
                if t and "." not in t:          # skip non-US listings such as 7203.T
                    found.add(t)
    return sorted(found)


def tickers_from_universe(path: str) -> list[str]:
    """Benchmark plus every size bucket; empty when the file does not exist."""
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        u = json.load(f)
    found = {str(u.get("benchmark") or "").upper()}
    for bucket in ("large", "mid", "small"):
        found.update(str(t).upper() for t in u.get(bucket) or [])
    return sorted(t for t in found if t and "." not in t)


def sql_strings(values, pattern: str) -> str:
    for v in values:
        if not re.fullmatch(pattern, str(v)):
            raise ValueError(f"unexpected value {v!r}")
    return ",".join(f"'{v}'" for v in values)


def sql_ints(values) -> str:
    return ",".join(str(int(v)) for v in values)


def sql_date(value: str) -> str:
    if not re.fullmatch(DATE_RE, value):
        raise ValueError(f"expected YYYY-MM-DD, got {value!r}")
    return value


def present_columns(db, library: str, table: str, wanted: list[str]) -> list[str]:
    """Keep the wanted columns this table has; say which are absent instead of failing the query."""
    have = {str(c).lower() for c in db.describe_table(library=library, table=table)["name"]}
    missing = [c for c in wanted if c not in have]
    if missing:
        print(f"WARNING: {library}.{table} has no column(s) {missing}; they will be empty")
    return [c for c in wanted if c in have]


def crsp_library(db, table: str) -> str:
    """`crspq` (quarterly update) when this account can read the table there, otherwise the annual `crsp`,
    which stops at the last year end and so misses later ticker changes and links."""
    try:
        db.describe_table(library="crspq", table=table)
        return "crspq"
    except Exception as e:
        print(f"WARNING: crspq.{table} is not readable ({type(e).__name__}); using crsp.{table}, "
              "which ends at the last annual update")
        return "crsp"


def add_available_date(df: pd.DataFrame, lag_days: int) -> pd.DataFrame:
    """available_date = rdq when it is a real date on or after datadate, else datadate + lag."""
    df = df.copy()
    datadate = pd.to_datetime(df["datadate"])
    rdq = pd.to_datetime(df["rdq"]) if "rdq" in df.columns else pd.Series(pd.NaT, index=df.index)
    use_rdq = rdq.notna() & (rdq >= datadate)
    df["available_date"] = rdq.where(use_rdq, datadate + timedelta(days=lag_days)).dt.strftime("%Y-%m-%d")
    df["available_basis"] = use_rdq.map({True: "rdq", False: f"datadate+{lag_days}d"})
    df["datadate"] = datadate.dt.strftime("%Y-%m-%d")
    if "rdq" in df.columns:
        df["rdq"] = rdq.dt.strftime("%Y-%m-%d")
    return df


def fetch_returns(db, permnos, start: str, end: str) -> pd.DataFrame:
    cols = present_columns(db, "crspq", "dsf_v2", ["dlyvol", "dlycap", "dlyopen", "dlyhigh", "dlylow"])
    extra = "".join(f", {c}" for c in cols)
    ret = db.raw_sql(
        f"select permno, dlycaldt, dlyprc, dlyret, dlyretx{extra} from crspq.dsf_v2 "
        f"where permno in ({sql_ints(permnos)}) and dlycaldt >= '{sql_date(start)}' "
        f"and dlycaldt <= '{sql_date(end)}' order by permno, dlycaldt")
    ret = ret.rename(columns={"dlycaldt": "date", "dlyprc": "price", "dlyret": "ret",
                              "dlyretx": "ret_ex_div", "dlyvol": "volume", "dlycap": "cap_usd",
                              "dlyopen": "open", "dlyhigh": "high", "dlylow": "low"})
    for c in ("volume", "cap_usd", "open", "high", "low"):
        if c not in ret.columns:
            ret[c] = float("nan")
    ret["price"] = ret["price"].abs()
    for c in ("open", "high", "low"):
        ret[c] = ret[c].abs()          # as traded, like price; the loader scales them to the adjusted close
    ret["cap_usd"] = ret["cap_usd"] * 1000      # dlycap is in USD thousands
    ret["date"] = pd.to_datetime(ret["date"]).dt.strftime("%Y-%m-%d")
    return ret[["permno", "date", "price", "ret", "ret_ex_div", "volume", "cap_usd", "open", "high", "low"]]


def fetch_secd(db, tickers, after: str, end: str) -> pd.DataFrame:
    """comp.secd daily prices from `after` (the last CRSP day, kept as the overlap day that links the two series), adjusted for splits and dividends."""
    cols = present_columns(db, "comp", "secd", ["cshtrd", "prcod", "prchd", "prcld"])
    extra = "".join(f", d.{c}" for c in cols)
    raw = db.raw_sql(
        f"select s.tic as ticker, d.gvkey, d.iid, d.datadate, d.prccd, d.ajexdi, d.trfd{extra} "
        "from comp.secd d join comp.security s on d.gvkey = s.gvkey and d.iid = s.iid "
        f"where s.tic in ({sql_strings(tickers, TICKER_RE)}) and d.datadate >= '{sql_date(after)}' "
        f"and d.datadate <= '{sql_date(end)}' and d.curcdd = 'USD' and d.prccd > 0 "
        "order by s.tic, d.datadate")
    if raw.empty:
        return pd.DataFrame(columns=["ticker", "gvkey", "iid", "date", "price_raw",
                                     "adj_price", "adj_basis", "volume", "adj_open", "adj_high", "adj_low", "source"])
    # one security per ticker: the issue with the most rows
    counts = raw.groupby(["ticker", "gvkey", "iid"]).size().rename("n").reset_index()
    for t, grp in counts.groupby("ticker"):
        if len(grp) > 1:
            print(f"WARNING: {t} has several comp.secd securities; using the one with most rows")
    keep = counts.sort_values(["ticker", "n"], ascending=[True, False]).groupby("ticker").head(1)
    raw = raw.merge(keep[["ticker", "gvkey", "iid"]], on=["ticker", "gvkey", "iid"])
    for c in ("cshtrd", "prcod", "prchd", "prcld"):
        if c not in raw.columns:
            raw[c] = float("nan")

    out = []
    for _, g in raw.groupby("ticker"):
        g = g.copy()
        total = g["trfd"].notna().any()      # a ticker with no total-return factor gets price-only
        inputs = ["prccd", "ajexdi", "trfd"] if total else ["prccd", "ajexdi"]
        valid = g[inputs].gt(0).fillna(False).all(axis=1)
        adj = g["prccd"] / g["ajexdi"] * (g["trfd"] if total else 1)
        g["adj_price"] = adj.where(valid)
        g["adj_basis"] = "total_return" if total else "price_only"
        factor = (g["ajexdi"].rdiv(1.0) * (g["trfd"] if total else 1)).where(valid)
        for raw_col, name in (("prcod", "adj_open"), ("prchd", "adj_high"), ("prcld", "adj_low")):
            g[name] = g[raw_col] * factor
        out.append(g)
    df = pd.concat(out).rename(columns={"datadate": "date", "prccd": "price_raw", "cshtrd": "volume"})
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    df["source"] = "comp.secd"
    return df[["ticker", "gvkey", "iid", "date", "price_raw", "adj_price", "adj_basis",
               "volume", "adj_open", "adj_high", "adj_low", "source"]]


def fetch_fundamentals(db, gvkeys, start: str):
    """Annual (comp.funda) and quarterly (comp.fundq) rows for USD reporters."""
    gv = sql_strings(gvkeys, GVKEY_RE)
    filt = "indfmt='INDL' and datafmt='STD' and popsrc='D' and consol='C'"
    first_year = int(start[:4]) - 2

    acols = present_columns(db, "comp", "funda", ANNUAL_COLS)
    annual = db.raw_sql(
        f"select gvkey, datadate, fyear, curcd, conm{''.join(', ' + c for c in acols)} "
        f"from comp.funda where gvkey in ({gv}) and {filt} and fyear >= {first_year} "
        "order by gvkey, datadate")
    qcols = present_columns(db, "comp", "fundq", QUARTERLY_COLS + ["rdq"])
    quarterly = db.raw_sql(
        f"select gvkey, datadate, fyearq, fqtr, datafqtr, curcdq{''.join(', ' + c for c in qcols)} "
        f"from comp.fundq where gvkey in ({gv}) and {filt} and fyearq >= {first_year} "
        "order by gvkey, datadate")

    n_non_usd = int((annual["curcd"] != "USD").sum()) + int((quarterly["curcdq"] != "USD").sum())
    annual = annual[annual["curcd"] == "USD"].copy()
    quarterly = quarterly[quarterly["curcdq"] == "USD"].copy()
    for df, money, cols in ((annual, ANNUAL_MONEY, ANNUAL_COLS),
                            (quarterly, QUARTERLY_MONEY, QUARTERLY_COLS)):
        for c in cols:
            if c not in df.columns:
                df[c] = float("nan")
        for c in money:
            df[c] = df[c] * 1_000_000
    if "rdq" not in quarterly.columns:
        quarterly["rdq"] = pd.NaT
    annual = add_available_date(annual, ANNUAL_LAG_DAYS)
    quarterly = add_available_date(quarterly, QUARTERLY_LAG_DAYS)
    return annual, quarterly, n_non_usd


def extract(db, tickers: list[str], start: str, end: str, out_dir: str = OUT_DIR,
            with_secd: bool = False, universe_used: bool = False) -> dict:
    """Run every query on `db` and write the files plus manifest.json. Returns the manifest."""
    sql_date(start)
    sql_date(end)
    if start > end:
        raise ValueError(f"--start {start} is after --end {end}")
    os.makedirs(out_dir, exist_ok=True)

    # ticker -> permno (latest name record per ticker)
    names_table = f"{crsp_library(db, 'stocknames_v2')}.stocknames_v2"
    names = db.raw_sql(
        f"select permno, ticker, issuernm, nameenddt from {names_table} "
        f"where ticker in ({sql_strings(tickers, TICKER_RE)})")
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

    ret = fetch_returns(db, permnos, start, end)

    # permno -> gvkey (primary links, newest first)
    link_table = f"{crsp_library(db, 'ccmxpf_lnkhist')}.ccmxpf_lnkhist"
    link = db.raw_sql(
        f"select gvkey, lpermno, linkprim, linktype, linkenddt from {link_table} "
        f"where lpermno in ({sql_ints(permnos)}) and linktype in ('LC','LU') "
        "and linkprim in ('P','C')")
    link["linkenddt"] = link["linkenddt"].astype(str).replace({"None": FAR, "NaT": FAR, "nan": FAR})
    link["prim_rank"] = (link["linkprim"] != "P").astype(int)
    link = (link.sort_values(["lpermno", "prim_rank", "linkenddt"], ascending=[True, True, False])
                .groupby("lpermno").head(1))
    mapping = (mapping.merge(link[["lpermno", "gvkey"]], left_on="permno", right_on="lpermno",
                             how="left").drop(columns="lpermno"))

    gvkeys = sorted(mapping["gvkey"].dropna().unique())
    annual, quarterly, n_non_usd = (pd.DataFrame(), pd.DataFrame(), 0)
    if gvkeys:
        annual, quarterly, n_non_usd = fetch_fundamentals(db, gvkeys, start)

    secd = None
    crsp_last = ret["date"].max() if len(ret) else None
    if with_secd and crsp_last is not None:
        secd = fetch_secd(db, sorted(mapping["ticker"]), crsp_last, end)

    mapping.to_csv(os.path.join(out_dir, "mapping.csv"), index=False)
    ret.to_csv(os.path.join(out_dir, "returns.csv"), index=False)
    annual.to_csv(os.path.join(out_dir, "fundamentals.csv"), index=False)
    quarterly.to_csv(os.path.join(out_dir, "fundamentals_q.csv"), index=False)
    secd_path = os.path.join(out_dir, "prices_comp_secd.csv")
    if secd is not None:
        secd.to_csv(secd_path, index=False)
    elif os.path.exists(secd_path):
        os.remove(secd_path)        # a stale file from an earlier run would not match this manifest

    with_fund = (sorted(mapping.merge(quarterly[["gvkey"]].drop_duplicates(), on="gvkey")["ticker"])
                 if len(quarterly) else [])
    manifest = {
        "extract_date": date.today().isoformat(),
        "start": start,
        "end": end,
        "returns_first_date": ret["date"].min() if len(ret) else None,
        "returns_last_date": crsp_last,
        "n_return_rows": int(len(ret)),
        "returns_table": "crspq.dsf_v2",
        "tables": ["crspq.dsf_v2", names_table, link_table,
                   "comp.fundq", "comp.funda"] + (["comp.secd"] if secd is not None else []),
        "secd": None if secd is None else {
            "n_rows": int(len(secd)),
            "first_date": secd["date"].min() if len(secd) else None,
            "overlap_date": crsp_last,     # first row: the last CRSP day, used to chain this series onto CRSP
            "last_date": secd["date"].max() if len(secd) else None,
            "adjustment": "prccd / ajexdi * trfd (price-only when a ticker has no trfd)",
            "file": "prices_comp_secd.csv",
        },
        "filing_lag_days": {"annual": ANNUAL_LAG_DAYS, "quarterly": QUARTERLY_LAG_DAYS},
        "n_fundq_rows": int(len(quarterly)),
        "n_funda_rows": int(len(annual)),
        "tickers_requested": tickers,
        "universe_file_used": universe_used,
        "tickers_missing_crsp": missing_crsp,
        "tickers_with_fundamentals": with_fund,
        "non_usd_fundamental_rows_dropped": n_non_usd,
        "notes": "Compustat money fields and shares converted from millions. Returns are "
                 "fractions. Prices are absolute values. cap_usd is dlycap times 1000. "
                 "available_date is rdq when present, else datadate plus the filing lag. "
                 "Do not commit this folder.",
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def refresh_secd(db, out_dir: str = OUT_DIR, end: str | None = None) -> dict:
    """Re-pull only the comp.secd days after CRSP's last day, for the tickers already in the extract.

    Takes seconds instead of the full pull. It rewrites prices_comp_secd.csv and the `secd` block of manifest.json
    and leaves every other file alone, so it needs an existing extract made with --with-secd or without it.
    """
    manifest_path = os.path.join(out_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        raise FileNotFoundError("No WRDS extract yet; run the full extract first.")
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    crsp_last = manifest.get("returns_last_date")
    if not crsp_last:
        raise ValueError("The extract has no CRSP return dates to continue from.")
    end = end or date.today().isoformat()
    tickers = sorted(pd.read_csv(os.path.join(out_dir, "mapping.csv"))["ticker"].dropna().astype(str).unique())
    secd = fetch_secd(db, tickers, crsp_last, end)
    secd.to_csv(os.path.join(out_dir, "prices_comp_secd.csv"), index=False)
    manifest["secd"] = {
        "n_rows": int(len(secd)),
        "first_date": secd["date"].min() if len(secd) else None,
        "overlap_date": crsp_last,
        "last_date": secd["date"].max() if len(secd) else None,
        "adjustment": "prccd / ajexdi * trfd (price-only when a ticker has no trfd)",
        "file": "prices_comp_secd.csv",
        "refreshed": date.today().isoformat(),
    }
    if "comp.secd" not in manifest.get("tables", []):
        manifest.setdefault("tables", []).append("comp.secd")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", help="first return date, YYYY-MM-DD (default: five years before --end)")
    ap.add_argument("--end", help="last return date, YYYY-MM-DD (default: today)")
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--with-secd", action="store_true",
                    help="also pull comp.secd prices for the days after the CRSP file ends")
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--secd-only", action="store_true",
                    help="only refresh the comp.secd days after CRSP's last day (needs an existing extract)")
    args = ap.parse_args(argv)
    load_dotenv()
    import wrds     # imported here so tests and the loaders work without the wrds package

    end = args.end or date.today().isoformat()
    start = args.start or (date.fromisoformat(end) - timedelta(days=int(5 * 365.25))).isoformat()
    if args.tickers:
        tickers = sorted({t.upper() for t in args.tickers})
        universe_used = False
    else:
        from_universe = tickers_from_universe(UNIVERSE)
        tickers = sorted(set(tickers_from_questions(QUESTIONS)) | set(from_universe))
        universe_used = bool(from_universe)
    print(f"Tickers requested ({len(tickers)}): {tickers}\nWindow {start} to {end}")

    db = wrds.Connection(wrds_username=os.getenv("WRDS_USERNAME"))
    if args.secd_only:
        try:
            manifest = refresh_secd(db, args.out, args.end)
        finally:
            db.close()
        print(f"comp.secd rows: {manifest['secd']['n_rows']} "
              f"({manifest['secd']['first_date']} to {manifest['secd']['last_date']})")
        return
    try:
        manifest = extract(db, tickers, start, end, args.out, args.with_secd, universe_used)
    finally:
        db.close()

    print(f"\nSaved to {args.out}/")
    print(f"Return rows: {manifest['n_return_rows']} "
          f"({manifest['returns_first_date']} to {manifest['returns_last_date']})")
    if manifest["secd"]:
        print(f"comp.secd rows: {manifest['secd']['n_rows']} "
              f"({manifest['secd']['first_date']} to {manifest['secd']['last_date']})")
    print(f"Quarterly rows: {manifest['n_fundq_rows']}, annual rows: {manifest['n_funda_rows']}")
    print(f"Not found in CRSP: {manifest['tickers_missing_crsp']}")


if __name__ == "__main__":
    main(sys.argv[1:])
