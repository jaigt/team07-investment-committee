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
    + "\nScope and boundaries:\n"
    "- value: a company's fundamentals and valuation: whether it is cheap or expensive, P/E, peers, revenue, "
    "income, growth, margins, cash flow, capital spending, dividends, profitability, market share.\n"
    "- technical: a single security's own price behaviour: trend, moving averages, RSI, momentum, 52-week range, "
    "golden or death cross, its return or performance over a period, its volatility, price forecasts.\n"
    "- risk: only the user's own saved portfolio: its risk, volatility, drawdown, value at risk, beta, weights, "
    "concentration, diversification, and what-if trades (add, trim, sell, buy) on the user's holdings. "
    "It cannot analyse a stock the user does not hold.\n"
    "- briefer: only a recap of what happened or changed (market or portfolio moves, news), interest rates, "
    "SEC filings, earnings dates. Never for a stock's price performance or its fundamentals, and "
    "a word like 'recent', 'today' or 'briefly' does not make a question a briefing.\n"
    "Pick the fewest specialists that cover what is asked. Choose by the aspect the question asks about:\n"
    "1. A question about one aspect gets only that specialist (overextended, overbought and oversold are technical "
    "alone; market share and competitive position are value; a mention of 'my holdings' as the reason to care about "
    "rates or news does not make a question about risk).\n"
    "2. A what-if or sizing question about the user's holdings (what if I sell, trim, add; does my portfolio get "
    "riskier) that asks only how the portfolio would change gets risk alone. Do not add value or technical. "
    "A 'should I' question about whether to put money into or take money out of a stock is a decision (rule 3), "
    "even when it mentions the portfolio.\n"
    "3. An open buy/sell/add/hold/trade question about a stock, or whether it is a good setup or entry, gets "
    "value and technical. If the question already states "
    "its view on one aspect as a given (it looks cheap, it is in an uptrend) and asks about the decision, "
    "use the specialists for the aspects it mentions. Add risk only when the user's own portfolio, position size "
    "or personal situation (holdings, a percentage of the portfolio, retirement) is part of the question.\n"
    "4. Risk, volatility or drawdown of one named stock or fund, with no portfolio mentioned, is technical "
    "(or value and technical when the question is whether it is risky overall), never risk.\n"
    "5. A question that combines aspects gets each aspect's specialist, and nothing for parts no specialist "
    "covers (analyst opinions, executive plans, forecasts).\n"
    "tickers: exchange ticker symbols for the companies or funds named, in the order mentioned "
    '(for example "Costco" -> "COST"). Use [] if none are named. Never invent a company.\n'
    "Reply with empty lists only if the question is not about investing, markets or a company's business."
)

_DRAFT_SYSTEM = (
    "You write the final answer for an investment research assistant. You are given the user's question, "
    "findings from specialist analysts, and the committee's conclusion.\n"
    "Rules:\n"
    "- Use only facts in the findings. Copy every number exactly as written, with its unit. "
    "Do not compute, round, convert or add any number.\n"
    "- Answer the question asked first, then give the supporting figures that matter for it. "
    "Leave out findings that do not bear on the question.\n"
    "- If a conclusion is given, state it. If it says the specialists disagree, show both sides and "
    "what would change each view. If none is given, there is nothing to add: just answer.\n"
    "- Write for the user, not about the process. Never mention the committee, specialists or analysts as a group, "
    "how many of them reported, or whether they agree, unless the given conclusion says they disagree. "
    "Do not point out what the findings leave out, except to say you have no data on something the question asked for.\n"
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
    if conclusion:
        lines += ["", f"Conclusion: {conclusion}"]
    return llm.complete(_DRAFT_SYSTEM, "\n".join(lines))
