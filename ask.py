"""Ask the committee one question.

    python ask.py "Is Costco cheap?"            # live data; uses the LLM when OPENAI_API_KEY is set in .env
    python ask.py --no-llm "Is COST cheap?"     # live data, keyword routing and plain draft, no OpenAI call
    python ask.py --mock "Is AAPL cheap, and how is the trend?"   # stub specialists, no network at all
    python ask.py --portfolio demo "What has changed in my portfolio since I last looked?"   # a named portfolio

The briefer reads live data (BRIEFER_DATA=live) unless --mock. A named portfolio needs saved holdings:
    python -c "from datalayer.holdings import import_holdings; import_holdings('data/sample_holdings.csv', 'demo')"
"""
import os, sys, pathlib
root = pathlib.Path(__file__).parent
sys.path.insert(0, str(root))
for p in ("agents/market-briefer", "agents/fact-checker", "agents/conflict-rules",
          "agents/technical", "agents/value", "agents/risk", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))
import lead_graph
from specialists import STUBS

FLAGS = {"--mock", "--no-llm"}
argv = sys.argv[1:]
portfolio = None
if "--portfolio" in argv:                      # --portfolio NAME: the user's saved portfolio
    i = argv.index("--portfolio")
    if i + 1 >= len(argv):
        sys.exit("--portfolio needs a name, for example: --portfolio demo")
    portfolio = argv[i + 1]
    del argv[i:i + 2]
flags = FLAGS & set(argv)
os.environ.setdefault("BRIEFER_DATA", "mock" if "--mock" in flags else "live")
args = [a for a in argv if a not in FLAGS]
r = lead_graph.run(" ".join(args) or "Is AAPL cheap, and how is the trend?",
                   portfolio=portfolio,
                   graph=lead_graph.build_graph(STUBS) if "--mock" in flags else None,
                   use_llm=False if flags else None)
print("plan:    ", sorted(r["plan"]), f"tickers={r['request'].tickers}", f"[{r['plan_source']}]")
for e in r["log"]:
    print(f"log #{e['id']} run={e['run_id']}: {e['tool']} {e['args']} {e['status']}")
for f in sorted(r["checked"], key=lambda f: f.agent):
    print(f"finding:  {f.agent} {f.stance} conf={f.confidence} evidence={f.evidence}" + (f" risk_flags={f.risk_flags}" if f.risk_flags else ""))
print("resolved:", r["resolution"])
print("dropped: ", r["dropped"])
print("owner:   ", r.get("ownership"))
print("confid.: ", r.get("confidence"))
print("answer:  ", r["answer"], f"[{r['draft_source']}]")
