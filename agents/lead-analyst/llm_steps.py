"""The lead analyst's two LLM steps: plan the question, and word the answer.

Both raise common.llm.LLMError on any failure; lead_graph falls back to the
keyword router and the plain joined draft. Neither step may introduce a number:
the plan has none, and the worded answer goes through the fact checker.
"""
from __future__ import annotations

import re

from common import llm
from common.contract import Finding

AGENTS = {
    "value": "is a company cheap or expensive; fundamentals such as P/E, growth, margins, cash flow",
    "technical": "price trend, momentum, moving averages, RSI, overbought or oversold, chart patterns",
    "risk": "the user's portfolio: how risky it is, concentration, limits, what-if trades (add, trim, sell)",
    "briefer": "what happened: market or portfolio moves, rates, filings, earnings dates",
}
_TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")

_PLAN_SYSTEM = (
    "You route questions for an investment research assistant. Reply with a JSON object "
    '{"agents": [...], "tickers": [...]}.\n'
    "agents: the specialists needed to answer, chosen only from:\n"
    + "\n".join(f"- {name}: {what}" for name, what in AGENTS.items())
    + "\nPick every specialist the question needs and no others. A buy/sell/add question about a stock "
    "needs value and technical; add risk when the user's own portfolio or position size is involved.\n"
    "tickers: exchange ticker symbols for the companies or funds named, in the order mentioned "
    '(for example "Costco" -> "COST"). Use [] if none are named. Never invent a company.\n'
    "If the question is not about investing, reply with empty lists."
)

_DRAFT_SYSTEM = (
    "You write the final answer for an investment research assistant. You are given the user's question, "
    "findings from specialist analysts, and the committee's conclusion.\n"
    "Rules:\n"
    "- Use only facts in the findings. Copy every number exactly as written, with its unit. "
    "Do not compute, round, convert or add any number.\n"
    "- Answer the question asked first, then give the supporting figures that matter for it. "
    "Leave out findings that do not bear on the question.\n"
    "- State the conclusion you are given. If it says the specialists disagree, show both sides and "
    "what would change each view.\n"
    "- Do not tell the user to buy or sell and do not predict prices. If the question asks about "
    "something the findings do not cover, say that you have no data on it.\n"
    "- Plain prose, at most 8 sentences, each sentence complete on its own."
)


def plan(question: str) -> dict:
    """{"agents": [...], "tickers": [...]} with unknown agents and malformed tickers removed."""
    data = llm.complete_json(_PLAN_SYSTEM, question, max_tokens=1000)
    agents, tickers = data.get("agents"), data.get("tickers")
    if not isinstance(agents, list) or not isinstance(tickers, list):
        raise llm.LLMError(f"plan has the wrong shape: {data!r}")
    return {"agents": [a for a in dict.fromkeys(agents) if a in AGENTS],
            "tickers": [t.upper() for t in dict.fromkeys(tickers)
                        if isinstance(t, str) and _TICKER.match(t.upper())]}


def word_answer(question: str, findings: list[Finding], conclusion: str) -> str:
    lines = [f"Question: {question}", "", "Findings:"]
    lines += [f"- {f.agent} analyst ({f.stance}): {f.summary}"
              + (f" What would change this view: {f.would_change}" if f.would_change else "")
              for f in findings]
    lines += ["", f"Conclusion: {conclusion or 'The specialists do not disagree.'}"]
    return llm.complete(_DRAFT_SYSTEM, "\n".join(lines))
