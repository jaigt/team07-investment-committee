"""HTTP API over the committee graph, for the chat UI.

    uvicorn --factory api:create_app --reload                    # live data; uses the LLM when OPENAI_API_KEY is set in .env
    COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload   # stub specialists and mock market data, no network or keys

    POST /ask      {"question": "...", "portfolio": "demo", "horizon": "long", "use_llm": false}
    GET  /health
    GET  /docs     Swagger UI; the schema itself is at /openapi.json

Every request and response body is a Pydantic model below, so the Swagger page
is the field reference. docs/api.md covers what it cannot: run modes and what
is not built yet.

CORS_ORIGINS is a comma-separated list of allowed browser origins; it defaults
to the usual Vite and Create React App dev servers.
"""
from __future__ import annotations

import logging
import os
import pathlib
import sys
from typing import Any, Literal

root = pathlib.Path(__file__).parent
for p in ("agents/market-briefer", "agents/fact-checker", "agents/conflict-rules",
          "agents/technical", "agents/value", "agents/risk", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

import lead_graph
from common import llm
from common.sqlite_log import SqliteToolLog
from specialists import STUBS

logger = logging.getLogger("committee.api")
_DEV_ORIGINS = "http://localhost:5173,http://localhost:3000"

Stance = Literal["bullish", "bearish", "neutral"]
Horizon = Literal["short", "medium", "long"]
Agent = Literal["value", "technical", "risk", "briefer"]


class AskRequest(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [
        {"question": "Is AAPL cheap, and how is the trend?", "horizon": "long"},
        {"question": "How risky is my portfolio?", "portfolio": "demo"},
    ]})

    question: str = Field(min_length=1, max_length=2000, description="The user's question.")
    portfolio: str | None = Field(None, description="Name of a saved portfolio, for example `demo`.")
    horizon: Horizon | None = Field(None, description="Leave out to have the horizon read from the question.")
    use_llm: bool | None = Field(None, description="`false` forces keyword routing and the plain draft. "
                                                   "Leave out to use the LLM when the server has a key.")


class FindingOut(BaseModel):
    """One specialist's view, after the fact checker has removed any untraceable sentence from its summary."""
    model_config = ConfigDict(from_attributes=True)

    agent: Agent
    stance: Stance
    confidence: float = Field(ge=0, le=1)
    summary: str = Field(description="Plain sentences. Every number in them is in a `trace` row.")
    evidence: list[int] = Field(description="Ids of the `trace` rows this finding's numbers came from.")
    risk_flags: list[str] = Field(description="Risk manager only: one entry per breached risk limit.")
    would_change: str = Field(description="What would flip this view. Empty when the agent gave none.")


class Votes(BaseModel):
    bullish: float
    bearish: float


class Resolution(BaseModel):
    """What the conflict rules decided."""
    stance: Stance = Field(description="The committee's stance. `neutral` when a split is left open.")
    rule: Literal[1, 3, 4] | None = Field(description="1 = a risk limit overrode another view, 3 = the horizon "
                                                      "weights decided, 4 = still split. `null` = no disagreement.")
    show_both_sides: bool = Field(description="True when the answer presents both views without a verdict.")
    trace: str = Field(description="One line on why this rule applied.")
    lean: Literal["bullish", "bearish"] | None = Field(None, description="Rule 4 only: which way the weighted vote "
                                                                         "leans. Not a verdict.")
    votes: Votes | None = Field(None, description="Rule 4 only: the weighted vote behind `lean`.")


class TraceRow(BaseModel):
    """One tool_log row: a data pull or a number computed from one."""
    id: int
    run_id: str
    tool: str = Field(description="The function that was called, for example `get_prices` or `value_snapshot`.")
    args: dict[str, Any]
    output: dict[str, Any] | list[Any] | None = Field(description="What the tool returned. `null` on an error.")
    ts: str = Field(description="When the row was written, UTC, ISO 8601.")
    source: str | None = Field(description="Where the data came from, for example `yfinance`, `edgar` or `mock`.")
    as_of_date: str | None = Field(description="The date the data refers to, when the tool reports one.")
    derived: bool = Field(description="True for a number computed in Python from other rows.")
    status: Literal["ok", "error"]
    error: str | None


