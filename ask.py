"""Ask the committee one question. Run: python ask.py "Is AAPL cheap, and how is the trend?" """
import sys, pathlib
root = pathlib.Path(__file__).parent
sys.path.insert(0, str(root))
for p in ("agents/market-briefer", "agents/fact-checker", "agents/conflict-rules", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))
import lead_graph

r = lead_graph.run(" ".join(sys.argv[1:]) or "Is AAPL cheap, and how is the trend?")
print("plan:    ", sorted(r["plan"]))
for e in r["log"]:
    print(f"log #{e['id']} run={e['run_id']}: {e['tool']} {e['args']}")
for f in sorted(r["checked"], key=lambda f: f.agent):
    print(f"finding:  {f.agent} {f.stance} conf={f.confidence} evidence={f.evidence}" + (f" risk_flags={f.risk_flags}" if f.risk_flags else ""))
print("resolved:", r["resolution"])
print("dropped: ", r["dropped"])
print("answer:  ", r["answer"])
