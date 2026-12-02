"""Lead analyst: LangGraph supervisor graph.

    route -> [chosen specialists, in parallel] -> check_findings -> resolve -> draft -> fact_check

With OPENAI_API_KEY set, an LLM plans the question (which specialists, which
tickers) and words the final answer (llm_steps.py). Without a key, or if a call
fails, the keyword router and the plain joined draft are used instead, so the
graph always runs. The LLM never supplies a number: its answer goes through the
fact checker like everything else. result["plan_source"] and
result["draft_source"] say which path ran.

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
from common import llm
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog, new_run, use_run
from horizon import infer_horizon
from resolver import resolve as resolve_conflicts
from specialists import SPECIALISTS
from technical import is_timing_question

_KEYWORDS = {
    # "value at risk" is a risk question, and "rsi" must not match inside "diversified".
    "value": (r"cheap|expensive|valu(?!e at risk)|worth|overpriced|underpriced|p/e|earnings multiple"
              r"|revenue|net income|growth|margin|cash flow|profitab|capital spending|capex|dividend|market share"),
    "technical": (r"trend|overextended|momentum|\brsi\b|moving average|overbought|oversold|chart"
                  r"|52-week|golden cross|death cross|stock price|stock (?:do|did|perform)|\bdrop|\bfalling\b"),
    "risk": r"risk|portfolio|trim|sell|diversif|volatil|drawdown|what if|how much (?:could|can|might) i lose",
    "briefer": (r"what happened|brief|moved|news|this week|today"
                r"|report earnings|reports earnings|earnings date|8-k|filings?\b|\bfiled\b|interest rates?|10-year|treasury"),
}
# "What has changed since I last looked?" and "what moved in my portfolio?" are answered by the briefer alone.
# Without this the word "portfolio" would also send them to the risk specialist.
_CHANGES = (r"what has changed|what have changed|what changed|changed since|since i last|since we last|last looked"
            r"|what moved in my portfolio|what happened in my portfolio")
_NOT_TICKERS = {"I", "A", "AI", "ETF", "RSI", "PE", "US", "SEC", "CEO", "IPO", "Q"}
_COMPANY_TICKERS = {
    "Apple": "AAPL", "Microsoft": "MSFT", "Amazon": "AMZN", "Google": "GOOGL",
    "Nvidia": "NVDA", "Costco": "COST", "Coca-Cola": "KO", "PepsiCo": "PEP",
    "Johnson & Johnson": "JNJ", "Crocs": "CROX", "Walmart": "WMT", "Exxon": "XOM",
    "Tesla": "TSLA", "Netflix": "NFLX", "JPMorgan": "JPM", "TSMC": "TSM",
    "Toyota": "7203.T", "Shake Shack": "SHAK",
}
_SECURITY_NAMES = re.compile(
    r"(?<![\w.])(?:(?i:"
    + "|".join(map(re.escape, _COMPANY_TICKERS))
    + r")|[0-9]{4}\.T|[A-Z]{1,5})\b"
)
_ALIASES = {name.lower(): ticker for name, ticker in _COMPANY_TICKERS.items()}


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
    answer: str
    dropped: list[str]


def extract_tickers(question: str) -> list[str]:
    seen = []
    question = re.sub(r"\bp/e\b", "", question, flags=re.IGNORECASE)
    for name in _SECURITY_NAMES.findall(question):
        t = _ALIASES.get(name.lower(), name)
        if t not in _NOT_TICKERS and t not in seen:
            seen.append(t)
    return seen


_ABOUT_PORTFOLIO = r"portfolio|holdings?|\bmy (?:positions?|stocks?|shares)|trim|diversif|what if|how much (?:could|can|might) i lose"


def keyword_router(req: Request) -> list[str]:
    q = req.question.lower()
    if re.search(_CHANGES, q):
        return ["briefer"]
    if req.tickers and not req.portfolio and "performed" in q and "volatile" in q:
        return ["technical"]
    if req.tickers and not req.portfolio and is_timing_question(q):
        return ["technical"]               # "when should I sell AAPL?" is about the stock, not a portfolio's risk
    plan = [name for name, pat in _KEYWORDS.items() if re.search(pat, q)]
    if req.tickers and not req.portfolio and "risk" in plan and not re.search(_ABOUT_PORTFOLIO, q):
        # The risk manager assesses a saved portfolio. "How volatile is TSLA?" or "Should I sell TSLA?" is about the
        # stock, and the technical analyst has its volatility, drawdown and typical move.
        plan = list(dict.fromkeys("technical" if name == "risk" else name for name in plan))
    if not plan and req.tickers:
        plan = ["value", "technical"]
    return plan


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

    def fact_check(state: State, config: RunnableConfig) -> dict:
        rows = config["configurable"]["log"].for_run(state["request"].run_id)
        res = factcheck.check(state["draft"], rows, state["request"].run_id)
        dropped = state["dropped"] + [c.text for c in res.dropped]
        answer = res.clean_text
        if not answer and state["draft"] != state["draft_plain"]:   # the checker removed all of the LLM's wording
            answer = factcheck.check(state["draft_plain"], rows, state["request"].run_id).clean_text
            return {"answer": answer, "dropped": dropped, "draft_source": "plain (llm draft failed the fact check)"}
        return {"answer": answer, "dropped": dropped}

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
        graph=None, log: SqliteToolLog | None = None, use_llm: bool | None = None) -> dict:
    """use_llm: None = use the LLM when OPENAI_API_KEY is set; False = never."""
    log = log or SqliteToolLog()
    use_llm = llm.available() if use_llm is None else use_llm
    planned, tickers, plan_source = None, extract_tickers(question), "keyword"
    if use_llm:
        try:
            p = llm_steps.plan(question)
            planned, tickers, plan_source = p["agents"], p["tickers"] or tickers, "llm"
        except llm.LLMError as e:
            plan_source = f"keyword (llm failed: {e})"
    req = Request(question=question, run_id=new_run(), tickers=tickers,
                  portfolio=portfolio, horizon=horizon or infer_horizon(question))
    out = (graph or build_graph()).invoke({"request": req, "findings": [], "planned": planned},
                                          config={"configurable": {"log": log, "use_llm": use_llm}})
    return {**out, "plan_source": plan_source, "log": log.for_run(req.run_id)}
