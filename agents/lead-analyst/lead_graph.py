"""Lead analyst: LangGraph supervisor graph.

    route -> [chosen specialists, in parallel] -> check_findings -> resolve -> draft -> fact_check

Skeleton: routing and drafting are deterministic stand-ins for the LLM steps
(pass `router=` to swap one in).

Conflict rules: rule 2 (untraceable claims dropped) is the fact checker, run on
each finding before `resolve` and again on the final answer. Rules 1, 3 and 4
are `agents/conflict-rules/resolver.py`, called as `resolver(findings, horizon)`
and returning {"stance", "rule", "show_both_sides", "trace"}.

    result = run("Is AAPL cheap?")
    result["answer"], result["plan"], result["checked"], result["resolution"], result["log"]   # log = this run's tool_log rows
"""
from __future__ import annotations

import operator
import re
from dataclasses import replace
from typing import Annotated, Callable, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

import factcheck
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog, new_run
from horizon import infer_horizon
from resolver import resolve as resolve_conflicts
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
    findings: Annotated[list[Finding], operator.add]   # as returned by the specialists
    checked: list[Finding]                             # after the per-finding fact check
    resolution: dict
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
                router: Callable[[Request], list[str]] = keyword_router,
                resolver: Callable[[list[Finding], str | None], dict] = resolve_conflicts):
    def route(state: State) -> dict:
        return {"plan": [a for a in router(state["request"]) if a in specialists]}

    def fan_out(state: State) -> list[str]:
        return state["plan"] or ["check_findings"]

    def specialist_node(name: str):
        def node(state: State, config: RunnableConfig) -> dict:
            return {"findings": [specialists[name](state["request"], config["configurable"]["log"])]}
        return node

    def check_findings(state: State, config: RunnableConfig) -> dict:
        rows = config["configurable"]["log"].for_run(state["request"].run_id)
        checked, dropped = [], []
        for f in sorted(state.get("findings", []), key=lambda f: f.agent):
            res = factcheck.check(f.summary, rows, state["request"].run_id)
            dropped += [c.text for c in res.dropped]
            if res.clean_text:      # a finding with nothing traceable left gets no say in resolve
                checked.append(replace(f, summary=res.clean_text))
        return {"checked": checked, "dropped": dropped}

    def resolve(state: State) -> dict:
        return {"resolution": resolver(state["checked"], state["request"].horizon)}

    def draft(state: State) -> dict:
        if not state["plan"]:
            return {"draft": "I could not match this question to a specialist."}
        parts = [f.summary for f in state["checked"]]
        res = state["resolution"]
        if res["rule"] == 1:
            parts.append("This breaks one of your risk limits, so the risk manager's objection stands.")
        elif res["rule"] == 3:
            parts.append(f"The specialists disagree; over a {state['request'].horizon}-term horizon "
                         f"the {res['stance']} view carries more weight.")
        elif res["show_both_sides"]:
            parts.append("The specialists disagree, so both views are shown.")
            if res.get("lean"):
                parts.append(f"On balance the weighted vote leans {res['lean']}, but that is not a verdict.")
            parts += [f"The {f.agent} view would change with: {f.would_change}"
                      for f in state["checked"] if f.would_change and f.stance != "neutral"]
        return {"draft": " ".join(parts)}

    def fact_check(state: State, config: RunnableConfig) -> dict:
        rows = config["configurable"]["log"].for_run(state["request"].run_id)
        res = factcheck.check(state["draft"], rows, state["request"].run_id)
        return {"answer": res.clean_text, "dropped": state["dropped"] + [c.text for c in res.dropped]}

    g = StateGraph(State)
    g.add_node("route", route)
    for name in specialists:
        g.add_node(name, specialist_node(name))
        g.add_edge(name, "check_findings")
    g.add_node("check_findings", check_findings)
    g.add_node("resolve", resolve)
    g.add_node("draft", draft)
    g.add_node("fact_check", fact_check)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", fan_out, [*specialists, "check_findings"])
    g.add_edge("check_findings", "resolve")
    g.add_edge("resolve", "draft")
    g.add_edge("draft", "fact_check")
    g.add_edge("fact_check", END)
    return g.compile()


def run(question: str, *, horizon: str | None = None, portfolio: str | None = None,
        graph=None, log: SqliteToolLog | None = None) -> dict:
    log = log or SqliteToolLog()
    req = Request(question=question, run_id=new_run(), tickers=extract_tickers(question),
                  portfolio=portfolio, horizon=horizon or infer_horizon(question))
    out = (graph or build_graph()).invoke({"request": req, "findings": []},
                                          config={"configurable": {"log": log}})
    return {**out, "log": log.for_run(req.run_id)}
