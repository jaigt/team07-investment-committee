"""Print, for each WRDS table of interest, which of the wanted columns it has."""
import os
import wrds
from dotenv import load_dotenv

load_dotenv()
db = wrds.Connection(wrds_username=os.getenv("WRDS_USERNAME"))

TARGETS = [("crspq", "dsf_v2"), ("crspq", "stocknames_v2"), ("crspq", "ccmxpf_lnkhist"),
           ("crsp", "dsf_v2"), ("crsp", "stocknames_v2"), ("crsp", "ccmxpf_lnkhist"),
           ("comp", "funda"), ("comp", "fundq"), ("comp", "secd"), ("comp", "company"), ("ff", "factors_daily")]
# funda has hundreds of columns, so only report the ones we care about
INTEREST = {
    "funda": ["gvkey", "datadate", "fyear", "indfmt", "datafmt", "popsrc", "consol", "curcd",
              "at", "sale", "revt", "ni", "oiadp", "oancf", "capx", "seq", "epsfx", "conm", "tic"],
    "fundq": ["gvkey", "datadate", "rdq", "fyearq", "fqtr", "datafqtr", "curcdq", "saleq", "revtq", "niq",
              "oiadpq", "oancfy", "capxy", "atq", "seqq", "epsfxq", "cheq", "dlcq", "dlttq", "cshoq", "dvpsxq"],
    "secd": ["gvkey", "iid", "datadate", "prccd", "ajexdi", "trfd", "cshtrd", "curcdd"],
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
