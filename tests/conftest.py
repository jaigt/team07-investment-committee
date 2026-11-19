import sys, pathlib
root = pathlib.Path(__file__).parents[1]
for p in ("common", "agents/market-briefer", "agents/fact-checker", "agents/conflict-rules", "agents/lead-analyst",
          "agents/technical", "agents/value"):
    sys.path.insert(0, str(root / p))
