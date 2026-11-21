"""Compare the local Apple WRDS extract with a frozen Yahoo/EDGAR snapshot."""

import argparse
import json
from pathlib import Path

import pandas as pd


def crosscheck(extract: Path, snapshot: Path) -> dict:
    mapping = pd.read_csv(extract / "mapping.csv", dtype={"gvkey": str})
    apple = mapping.loc[mapping["ticker"] == "AAPL"]
    if len(apple) != 1 or pd.isna(apple.iloc[0]["gvkey"]):
        raise ValueError("Expected exactly one AAPL mapping with a Compustat link")
    permno, gvkey = apple.iloc[0][["permno", "gvkey"]]

    returns = pd.read_csv(extract / "returns.csv", index_col="date", parse_dates=True)
    crsp = returns.loc[returns["permno"] == permno, "ret"].sort_index()
    prices = pd.read_csv(snapshot / "price_AAPL_5y.csv", index_col=0, parse_dates=True)
    yahoo = prices["Close"].sort_index().pct_change(fill_method=None)
    if not crsp.index.is_unique or not yahoo.index.is_unique:
        raise ValueError("Duplicate dates in AAPL price series")

    paired = pd.concat({"crsp": crsp, "yahoo": yahoo}, axis=1, join="inner").dropna()
    # Both daily observations must start on the same previous trading date.
    crsp_previous = crsp.index.to_series().shift()
    yahoo_previous = yahoo.index.to_series().shift()
    paired = paired.loc[crsp_previous.loc[paired.index] == yahoo_previous.loc[paired.index]]
    if paired.empty:
        raise ValueError("No overlapping daily returns for AAPL")
    differences = (paired["crsp"] - paired["yahoo"]).abs()

    columns = {
        "revenue": "sale", "net_income": "ni", "eps_diluted": "epsfx",
        "operating_cash_flow": "oancf", "capex": "capx",
    }
    comp = pd.read_csv(extract / "fundamentals.csv", dtype={"gvkey": str},
                       parse_dates=["datadate"])
    comp = comp.loc[comp["gvkey"] == gvkey].sort_values("datadate")
    comp["sale"] = comp["sale"].fillna(comp["revt"])
    sec = pd.read_csv(snapshot / "financials_AAPL.csv", parse_dates=["fiscal_year_end"])
    fiscal = pd.merge_asof(
        sec.sort_values("fiscal_year_end"), comp, left_on="fiscal_year_end",
        right_on="datadate", direction="nearest", tolerance=pd.Timedelta(days=7),
    ).dropna(subset=["datadate"])
    if fiscal.empty or fiscal["datadate"].duplicated().any():
        raise ValueError("Expected unique overlapping Apple annual periods")
    fields = {}
    for edgar_name, comp_name in columns.items():
        difference = (fiscal[edgar_name] - fiscal[comp_name]).abs()
        tolerance = 0.01 if edgar_name == "eps_diluted" else 1_000_000
        fields[edgar_name] = {
            "matched_years": int((difference <= tolerance).sum()),
            "tolerance": tolerance,
        }

    return {
        "ticker": "AAPL",
        "return_overlap": [paired.index[0].date().isoformat(), paired.index[-1].date().isoformat()],
        "return_rows_compared": len(paired),
        "max_daily_gap_bps": round(float(differences.max() * 10_000), 3),
        "daily_gaps_above_one_bp": int((differences > 0.0001).sum()),
        "overlapping_fiscal_years": len(fiscal),
        "financial_fields": fields,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--extract", type=Path, default=Path("data/wrds"))
    args = parser.parse_args()
    result = crosscheck(args.extract, args.snapshot)
    print(json.dumps(result, indent=2))
    if result["daily_gaps_above_one_bp"] or any(
        field["matched_years"] != result["overlapping_fiscal_years"]
        for field in result["financial_fields"].values()
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
