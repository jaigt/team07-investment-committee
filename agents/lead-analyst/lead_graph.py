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

import json
import operator
import re
from dataclasses import replace
from pathlib import Path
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

_KEYWORDS = {
    # "value at risk" is a risk question, and "rsi" must not match inside "diversified".
    "value": (r"cheap|expensive|valu(?!e at risk)|worth|overpriced|underpriced|p/e|earnings multiple"
              r"|revenue|net income|growth|margin|cash flow|profitab|capital spending|capex|dividend|market share"),
    "technical": (r"trend|overextended|momentum|\brsi\b|moving average|overbought|oversold|chart"
                  r"|52-week|golden cross|death cross|stock price|stock (?:do|did|perform)|\bdrop|\bfalling\b"),
    "risk": r"risk|portfolio|trim|sell|diversif|volatil|drawdown|what if|how much (?:could|can|might) i lose",
    "briefer": (r"what happened|\bbrief(?:ing)?\b|moved|news|this week"
                r"|report earnings|reports earnings|earnings date|\b(?:8|10)-[kq]\b|\bfil(?:e|es|ed|ing|ings)\b|interest rates?|10-year|treasury"),
}
# "What has changed since I last looked?" and "what moved in my portfolio?" are answered by the briefer alone.
# Without this the word "portfolio" would also send them to the risk specialist.
_CHANGES = (r"what has changed|what have changed|what changed|changed since|since i last|since we last|last looked"
            r"|what moved in my portfolio|what happened in my portfolio")
# The risk specialist only reads the user's saved portfolio, so a risk word about a named stock with
# nothing personal in the question (Is Tesla risky? Should I sell AAPL?) is a stock question, not a risk run.
_PERSONAL = r"\bmy\b|\bour\b|portfolio|holdings?\b|position|\bshares\b|retire|savings|% of"
# "I own/hold X" (not "should I hold", "who owns", or the analyst rating "a hold").
_OWNS = r"(?<!should )(?<!could )(?<!would )\bi(?:'m| am)? (?:already |currently |still )?(?:own|hold|holding|bought)\b"
_WHAT_IF =r"what if|what happens|riskier|less risky|\bif i (?:add|buy|sell|trim)"
_DECISION = (r"\bshould i\b.*\b(?:buy|sell|add|trim|hold|invest|put)\b|\b(?:good|bad) (?:buy|sell)\b|\ba (?:buy|sell)\b"
             r"|\bwould you (?:buy|sell|add|hold|trim)\b")

_NOT_TICKERS = frozenset((
    "I A AI IT OK UP US USA UK EU UN ETF ETFS ETN REIT IPO SEC CEO CFO COO CTO CPI PPI GDP FOMC FED YTD YOY QOQ MOM TTM LTM "
    "EPS FCF ROE ROA ROIC ROI EBIT EBITDA PE PB PS PEG DCF WACC CAGR NAV AUM ATH RSI MACD SMA EMA BPS GAAP IFRS XBRL EDGAR "
    "VAR BUY SELL HOLD LONG SHORT USD EUR GBP JPY CAD AND OR NOT THE FOR ASAP FAQ Q PM AM DD DIY NEW OLD IS BE DO IF "
    "ALL ANY CAN HOW WHY WHO WHAT WHEN").split())
# Real symbols that are also ordinary words or letters: accepted only as capitals inside a mixed-case question.
_AMBIGUOUS = frozenset(("COST", "DECK", "COP", "META", "F", "C", "V", "T", "MA", "MS"))
_ETFS = ("SPY", "QQQ", "VTI", "VOO")
_COMPANY_TICKERS = {
    "Apple": "AAPL", "Microsoft": "MSFT", "Amazon": "AMZN", "Google": "GOOGL", "Alphabet": "GOOGL",
    "Meta": "META", "Facebook": "META", "Nvidia": "NVDA", "AMD": "AMD", "Broadcom": "AVGO",
    "Qualcomm": "QCOM", "Intel": "INTC", "Costco": "COST", "Walmart": "WMT", "Target": "TGT",
    "BJ's": "BJ", "Kroger": "KR", "Coca-Cola": "KO", "Coke": "KO", "PepsiCo": "PEP", "Pepsi": "PEP",
    "Keurig Dr Pepper": "KDP", "Monster Beverage": "MNST", "Johnson & Johnson": "JNJ", "Pfizer": "PFE",
    "Merck": "MRK", "AbbVie": "ABBV", "Eli Lilly": "LLY", "Lilly": "LLY", "Crocs": "CROX", "Nike": "NKE",
    "Deckers": "DECK", "Lululemon": "LULU", "Exxon": "XOM", "ExxonMobil": "XOM", "Chevron": "CVX",
    "ConocoPhillips": "COP", "Occidental": "OXY", "Tesla": "TSLA", "General Motors": "GM", "Ford": "F",
    "JPMorgan": "JPM", "Bank of America": "BAC", "Citigroup": "C", "Wells Fargo": "WFC",
    "Goldman Sachs": "GS", "Morgan Stanley": "MS", "Berkshire": "BRK.B", "Berkshire Hathaway": "BRK.B",
    "Visa": "V", "Mastercard": "MA", "Disney": "DIS", "Netflix": "NFLX", "Adobe": "ADBE",
    "Salesforce": "CRM", "Oracle": "ORCL", "Cisco": "CSCO", "IBM": "IBM", "Boeing": "BA",
    "Home Depot": "HD", "McDonald's": "MCD", "Starbucks": "SBUX", "UnitedHealth": "UNH",
    "Procter & Gamble": "PG", "Palantir": "PLTR", "Uber": "UBER", "Airbnb": "ABNB", "PayPal": "PYPL",
    "AT&T": "T", "Spotify": "SPOT", "ASML": "ASML", "TSMC": "TSM", "Toyota": "7203.T", "Shake Shack": "SHAK",
    "S&P 500": "SPY", "S&P500": "SPY", "Nasdaq 100": "QQQ",
}
# Names that are also everyday words ("the price target") count only when capitalised.
_WORDLIKE_NAMES = frozenset(("target", "ford", "meta", "visa", "oracle", "coke", "lilly"))


