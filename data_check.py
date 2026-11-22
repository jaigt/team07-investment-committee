"""Smoke test: confirms each data source is reachable. Run: python data_check.py"""
import io, os, zipfile
import requests
import yfinance as yf
from dotenv import load_dotenv

load_dotenv()
UA = os.getenv("SEC_USER_AGENT")
FRED_KEY = os.getenv("FRED_API_KEY")
SEC_HEADERS = {"User-Agent": UA or ""}
AAPL_CIK = "0000320193"


def check(name, fn):
    try:
        print(f"[OK]   {name}: {fn()}")
    except Exception as e:
        detail = str(e).replace(FRED_KEY, "[redacted]") if FRED_KEY else str(e)
        print(f"[FAIL] {name}: {type(e).__name__}: {detail}")


def yf_prices():
    out = []
    for t in ["AAPL", "TSM", "ASML", "VTI", "7203.T"]:
        df = yf.Ticker(t).history(period="1y")
        out.append(f"{t}={len(df)} rows")
    return ", ".join(out)


def yf_earnings():
    return str(yf.Ticker("AAPL").get_earnings_dates(limit=4).index[:2].tolist())


def edgar_facts():
    r = requests.get(
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{AAPL_CIK}.json",
        headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return f"{len(r.json()['facts']['us-gaap'])} us-gaap concepts"


def edgar_submissions():
    r = requests.get(
        f"https://data.sec.gov/submissions/CIK{AAPL_CIK}.json",
        headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return f"{len(r.json()['filings']['recent']['form'])} recent filings"


def edgar_tickers():
    r = requests.get("https://www.sec.gov/files/company_tickers.json",
                     headers=SEC_HEADERS, timeout=30)
    r.raise_for_status()
    return f"{len(r.json())} tickers"


def fred():
    if not FRED_KEY or FRED_KEY.startswith("your_"):
        return "SKIPPED (no key in .env)"
    r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                     params={"series_id": "DGS10", "api_key": FRED_KEY,
                             "file_type": "json", "limit": 3,
                             "sort_order": "desc"}, timeout=30)
    r.raise_for_status()
    return f"latest obs: {r.json()['observations'][0]}"


def french():
    url = ("https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
           "F-F_Research_Data_Factors_daily_CSV.zip")
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    text = z.read(z.namelist()[0]).decode("latin-1")
    return f"downloaded, {len(text.splitlines())} lines"


if __name__ == "__main__":
    if not UA:
        print("WARNING: set SEC_USER_AGENT in .env or EDGAR will reject you")
    check("yfinance prices", yf_prices)
    check("yfinance earnings dates", yf_earnings)
    check("EDGAR companyfacts", edgar_facts)
    check("EDGAR submissions", edgar_submissions)
    check("EDGAR ticker->CIK map", edgar_tickers)
    check("FRED", fred)
    check("Ken French factors", french)
