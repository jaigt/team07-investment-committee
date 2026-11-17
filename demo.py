"""Demo: briefer -> draft -> fact checker, on mock data. Run: python3 demo.py"""
import sys, pathlib
root = pathlib.Path(__file__).parent
for p in ("common", "agents/market-briefer", "agents/fact-checker"):
    sys.path.insert(0, str(root / p))
import briefer, factcheck
from toollog import ToolLog

M = briefer.load_json(root / "data/mock/market.json")
H = briefer.load_json(root / "data/mock/holdings.json")
log = ToolLog()
RUN = "demo-run-1"
mkt = briefer.market_brief(M, log, RUN)
pf = briefer.portfolio_brief(M, H, log, RUN)

print("== TOOL LOG ==")
for e in log.entries:
    print(f"#{e['id']} run={e['run_id']} {e['tool']} source={e['source']} as_of={e['as_of_date']} derived={e['derived']}")

draft = briefer.render_text(mkt, pf)
print("\n== 1. HONEST DRAFT ==\n" + draft)
r = factcheck.check(draft, log.entries, RUN)
print(f"-> verified {len(r.verified)} numbers, dropped {len(r.dropped)}")
print(r.report())

bad = draft.replace("moved -1.6%", "moved -6.1%").replace("$603.9", "$630.9")
print("\n== 2. DRAFT WITH TWO INVENTED NUMBERS ==")
r = factcheck.check(bad, log.entries, RUN)
print("dropped:", [c.text for c in r.dropped])
print("\n== CLEAN ANSWER ==\n" + r.clean_text)
