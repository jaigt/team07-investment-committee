"""Lead analyst: LangGraph supervisor graph.

    route -> [chosen specialists, in parallel] -> check_findings -> resolve -> draft + assess -> fact_check -> ownership -> final_guard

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
and returning {"stance", "rule", "show_both_sides", "trace"} plus, depending on the rule, the risk flags or the
weighted vote.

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
from common.guards import audit, input_guard, output_guard, selfcheck
from common.guards.limits import ToolBudgetExceeded, env_int
from common.sqlite_log import SqliteToolLog, new_run, use_run
from horizon import infer_horizon
from resolver import resolve as resolve_conflicts

import routing
from routing import extract_tickers, keyword_router, owns_what_it_asks_about
from specialists import SPECIALISTS

# known symbols that are also ordinary words: only count them when written in capitals
_EVERYDAY_WORDS = frozenset({"cat", "coin", "hood", "spot", "shop", "deck", "low", "meta", "cost"})


def mentioned_tickers(text: str) -> list[str]:
    """Tickers a piece of prose actually names: written in capitals as its own token, or by a known company name.
    routing.extract_tickers is built for questions and is looser on prose: it reads "I need a ticker to read a trend"
    as the ticker TO. The output guard must not hold a harmless sentence on that."""
    found = []
    for t in extract_tickers(text):
        names = [n for n, tk in routing._COMPANY_TICKERS.items() if tk == t]
        lower = (t in routing._KNOWN_SYMBOLS and len(t) >= 3 and t not in routing._AMBIGUOUS
                 and t.lower() not in _EVERYDAY_WORDS
                 and re.search(rf"(?<![\w.]){re.escape(t.lower())}(?![\w])", text))      # "tsla" in lower case
        if (re.search(rf"(?<![\w.]){re.escape(t)}(?![\w])", text) or lower
                or any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text, re.IGNORECASE) for n in names)):
            found.append(t)
    return found


LOW_CONFIDENCE = 0.4      # below this for every specialist, the answer is flagged for a person to check
SELFCHECK_FLOOR = 0.6     # GUARD_SELFCHECK only: below this the model's repeated answers disagree too much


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
    guards: dict                                       # what the output guard did; see final_guard


def build_graph(specialists: dict[str, Callable] = SPECIALISTS,
                router: Callable[[Request], list[str]] = keyword_router,
                resolver: Callable[[list[Finding], str | None], dict] = resolve_conflicts):
    def route(state: State, config: RunnableConfig) -> dict:
        planned = state.get("planned")
        agents = list(planned if planned is not None else router(state["request"]))
        if "risk" not in agents and owns_what_it_asks_about(state["request"], config["configurable"]["log"]):
            agents.append("risk")     # "Should I sell AMD?" with AMD in the selected portfolio is about the position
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
            read = llm_steps.assess(state["request"].question, state["checked"])
            if read.get("reason"):      # shown to the user without the fact checker: it gets the output rules instead
                log, req = config["configurable"]["log"], state["request"]
                ctx = output_guard.OutputContext(
                    question=req.question, findings=state["checked"], resolution=state.get("resolution", {}),
                    rows=log.for_run(req.run_id), tickers=req.tickers, ticker_fn=mentioned_tickers,
                    prompts=[llm_steps._PLAN_SYSTEM, llm_steps._DRAFT_SYSTEM, llm_steps._ASSESS_SYSTEM])
                if output_guard.guard_answer(read["reason"], "", ctx).status != "passed":
                    audit.record(log.db_path, "output", "dropped", "assess_reason", run_id=req.run_id,
                                 detail=read["reason"], question=req.question)
                    read = {**read, "reason": None}
            return {"assessment": read}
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

    def final_guard(state: State, config: RunnableConfig) -> dict:
        """The output guard: no answer leaves the graph without passing it. See common/guards/output_guard.py."""
        log, req = config["configurable"]["log"], state["request"]
        rows = log.for_run(req.run_id)
        ctx = output_guard.OutputContext(
            question=req.question, findings=state.get("checked", []), resolution=state.get("resolution", {}),
            rows=rows, tickers=req.tickers, ticker_fn=mentioned_tickers,
            prompts=[llm_steps._PLAN_SYSTEM, llm_steps._DRAFT_SYSTEM])
        plain = factcheck.check(state["draft_plain"], rows, req.run_id).clean_text
        verdict = output_guard.guard_answer(state["answer"], plain, ctx)
        reasons = []
        for e in verdict.events:
            audit.record(log.db_path, "output", e.action, e.rule, run_id=req.run_id, detail=e.sentence, question=req.question)
        if verdict.status == "held":
            reasons.append("answer held: nothing passed the output checks")
        confs = [f.confidence for f in state.get("checked", [])]
        if confs and max(confs) < LOW_CONFIDENCE:
            reasons.append(f"low confidence: no specialist above {LOW_CONFIDENCE}")
        score = None
        samples = env_int("GUARD_SELFCHECK", 0)
        if samples and config["configurable"].get("use_llm") and state.get("draft_source") == "llm" and state.get("checked"):
            try:
                drafts = [state["draft"]] + [llm_steps.word_answer(req.question, state["checked"], "") for _ in range(samples)]
                score = round(selfcheck.consistency(drafts), 3)
                if score < SELFCHECK_FLOOR:
                    reasons.append(f"the model's answers disagree with each other (consistency {score})")
            except llm.LLMError:
                pass
        for r in reasons:
            audit.record(log.db_path, "output", "escalated", "needs_review", run_id=req.run_id, detail=r, question=req.question)
        guards = {"status": verdict.status, "input_flags": [], "events": [e.as_dict() for e in verdict.events],
                  "escalate": bool(reasons), "reasons": reasons, "consistency": score}
        answer = verdict.answer
        if not req.portfolio and any(f.agent == "risk" and f.evidence for f in state.get("checked", [])):
            # risk_manager falls back to the demo portfolio; the drafted wording ("your TSM") can hide that
            answer = DEMO_NOTICE + " " + answer
        out = {"answer": answer, "guards": guards}
        if verdict.used_plain:
            out["draft_source"] = "plain (llm draft failed the output guard)"
            if state.get("ownership"):      # ownership said the LLM worded it; the guard has since replaced that
                o = state["ownership"]
                out["ownership"] = {**o, "wording": "model",
                                    "reason": o["reason"].rstrip(".") + "; the output guard then set the language model's wording aside."}
        return out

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
    g.add_node("final_guard", final_guard)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", fan_out, [*specialists, "check_findings"])
    g.add_edge("check_findings", "resolve")
    g.add_edge("resolve", "draft")
    g.add_edge("resolve", "assess")       # runs beside draft, so its LLM call adds no wait
    g.add_edge(["draft", "assess"], "fact_check")
    g.add_edge("fact_check", "ownership")
    g.add_edge("ownership", "final_guard")
    g.add_edge("final_guard", END)
    return g.compile()


def _stopped(req: Request, answer: str, status: str, rule: str, flags: list[str], log_rows: list[dict] | None = None) -> dict:
    """The result shape of a run that never reached (or was cut short in) the graph."""
    reasons = [f"{status}: {rule}"]
    return {"request": req, "answer": answer, "plan": [], "plan_source": "guard", "draft_source": "guard",
            "checked": [], "findings": [], "dropped": [], "log": log_rows or [],
            "resolution": {"stance": "neutral", "rule": None, "show_both_sides": False, "trace": f"{status} by a guard: {rule}",
                           "lean": None, "votes": None},
            "ownership": None, "confidence": {"llm": None, "statistical": []},
            "guards": {"status": status, "input_flags": flags, "events": [], "escalate": status == "held",
                       "reasons": reasons if status == "held" else [], "consistency": None}}


DEMO_NOTICE = ("No portfolio is selected, so these figures are for the demo portfolio, not yours. "
               "Choose your portfolio next to the question box to see your own.")


def run(question: str, *, horizon: str | None = None, portfolio: str | None = None,
        graph=None, log: SqliteToolLog | None = None, use_llm: bool | None = None) -> dict:
    """use_llm: None = use the LLM when OPENAI_API_KEY is set; False = never."""
    log = log or SqliteToolLog()
    use_llm = llm.available() if use_llm is None else use_llm

    verdict = input_guard.check_question(question)     # before any model or tool sees the text
    question = verdict.text
    for flag in verdict.flags:
        if flag.startswith("redacted:"):
            audit.record(log.db_path, "input", "redacted", flag, question=question)
    if verdict.action != "allow":
        status = "blocked" if verdict.action == "block" else "declined"
        for rule in verdict.rules:
            audit.record(log.db_path, "input", status, rule, question=question)
        req = Request(question=question, run_id=new_run(), tickers=[], portfolio=portfolio, horizon=horizon)
        return _stopped(req, verdict.message, status, ", ".join(verdict.rules), verdict.flags)

    planned, tickers, plan_source = None, extract_tickers(question), "keyword"
    if use_llm:
        try:
            p = llm_steps.plan(question)
            # Same securities found both ways: keep the code's symbols, which pick the listing the data layer
            # is set up for (Toyota is 7203.T in yen here; the model answers TM, the New York ADR).
            if len(p["tickers"]) != len(tickers):
                tickers = p["tickers"] or tickers
            planned, plan_source = p["agents"], "llm"
            if not planned:
                plan_source = "llm (no specialist matched)"
        except llm.LLMError as e:
            plan_source = f"keyword (llm failed: {e})"
    req = Request(question=question, run_id=new_run(), tickers=tickers,
                  portfolio=portfolio, horizon=horizon or infer_horizon(question))
    try:
        out = (graph or build_graph()).invoke({"request": req, "findings": [], "planned": planned},
                                              config={"configurable": {"log": log, "use_llm": use_llm}})
    except ToolBudgetExceeded as e:
        audit.record(log.db_path, "limit", "held", "tool_budget", run_id=req.run_id, detail=str(e), question=question)
        return _stopped(req, "This question needed more data lookups than one run is allowed to make, so it was stopped "
                             "without an answer. Try a smaller portfolio or a narrower question.",
                        "held", "tool_budget", verdict.flags, log.for_run(req.run_id))
    out["guards"]["input_flags"] = verdict.flags
    return {**out, "plan_source": plan_source, "log": log.for_run(req.run_id)}
