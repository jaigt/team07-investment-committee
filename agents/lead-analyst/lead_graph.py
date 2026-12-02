"""Lead analyst: LangGraph supervisor graph.

    route -> [chosen specialists, in parallel] -> check_findings -> resolve -> draft + assess -> fact_check -> ownership

With OPENAI_API_KEY set, an LLM plans the question (which specialists, which
tickers) and words the final answer (llm_steps.py). Without a key, or if a call
fails, the keyword router and the plain joined draft are used instead, so the
graph always runs. The LLM never supplies a number: its answer goes through the
fact checker like everything else. result["plan_source"] and
result["draft_source"] say which path ran.

`assess` runs beside `draft` and asks the LLM for its own read of the findings. `ownership` (ownership.py) then
records who owns the numbers, the stance and the wording, picks the wording, and gathers the confidence figures:
result["ownership"] and result["confidence"] = {"llm": {...} | None, "statistical": [...]}. Both nodes record
None and move on if anything fails, so they cannot change or empty an answer.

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
import llm_steps
import ownership
from common import llm
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog, new_run, use_run
from horizon import infer_horizon
from resolver import resolve as resolve_conflicts
from routing import extract_tickers, keyword_router
from specialists import SPECIALISTS

class State(TypedDict, total=False):
    request: Request
    planned: list[str] | None                          # the LLM's plan, when it made one
    plan: list[str]
    findings: Annotated[list[Finding], operator.add]   # as returned by the specialists
    checked: list[Finding]                             # after the per-finding fact check
    resolution: dict
    draft: str
    draft_plain: str                                   # the non-LLM draft, kept as the fallback
    draft_source: str
    assessment: dict | None                            # the LLM's own read of the findings
    answer: str
    answer_plain: str | None                           # the checked plain draft, when an LLM draft was written
    llm_dropped: int
    llm_kept: int | None
    plain_dropped: int
    dropped: list[str]
    ownership: dict
    confidence: dict


def build_graph(specialists: dict[str, Callable] = SPECIALISTS,
                router: Callable[[Request], list[str]] = keyword_router,
                resolver: Callable[[list[Finding], str | None], dict] = resolve_conflicts):
    def route(state: State) -> dict:
        planned = state.get("planned")
        agents = planned if planned is not None else router(state["request"])
        return {"plan": [a for a in agents if a in specialists]}

    def fan_out(state: State) -> list[str]:
        return state["plan"] or ["check_findings"]

    def specialist_node(name: str):
        def node(state: State, config: RunnableConfig) -> dict:
            use_run(state["request"].run_id)   # nodes run in worker threads; the data layer logs under the current run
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

    def draft(state: State, config: RunnableConfig) -> dict:
        if not state["plan"]:
            text = ("I could not match this question to a specialist. I can look at stocks, ETFs and portfolios: "
                    "valuation, price trends, risk, and recent news and filings.")
            return {"draft": text, "draft_plain": text, "draft_source": "plain"}
        summaries, parts = [f.summary for f in state["checked"]], []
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
        plain = " ".join(summaries + parts)
        out = {"draft": plain, "draft_plain": plain, "draft_source": "plain"}
        if config["configurable"].get("use_llm") and state["checked"]:
            try:
                out["draft"] = llm_steps.word_answer(state["request"].question, state["checked"], " ".join(parts))
                out["draft_source"] = "llm"
            except llm.LLMError as e:
                out["draft_source"] = f"plain (llm failed: {e})"
        return out

    def assess(state: State, config: RunnableConfig) -> dict:
        if not (config["configurable"].get("use_llm") and state["plan"] and state["checked"]):
            return {"assessment": None}
        try:
            return {"assessment": llm_steps.assess(state["request"].question, state["checked"])}
        except Exception:   # a second opinion only: never let it touch the answer
            return {"assessment": None}

    def fact_check(state: State, config: RunnableConfig) -> dict:
        rows = config["configurable"]["log"].for_run(state["request"].run_id)
        run_id = state["request"].run_id
        res = factcheck.check(state["draft"], rows, run_id)
        out = {"answer": res.clean_text, "answer_plain": None, "llm_dropped": 0, "plain_dropped": 0, "llm_kept": None,
               "dropped": state["dropped"] + [c.text for c in res.dropped]}
        if state["draft"] != state["draft_plain"]:   # an LLM draft: also check the plain one so ownership can choose
            plain = factcheck.check(state["draft_plain"], rows, run_id)
            out.update(answer_plain=plain.clean_text, llm_dropped=len(res.dropped_sentences),
                       plain_dropped=len(plain.dropped_sentences),
                       llm_kept=len(re.split(r"(?<=[.!?])\s+", state["draft"].strip())) - len(res.dropped_sentences))
        return out

    def ownership_node(state: State, config: RunnableConfig) -> dict:
        try:
            rows = config["configurable"]["log"].for_run(state["request"].run_id)
            picked = ownership.decide(
                stance=state["resolution"]["stance"], assessment=state.get("assessment"),
                draft_source=state["draft_source"], answer=state["answer"], answer_plain=state.get("answer_plain"),
                llm_dropped=state.get("llm_dropped", 0), plain_dropped=state.get("plain_dropped", 0),
                llm_kept=state.get("llm_kept"), lean=state["resolution"].get("lean"))
            llm_read = state.get("assessment")
            return {"answer": picked["answer"], "draft_source": picked["draft_source"],
                    "ownership": picked["ownership"],
                    "confidence": {"llm": llm_read, "statistical": ownership.statistical(rows)}}
        except Exception:   # the answer from fact_check stands; only the record is lost
            return {"ownership": None, "confidence": {"llm": None, "statistical": []}}

    g = StateGraph(State)
    g.add_node("route", route)
    for name in specialists:
        g.add_node(name, specialist_node(name))
        g.add_edge(name, "check_findings")
    g.add_node("check_findings", check_findings)
    g.add_node("resolve", resolve)
    g.add_node("draft", draft)
    g.add_node("assess", assess)
    g.add_node("fact_check", fact_check)
    g.add_node("ownership", ownership_node)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", fan_out, [*specialists, "check_findings"])
    g.add_edge("check_findings", "resolve")
    g.add_edge("resolve", "draft")
    g.add_edge("resolve", "assess")       # runs beside draft, so its LLM call adds no wait
    g.add_edge(["draft", "assess"], "fact_check")
    g.add_edge("fact_check", "ownership")
    g.add_edge("ownership", END)
    return g.compile()


def run(question: str, *, horizon: str | None = None, portfolio: str | None = None,
        graph=None, log: SqliteToolLog | None = None, use_llm: bool | None = None) -> dict:
    """use_llm: None = use the LLM when OPENAI_API_KEY is set; False = never."""
    log = log or SqliteToolLog()
    use_llm = llm.available() if use_llm is None else use_llm
    planned, tickers, plan_source = None, extract_tickers(question), "keyword"
    if use_llm:
        try:
            p = llm_steps.plan(question)
            planned, tickers, plan_source = p["agents"], p["tickers"] or tickers, "llm"
            if not planned:
                plan_source = "llm (no specialist matched)"
        except llm.LLMError as e:
            plan_source = f"keyword (llm failed: {e})"
    req = Request(question=question, run_id=new_run(), tickers=tickers,
                  portfolio=portfolio, horizon=horizon or infer_horizon(question))
    out = (graph or build_graph()).invoke({"request": req, "findings": [], "planned": planned},
                                          config={"configurable": {"log": log, "use_llm": use_llm}})
    return {**out, "plan_source": plan_source, "log": log.for_run(req.run_id)}
