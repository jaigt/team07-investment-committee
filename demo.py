"""Demo: briefer -> draft -> fact checker, on mock data. Run: python3 demo.py"""
import sys, pathlib
root = pathlib.Path(__file__).parent
sys.path.insert(0, str(root))
for p in ("agents/market-briefer", "agents/fact-checker"):
    sys.path.insert(0, str(root / p))
import briefer, factcheck
from common.sqlite_log import SqliteToolLog

M = briefer.load_json(root / "data/mock/market.json")
H = briefer.load_json(root / "data/mock/holdings.json")
import os, tempfile
RUN = "demo-run-1"
log = SqliteToolLog(os.path.join(tempfile.mkdtemp(), "demo.db"))   # throwaway database
mkt = briefer.market_brief(M, log, RUN)
pf = briefer.portfolio_brief(M, H, log, RUN)

print("== TOOL LOG ==")
for e in log.for_run(RUN):
    print(f"#{e['id']} run={e['run_id']} {e['tool']} source={e['source']} as_of={e['as_of_date']} derived={e['derived']}")

draft = briefer.render_text(mkt, pf)
print("\n== 1. HONEST DRAFT ==\n" + draft)
r = factcheck.check(draft, log.for_run(RUN), RUN)
print(f"-> verified {len(r.verified)} numbers, dropped {len(r.dropped)}")
print(r.report())

bad = draft.replace("moved -1.60%", "moved -6.10%").replace("$603.9", "$630.9")
print("\n== 2. DRAFT WITH TWO INVENTED NUMBERS ==")
r = factcheck.check(bad, log.for_run(RUN), RUN)
print("dropped:", [c.text for c in r.dropped])
print("\n== CLEAN ANSWER ==\n" + r.clean_text)
