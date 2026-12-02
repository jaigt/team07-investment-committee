"""Adapters for the lead analyst and the fixed specialist pipeline."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for name in ("market-briefer", "fact-checker", "conflict-rules", "technical",
             "value", "risk", "lead-analyst"):
    sys.path.insert(0, str(ROOT / "agents" / name))

from lead_graph import build_graph, run
from specialists import SPECIALISTS


def _run(question, portfolio, log, graph=None, use_llm=None):
    os.environ["BRIEFER_DATA"] = "live"
    result = run(question, portfolio=portfolio, log=log, graph=graph, use_llm=use_llm)
    return {"answer": result["answer"], "agents": [f.agent for f in result["findings"]],
            "resolution": result.get("resolution"), "run_id": result["request"].run_id}


def committee(*, question, portfolio, log, **context):
    return _run(question, portfolio, log)


def fixed(*, question, portfolio, log, **context):
    return _run(question, portfolio, log,
                graph=build_graph(router=lambda _: list(SPECIALISTS)), use_llm=False)
