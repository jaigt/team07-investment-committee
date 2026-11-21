import sys, pathlib
root = pathlib.Path(__file__).parents[1]
for p in ("common", "agents/market-briefer", "agents/fact-checker", "agents/conflict-rules", "agents/lead-analyst",
          "agents/technical", "agents/value", "agents/risk"):
    sys.path.insert(0, str(root / p))


import pytest


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    """Tests never call OpenAI, even on a machine with a key in .env."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
