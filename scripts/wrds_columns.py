"""Print column names of the WRDS tables we plan to use."""
import os
import wrds
from dotenv import load_dotenv

load_dotenv()
db = wrds.Connection(wrds_username=os.getenv("WRDS_USERNAME"))

TARGETS = [("crsp", "dsf_v2"), ("crsp", "stocknames_v2"), ("crsp", "ccmxpf_lnkhist"),
           ("comp", "funda"), ("comp", "company"), ("ff", "factors_daily")]
# funda has hundreds of columns, so only report the ones we care about
INTEREST = {
    "funda": ["gvkey", "datadate", "fyear", "indfmt", "datafmt", "popsrc", "consol", "curcd",
              "at", "sale", "revt", "ni", "oiadp", "oancf", "capx", "seq", "epsfx", "conm", "tic"],
    "company": ["gvkey", "conm", "tic", "cik", "sic", "loc", "fic"],
}

for lib, tbl in TARGETS:
    try:
        cols = list(db.describe_table(library=lib, table=tbl)["name"])
    except Exception as e:
        print(f"\n{lib}.{tbl}: {e}")
        continue
    if tbl in INTEREST:
        have = [c for c in INTEREST[tbl] if c in cols]
        missing = [c for c in INTEREST[tbl] if c not in cols]
        print(f"\n{lib}.{tbl} ({len(cols)} columns). Wanted columns present: {have}. Missing: {missing}")
    else:
        print(f"\n{lib}.{tbl} ({len(cols)} columns): {cols}")
db.close()