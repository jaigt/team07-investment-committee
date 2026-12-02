"""Compare CRSP daily returns (crspq.dsf_v2) with returns rebuilt from comp.secd prices.

    python scripts/check_wrds_overlap.py [--start YYYY-MM-DD --end YYYY-MM-DD] [--output new.csv]

Needs a WRDS login. The window defaults to the extract manifest (data/wrds/manifest.json:
returns_first_date to returns_last_date), and the expected number of paired days per ticker
is the number of CRSP return days in that window, so a day missing on either side shows up as
a shortfall. Exits 1 on any shortfall or any gap above one basis point.
"""

import argparse
import json
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv


def compare(db, mapping, start, end):
    params = {
        "tickers": tuple(mapping["ticker"]),
        "permnos": tuple(mapping["permno"].map(int)),
        "start": start,
        "end": end,
    }
    securities = db.raw_sql("""
        SELECT DISTINCT s.tic AS ticker, s.gvkey, s.iid
        FROM comp.security s JOIN comp.secd d USING (gvkey, iid)
        WHERE s.tic IN %(tickers)s AND d.datadate = %(end)s
          AND d.curcdd = 'USD' AND d.prccd > 0
    """, params=params)
    if set(securities["ticker"]) != set(mapping["ticker"]) or securities["ticker"].duplicated().any():
        raise ValueError("Expected one USD Compustat security per mapped ticker")

    crsp = db.raw_sql("""
        SELECT permno, dlycaldt AS date, dlyret, dlyretx
        FROM crspq.dsf_v2
        WHERE permno IN %(permnos)s AND dlycaldt BETWEEN %(start)s AND %(end)s
    """, params=params, date_cols=["date"]).merge(mapping, on="permno", validate="many_to_one")
    params["security_pairs"] = tuple(securities[["gvkey", "iid"]].itertuples(index=False, name=None))
    comp = db.raw_sql("""
        SELECT gvkey, iid, datadate AS date, prccd, ajexdi, trfd
        FROM comp.secd
        WHERE (gvkey, iid) IN %(security_pairs)s AND curcdd = 'USD'
          AND datadate BETWEEN %(start)s AND %(end)s
    """, params=params, date_cols=["date"]).merge(securities, on=["gvkey", "iid"], validate="many_to_one")

    for frame in (crsp, comp):
        frame.sort_values(["ticker", "date"], inplace=True)
        frame["previous_date"] = frame.groupby("ticker")["date"].shift()

    rows = []
    for ticker in sorted(mapping["ticker"]):
        prices = comp.loc[comp["ticker"] == ticker].copy()
        use_price = prices["trfd"].isna().all()
        inputs = ["prccd", "ajexdi"] if use_price else ["prccd", "ajexdi", "trfd"]
        valid = prices[inputs].gt(0).fillna(False).all(axis=1)
        index = prices["prccd"] / prices["ajexdi"]
        if not use_price:
            index = index * prices["trfd"]
        prices["comp_return"] = index.where(valid).pct_change(fill_method=None)
        paired = crsp.loc[crsp["ticker"] == ticker].merge(
            prices, on=["ticker", "date", "previous_date"], validate="one_to_one"
        )
        crsp_return = "dlyretx" if use_price else "dlyret"
        gaps = ((paired[crsp_return] - paired["comp_return"]).abs() * 10_000).dropna()
        # CRSP return days after the first one in the window; each needs a Compustat pair
        expected = int(crsp.loc[crsp["ticker"] == ticker, "date"].nunique()) - 1
        rows.append({
            "ticker": ticker,
            "check": "price_return" if use_price else "total_return",
            "paired_days": len(gaps),
            "expected_days": expected,
            "max_gap_bps": gaps.max(),
            "days_above_one_bp": int((gaps > 1).sum()),
        })
    return pd.DataFrame(rows).set_index("ticker")


def window(manifest_path, start, end):
    """Window from the manifest unless given; an explicit window must sit inside it."""
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    first, last = manifest["returns_first_date"], manifest["returns_last_date"]
    start, end = start or first, end or last
    if not first <= start <= end <= last:
        raise SystemExit(f"Window {start} to {end} is outside the extract ({first} to {last})")
    return start, end


def failed(summary):
    return bool(summary["paired_days"].ne(summary["expected_days"]).any()
                or summary["expected_days"].le(0).any()
                or summary["days_above_one_bp"].gt(0).any())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", type=Path, default=Path("data/wrds/mapping.csv"))
    parser.add_argument("--manifest", type=Path, default=Path("data/wrds/manifest.json"))
    parser.add_argument("--start", help="first date, default from the manifest")
    parser.add_argument("--end", help="last date, default from the manifest")
    parser.add_argument("--output", type=Path, help="Optional path for the aggregate CSV")
    args = parser.parse_args()
    mapping = pd.read_csv(args.mapping, usecols=["ticker", "permno"])
    if mapping.empty or mapping["ticker"].duplicated().any():
        parser.error("Expected a nonempty mapping with unique tickers")
    start, end = window(args.manifest, args.start, args.end)
    print(f"Window {start} to {end}")
    load_dotenv()
    import wrds
    username = os.getenv("WRDS_USERNAME") or input("WRDS username: ")
    db = wrds.Connection(wrds_username=username)
    try:
        summary = compare(db, mapping, start, end)
    finally:
        db.close()
    print(summary.round(5).to_string())
    if args.output:
        summary.to_csv(args.output, float_format="%.5f", mode="x")
    if failed(summary):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
