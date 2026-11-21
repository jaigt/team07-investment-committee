"""Find the specific CRSP / Compustat / Fama-French tables this account can use."""
import os
import wrds
from dotenv import load_dotenv

load_dotenv()
db = wrds.Connection(wrds_username=os.getenv("WRDS_USERNAME"))


def show(lib, prefixes=None, limit=80):
    try:
        tables = sorted(db.list_tables(library=lib))
    except Exception as e:
        print(f"\n{lib}: no access: {e}")
        return
    if prefixes:
        tables = [t for t in tables if t.startswith(prefixes)]
    print(f"\n{lib} ({len(tables)} shown):", tables[:limit])


show("crsp", ("dsf", "msf", "stocknames", "dsi", "msi", "ccm"))
show("crsp_a_stock")
show("comp", ("funda", "fundq", "company", "names", "security", "g_"))
show("ff")
show("comp_na_daily_all", ("funda", "company", "names", "security"))
db.close()