class AskResponse(BaseModel):
    run_id: str = Field(description="Identifies this question's run. Every `trace` row carries it.")
    question: str
    answer: str = Field(description="The final text, after the fact checker. Show this to the user.")
    tickers: list[str] = Field(description="Tickers the graph worked with.")
    portfolio: str | None
    horizon: Horizon | None = Field(description="`null` when none was given or found in the question.")
    plan: list[Agent] = Field(description="The specialists that were called. Empty when the question matched none.")
    plan_source: str = Field(description="`llm` or `keyword`. If an LLM call failed, the reason follows in brackets.")
    draft_source: str = Field(description="`llm` or `plain`. If an LLM call failed, the reason follows in brackets.")
    findings: list[FindingOut] = Field(description="One per specialist whose summary survived the fact check.")
    resolution: Resolution
    dropped: list[str] = Field(description="Sentences the fact checker removed because a number could not be traced.")
    trace: list[TraceRow] = Field(description="Every tool_log row written during this run, in order.")


class Health(BaseModel):
    status: Literal["ok"]
    mock: bool = Field(description="True when the server runs stub specialists on mock data.")
    llm: bool = Field(description="True when the server has an OpenAI key and is not in mock mode.")


class Error(BaseModel):
    detail: str


def _is_on(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def create_app(*, mock: bool | None = None, log: SqliteToolLog | None = None) -> FastAPI:
    mock = _is_on(os.getenv("COMMITTEE_MOCK")) if mock is None else mock
    # The briefer picks its data source from the environment, so mock or live is fixed per server, not per request.
    # That is also why there is no module-level `app`: importing this file must not change the environment.
    os.environ.setdefault("BRIEFER_DATA", "mock" if mock else "live")
    graph = lead_graph.build_graph(STUBS) if mock else lead_graph.build_graph()

    app = FastAPI(title="AI Investment Committee", version="0.1.0",
                  description="Ask the committee a question and get the checked answer with its tool trace.")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", _DEV_ORIGINS).split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/health", summary="Is the server up, and in which mode")
    def health() -> Health:
        return Health(status="ok", mock=mock, llm=llm.available() and not mock)

    @app.post("/ask", summary="Ask the committee one question",
              responses={500: {"model": Error, "description": "The graph raised. Only the error type is returned; "
                                                              "the full error is in the server log."}})
    def ask(body: AskRequest) -> AskResponse:   # a plain def: FastAPI runs it in a worker thread, the graph blocks on network calls
        question = body.question.strip()
        if not question:
            raise HTTPException(422, "question is empty")
        try:
            r = lead_graph.run(question, horizon=body.horizon, portfolio=body.portfolio or None,
                               graph=graph, log=log, use_llm=False if mock else body.use_llm)
        except Exception as e:
            logger.exception("committee run failed")
            # The exception text can hold request URLs, so only its type goes to the browser.
            raise HTTPException(500, f"The committee could not answer this question ({type(e).__name__}).")
        req = r["request"]
        return AskResponse(
            run_id=req.run_id,
            question=req.question,
            answer=r["answer"],
            tickers=req.tickers,
            portfolio=req.portfolio,
            horizon=req.horizon,
            plan=sorted(r["plan"]),
            plan_source=r["plan_source"],
            draft_source=r["draft_source"],
            findings=[FindingOut.model_validate(f) for f in sorted(r["checked"], key=lambda f: f.agent)],
            resolution=Resolution.model_validate(r["resolution"]),
            dropped=r["dropped"],
            trace=[TraceRow.model_validate(row) for row in r["log"]],
        )

    return app
