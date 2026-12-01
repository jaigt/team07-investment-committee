"""Capture evaluation inputs and report missing sources before publishing a snapshot."""
import argparse
import csv
import importlib.metadata
import json
import os
from datetime import date
from pathlib import Path

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import earnings, edgar, factors, fundamentals, holdings, prices, rates

QUESTIONS = Path("evaluation/queries/questions_draft.csv")
PEER_FILE = Path("data/peer_groups.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/cache/snapshots"))
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    args = parser.parse_args()
    day = date.today().isoformat()
    root = args.output / day
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    if manifest_path.exists() and json.loads(manifest_path.read_text())["ready"]:
        parser.error(f"{root} is already sealed")

    with args.questions.open(newline="", encoding="utf-8") as handle:
        questions = list(csv.DictReader(handle))
    tickers = {t for q in questions for t in q["tickers"].split(";") if t}
    sectors = {t for q in questions if "value" in q["expected_agents"].split(";")
               for t in q["tickers"].split(";")}
    peer_config = json.loads(PEER_FILE.read_text(encoding="utf-8"))
    peers = {t for group in peer_config["groups"].values() if sectors.intersection(group)
             for t in group}
    (root / "peer_groups.json").write_text(json.dumps(peer_config, indent=2), encoding="utf-8")
    (root / "questions.csv").write_bytes(args.questions.read_bytes())
    tickers.update(peers)
    value_tickers = sectors | peers
    valuation_filers = value_tickers - {"VTI", "QQQ", "SPY", "ZZZZ"}
    banks = set(peer_config["groups"].get("banks", []))
    os.environ.update(EVALUATION_AS_OF=day, EVALUATION_CACHE=str(root), EVALUATION_CAPTURE="1")
    log = SqliteToolLog(str(root / "capture.sqlite"))
    new_run()
    failures = []
    availability = {}

    def collect(key, fn, *values, required=True, **options):
        try:
            result = fn(*values, log=log, **options)
            if hasattr(result, "to_csv"):
                result.to_csv(root / f"{key}.csv")
            else:
                (root / f"{key}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            availability[key] = "ok"
            return result
        except prices.DataUnavailable as exc:
            availability[key] = str(exc)
            if required:
                failures.append(key)

    for ticker in sorted(tickers):
        collect(f"price_{ticker}", prices.get_prices, ticker, required=ticker != "ZZZZ")
        if ticker != "ZZZZ":
            for period in ("1mo", "2y"):
                collect(f"price_{ticker}_{period}", prices.get_prices, ticker, period)
        if ticker in valuation_filers - {"TSM"}:
            history = collect(f"price_{ticker}_5y", prices.get_prices, ticker, "5y")
            if history is not None and "Dividends" not in history:
                availability[f"price_{ticker}_5y"] = "Missing Dividends column"
                failures.append(f"price_{ticker}_5y")
    for ticker in sorted(value_tickers - {"VTI"}):
        collect(f"financials_{ticker}", edgar.get_financials, ticker, years=5,
                required=ticker not in {"TSM", "QQQ", "ZZZZ"})
    for ticker in sorted(valuation_filers | {"AAPL", "TSLA"}):
        forms = ("20-F", "6-K") if ticker == "TSM" else ("8-K",)
        collect(f"filings_{ticker}", edgar.get_filings, ticker, forms=forms, limit=100)
        if ticker in valuation_filers:
            # The required annual export handles Exxon's predecessor CIK. The newer
            # fundamentals reader can lack annual facts after the redomiciliation.
            profile = collect(f"fundamentals_{ticker}", fundamentals.get_fundamentals,
                              ticker, years=5, required=ticker != "XOM")
            if profile is not None:
                issue = None
                if "foreign_filer" not in profile:
                    issue = "Missing filer profile"
                elif ticker in banks and not profile.get("financial"):
                    issue = "Missing financial-sector SIC classification"
                if issue:
                    availability[f"fundamentals_{ticker}"] = issue
                    failures.append(f"fundamentals_{ticker}")
    for ticker in ("AAPL", "TSLA", "TSM", "VTI"):
        collect(f"earnings_{ticker}", earnings.get_earnings_dates, ticker,
                required=ticker == "AAPL")
    collect("factors", factors.get_factors)
    collect("rates", rates.get_rates)
    holdings.import_holdings("data/sample_holdings.csv", portfolio="demo", log=log)
    collect("holdings_demo", holdings.get_holdings, "demo")
    if availability.get("price_ZZZZ") == "ok":
        failures.append("price_ZZZZ (negative control resolved)")
    manifest = {
        "as_of": day, "ready": not failures, "required_failures": failures,
        "availability": availability,
        "versions": {name: importlib.metadata.version(name)
                     for name in ("pandas", "numpy", "yfinance", "requests")},
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"{root}: {len(failures)} required inputs failed")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
