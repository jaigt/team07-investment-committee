"""Ask the committee one question.

    python ask.py "Is Costco cheap?"            # uses the LLM when OPENAI_API_KEY is set in .env
    python ask.py --no-llm "Is COST cheap?"     # keyword routing and plain draft, no OpenAI call
"""
import sys, pathlib
root = pathlib.Path(__file__).parent
sys.path.insert(0, str(root))
for p in ("agents/market-briefer", "agents/fact-checker", "agents/conflict-rules", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))
import lead_graph

args = [a for a in sys.argv[1:] if a != "--no-llm"]
r = lead_graph.run(" ".join(args) or "Is AAPL cheap, and how is the trend?",
                   use_llm=False if "--no-llm" in sys.argv else None)
print("plan:    ", sorted(r["plan"]), f"tickers={r['request'].tickers}", f"[{r['plan_source']}]")
for e in r["log"]:
    print(f"log #{e['id']} run={e['run_id']}: {e['tool']} {e['args']}")
for f in sorted(r["checked"], key=lambda f: f.agent):
    print(f"finding:  {f.agent} {f.stance} conf={f.confidence} evidence={f.evidence}" + (f" risk_flags={f.risk_flags}" if f.risk_flags else ""))
print("resolved:", r["resolution"])
print("dropped: ", r["dropped"])
print("answer:  ", r["answer"], f"[{r['draft_source']}]")
