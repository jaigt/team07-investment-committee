"""Lead analyst: LangGraph supervisor graph.

    route -> [chosen specialists, in parallel] -> resolve -> draft -> fact_check

Skeleton: routing and drafting are deterministic stand-ins for the LLM steps
(pass `router=` to swap one in), and `resolve` only detects a split. The four
conflict rules go in `resolve`.

    result = run("Is AAPL cheap?")
    result["answer"], result["plan"], result["findings"], result["log"]   # log = this run's tool_log rows
"""
from __future__ import annotations

import operator
import re
from typing import Annotated, Callable, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

import factcheck
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog, new_run
from specialists import SPECIALISTS

_KEYWORDS = {
    "value": r"cheap|expensive|valu|worth|overpriced|underpriced|p/e|earnings multiple",
    "technical": r"trend|overextended|momentum|rsi|moving average|overbought|oversold|chart",
    "risk": r"risk|portfolio|trim|sell|diversif|volatil|drawdown|what if",
    "briefer": r"what happened|brief|moved|news|this week|today",
}
_NOT_TICKERS = {"I", "A", "AI", "ETF", "RSI", "PE", "US", "SEC", "CEO", "IPO", "Q"}


class State(TypedDict, total=False):
    request: Request
    plan: list[str]
    findings: Annotated[list[Finding], operator.add]
    split: bool
    draft: str
    answer: str
    dropped: list[str]


def extract_tickers(question: str) -> list[str]:
    seen = []
    for t in re.findall(r"\b[A-Z]{1,5}\b", question):
        if t not in _NOT_TICKERS and t not in seen:
            seen.append(t)
    return seen


def keyword_router(req: Request) -> list[str]:
    q = req.question.lower()
    plan = [name for name, pat in _KEYWORDS.items() if re.search(pat, q)]
    if not plan and req.tickers:
        plan = ["value", "technical"]
    return plan


def build_graph(specialists: dict[str, Callable] = SPECIALISTS,
                router: Callable[[Request], list[str]] = keyword_router):
    def route(state: State) -> dict:
        return {"plan": [a for a in router(state["request"]) if a in specialists]}

    def fan_out(state: State) -> list[str]:
        return state["plan"] or ["resolve"]

    def specialist_node(name: str):
        def node(state: State, config: RunnableConfig) -> dict:
            return {"findings": [specialists[name](state["request"], config["configurable"]["log"])]}
        return node

    def resolve(state: State) -> dict:
        stances = {f.stance for f in state.get("findings", [])} - {"neutral"}
        return {"split": len(stances) > 1}

    def draft(state: State) -> dict:
        findings = sorted(state.get("findings", []), key=lambda f: f.agent)
        if not findings:
            return {"draft": "I could not match this question to a specialist."}
        parts = [f.summary for f in findings]
        if state["split"]:
            parts.append("The specialists disagree, so both views are shown.")
        return {"draft": " ".join(parts)}

    def fact_check(state: State, config: RunnableConfig) -> dict:
        rows = config["configurable"]["log"].for_run(state["request"].run_id)
        res = factcheck.check(state["draft"], rows)
        return {"answer": res.clean_text, "dropped": [c.text for c in res.dropped]}

    g = StateGraph(State)
    g.add_node("route", route)
    for name in specialists:
        g.add_node(name, specialist_node(name))
        g.add_edge(name, "resolve")
    g.add_node("resolve", resolve)
    g.add_node("draft", draft)
    g.add_node("fact_check", fact_check)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", fan_out, [*specialists, "resolve"])
    g.add_edge("resolve", "draft")
    g.add_edge("draft", "fact_check")
    g.add_edge("fact_check", END)
    return g.compile()


def run(question: str, *, horizon: str = "long", portfolio: str | None = None,
        graph=None, log: SqliteToolLog | None = None) -> dict:
    log = log or SqliteToolLog()
    req = Request(question=question, run_id=new_run(), tickers=extract_tickers(question),
                  portfolio=portfolio, horizon=horizon)
    out = (graph or build_graph()).invoke({"request": req, "findings": []},
                                          config={"configurable": {"log": log}})
    return {**out, "log": log.for_run(req.run_id)}