def _known_symbols() -> frozenset[str]:
    symbols = set(_COMPANY_TICKERS.values()) | set(_ETFS)
    try:
        groups = json.loads((Path(__file__).resolve().parents[2] / "data" / "peer_groups.json").read_text())["groups"]
        symbols.update(t for members in groups.values() for t in members)
    except (OSError, ValueError, KeyError):
        pass
    return frozenset(symbols)


_KNOWN_SYMBOLS = _known_symbols()
_SECURITY_NAMES = re.compile(
    r"(?<![\w.&])(?P<name>" + "|".join(sorted(map(re.escape, _COMPANY_TICKERS), key=len, reverse=True))
    + r")(?![\w&])|(?<![\w.])(?P<sym>[0-9]{4}\.T|[A-Za-z]{1,5}(?:\.[A-Za-z])?)(?!\w)",
    re.IGNORECASE,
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
    """Tickers in the order named. Company names and known symbols resolve in any case; an unknown
    symbol is accepted only as capitals inside a mixed-case question (PLTR)."""
    seen = []
    question = re.sub(r"\bp/e\b", "", question, flags=re.IGNORECASE)
    mixed = any(c.islower() for c in question) and any(c.isupper() for c in question)
    # three or more capitalised words in a row is shouting ("IS MSFT A GOOD BUY RIGHT NOW"), not symbols
    shouted = [r.span() for r in re.finditer(r"(?<![\w.])[A-Z]+(?:['’][A-Z]+)*(?: +[A-Z]+(?:['’][A-Z]+)*){2,}(?!\w)", question)]
    for m in _SECURITY_NAMES.finditer(question):
        text = m.group("name") or m.group("sym")
        if m.group("name"):
            if text.lower() in _WORDLIKE_NAMES and (
                    not text[0].isupper() or question[:m.start()].lower().endswith("price ")):
                continue
            t = _ALIASES[text.lower()]
        else:
            t, typed_caps = text.upper(), text.isupper() and mixed
            if t in _NOT_TICKERS or len(t) == 1 and question[max(m.start() - 1, 0)] in "'’":
                continue
            if t in _KNOWN_SYMBOLS:
                if t in _AMBIGUOUS and not typed_caps:
                    continue
            elif not t[0].isdigit() and (not typed_caps or len(t) < 2 or "." in t and len(t) < 4
                                         or any(a <= m.start() < b for a, b in shouted)
                                         or re.match(r"['’][A-Za-z]", question[m.end():])):
                continue
        if t not in seen:
            seen.append(t)
    return seen


def keyword_router(req: Request) -> list[str]:
    q = req.question.lower()
    if re.search(_CHANGES, q):
        return ["briefer"]
    if req.tickers and not req.portfolio and "performed" in q and "volatile" in q:
        return ["technical"]
    plan = [name for name, pat in _KEYWORDS.items() if re.search(pat, q)]
    owns = bool(req.tickers) and bool(re.search(_OWNS, q))
    personal = owns or bool(req.portfolio) or bool(re.search(_PERSONAL, q))
    if "risk" in plan and req.tickers and not personal:
        plan.remove("risk")
    if owns:
        if "risk" not in plan:
            plan.append("risk")
        if "value" not in plan and "technical" not in plan:
            plan += ["value", "technical"]
    if req.tickers and re.search(_DECISION, q) and not re.search(_WHAT_IF, q):
        if "value" not in plan and "technical" not in plan:
            plan += ["value", "technical"]
        if personal and "risk" not in plan:
            plan.append("risk")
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
            text = "I could not match this question to a specialist."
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
            if not planned:
                plan_source = "llm (no specialist matched)"
        except llm.LLMError as e:
            plan_source = f"keyword (llm failed: {e})"
    req = Request(question=question, run_id=new_run(), tickers=tickers,
                  portfolio=portfolio, horizon=horizon or infer_horizon(question))
    out = (graph or build_graph()).invoke({"request": req, "findings": [], "planned": planned},
                                          config={"configurable": {"log": log, "use_llm": use_llm}})
    return {**out, "plan_source": plan_source, "log": log.for_run(req.run_id)}
