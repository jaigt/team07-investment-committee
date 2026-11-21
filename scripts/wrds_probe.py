"""List what this WRDS account can see. Run once: python scripts/wrds_probe.py"""
import os
import wrds
from dotenv import load_dotenv

load_dotenv()
db = wrds.Connection(wrds_username=os.getenv("WRDS_USERNAME"))
libs = sorted(db.list_libraries())
print("Libraries:", [l for l in libs if l in ("crsp", "comp", "ff", "crsp_a_stock", "comp_na_daily_all")] or libs[:40])
for lib in ("crsp", "comp"):
    try:
        print(lib, db.list_tables(library=lib)[:60])
    except Exception as e:
        print(lib, "no access:", e)
db.close()