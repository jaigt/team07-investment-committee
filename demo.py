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
mkt = briefer.market_brief(M, log)
pf = briefer.portfolio_brief(M, H, log)

print("== TOOL LOG ==")
for e in log.entries:
    print(f"#{e['id']} {e['tool']} {e['args']}")

draft = briefer.render_text(mkt, pf)
print("\n== 1. HONEST DRAFT ==\n" + draft)
r = factcheck.check(draft, log.entries)
print(f"-> verified {len(r.verified)} numbers, dropped {len(r.dropped)}")

bad = draft.replace("moved -1.6%", "moved -6.1%").replace("$603.9", "$630.9")
print("\n== 2. DRAFT WITH TWO INVENTED NUMBERS ==")
r = factcheck.check(bad, log.entries)
print("dropped:", [c.text for c in r.dropped])
print("\n== CLEAN ANSWER ==\n" + r.clean_text)
