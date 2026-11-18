"""Ask the committee one question.

    python ask.py "Is COST cheap?"            # live data (needs .env with SEC_USER_AGENT)
    python ask.py --mock "Is AAPL cheap, and how is the trend?"   # stub specialists, no network
"""
import sys, pathlib
root = pathlib.Path(__file__).parent
sys.path.insert(0, str(root))
for p in ("agents/market-briefer", "agents/fact-checker", "agents/conflict-rules",
          "agents/value", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))
import lead_graph
from specialists import STUBS

args = [a for a in sys.argv[1:] if a != "--mock"]
graph = lead_graph.build_graph(STUBS) if "--mock" in sys.argv else None
r = lead_graph.run(" ".join(args) or "Is AAPL cheap, and how is the trend?", graph=graph)
print("plan:    ", sorted(r["plan"]))
for e in r["log"]:
    print(f"log #{e['id']} run={e['run_id']}: {e['tool']} {e['args']} {e['status']}")
for f in sorted(r["checked"], key=lambda f: f.agent):
    print(f"finding:  {f.agent} {f.stance} conf={f.confidence} evidence={f.evidence}" + (f" risk_flags={f.risk_flags}" if f.risk_flags else ""))
print("resolved:", r["resolution"])
print("dropped: ", r["dropped"])
print("answer:  ", r["answer"])
