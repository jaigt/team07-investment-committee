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
import re
import sys
from typing import Any, Literal

root = pathlib.Path(__file__).parent
for p in ("agents/market-briefer", "agents/fact-checker", "agents/conflict-rules",
          "agents/technical", "agents/value", "agents/risk", "agents/lead-analyst"):
    sys.path.insert(0, str(root / p))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator

import lead_graph
from common import llm
from common.sqlite_log import SqliteToolLog
from datalayer import prices
from specialists import STUBS

logger = logging.getLogger("committee.api")
_DEV_ORIGINS = "http://localhost:5173,http://localhost:3000"

Stance = Literal["bullish", "bearish", "neutral"]
Horizon = Literal["short", "medium", "long"]
Agent = Literal["value", "technical", "risk", "briefer"]

# Error text written by the data layer and the LLM client is raw exception text. It can hold request URLs
# (with query strings), file paths and key-shaped tokens, so the response models below strip those before
# anything reaches the browser. The unredacted text stays in the tool log and the server log.
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
_PATH = re.compile(r"(?<![\w.])(?:~|[A-Za-z]:)?(?:[/\\][\w.@+-]+){2,}[/\\]?")
_TOKEN = re.compile(r"\b(?:sk|pk|key|token)[-_][\w-]{6,}|\b[A-Za-z0-9_-]{32,}\b", re.IGNORECASE)
_LLM_FAILED = re.compile(r"^(\w+) \(llm failed: (?:([A-Za-z_]\w*): )?.*\)$", re.DOTALL)
_MAX_ERROR = 200


def redact(text: str) -> str:
    """Remove URLs, file paths and key-shaped tokens from an error message, and cap its length."""
    text = _URL.sub("[url]", text)
    text = _PATH.sub("[path]", text)
    text = _TOKEN.sub("[redacted]", text)
    return text if len(text) <= _MAX_ERROR else text[:_MAX_ERROR].rstrip() + "..."


def redact_source(text: str) -> str:
    """'keyword (llm failed: RateLimitError: <anything>)' -> 'keyword (llm failed: RateLimitError)'."""
    m = _LLM_FAILED.match(text)
    if not m:
        return text
    return f"{m[1]} (llm failed: {m[2]})" if m[2] else f"{m[1]} (llm failed)"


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
    confidence: float = Field(ge=0, le=1, description="Signal strength, 0 to 1: how strongly the analyst's own numbers lean "
                                                      "one way. A hand-made score, not a probability that the call is right.")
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
    error: str | None = Field(description="Why the call failed, with URLs, file paths and tokens removed.")

    @field_validator("error")
    @classmethod
    def _redact_error(cls, v: str | None) -> str | None:
        return None if v is None else redact(v)


class AskResponse(BaseModel):
    run_id: str = Field(description="Identifies this question's run. Every `trace` row carries it.")
    question: str
    answer: str = Field(description="The final text, after the fact checker. Show this to the user.")
    tickers: list[str] = Field(description="Tickers the graph worked with.")
    portfolio: str | None
    horizon: Horizon | None = Field(description="`null` when none was given or found in the question.")
    plan: list[Agent] = Field(description="The specialists that were called, in the order the router chose them. "
                                         "Empty when the question matched none.")
    plan_source: str = Field(description="`llm`, `llm (no specialist matched)` or `keyword`. If an LLM call failed, `(llm failed: ErrorType)` follows.")
    draft_source: str = Field(description="`llm` or `plain`. If an LLM call failed, `(llm failed: ErrorType)` follows.")
    findings: list[FindingOut] = Field(description="One per specialist whose summary survived the fact check.")
    resolution: Resolution
    dropped: list[str] = Field(description="Sentences the fact checker removed because a number could not be traced.")
    trace: list[TraceRow] = Field(description="Every tool_log row written during this run, in order.")

    @field_validator("plan_source", "draft_source")
    @classmethod
    def _redact_source(cls, v: str) -> str:
        return redact_source(v)


class Health(BaseModel):
    status: Literal["ok"]
    mock: bool = Field(description="True when the server runs stub specialists on mock data.")
    llm: bool = Field(description="True when the server has an OpenAI key and is not in mock mode.")


class Error(BaseModel):
    detail: str


class ChartData(BaseModel):
    """About one year of daily closes with the 50- and 200-day averages, for drawing the price chart.

    Display only: these numbers are not evidence for any answer, so they are not written to the tool log."""
    ticker: str
    dates: list[str] = Field(description="Trading days, oldest first, YYYY-MM-DD.")
    close: list[float]
    sma_50: list[float | None] = Field(description="`null` until 50 closes are available.")
    sma_200: list[float | None] = Field(description="`null` until 200 closes are available.")
    source: str


class ClarifyRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class HorizonOption(BaseModel):
    value: Horizon
    label: str


class Clarify(BaseModel):
    """Whether the committee should ask the user for a time frame before it answers."""
    needs_horizon: bool
    prompt: str = Field(description="What to ask the user. Empty when `needs_horizon` is false.")
    options: list[HorizonOption] = Field(description="The answers to offer. Empty when `needs_horizon` is false.")


_DECISION = re.compile(r"\b(should i|buy|sell|hold|invest(?:ing)?|get into|add to|worth (?:buying|owning)|"
                       r"good (?:buy|investment))\b", re.I)
HORIZON_PROMPT = "Over what time frame are you thinking? It changes which chart the analysts read."
HORIZON_OPTIONS = [HorizonOption(value="short", label="Short: days to weeks"),
                   HorizonOption(value="medium", label="Medium: weeks to months"),
                   HorizonOption(value="long", label="Long: a year or more")]


def needs_horizon(question: str) -> bool:
    """A buy, sell or hold question about a named stock that gives no time frame. Other questions
    (risk, valuation, what happened) do not depend on one, so they are never held up."""
    return (bool(_DECISION.search(question)) and bool(lead_graph.extract_tickers(question))
            and lead_graph.infer_horizon(question) is None)


class _NoLog:
    """get_prices logs every pull; chart data is not evidence, so its pull goes nowhere."""
    def record(self, *args, **kwargs) -> dict:
        return {"id": 0}


_TICKER = re.compile(r"[A-Z0-9.=^-]{1,15}")
CHART_DAYS = 252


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

    @app.post("/clarify", summary="Should the user be asked for a time frame first?")
    def clarify(body: ClarifyRequest) -> Clarify:
        if needs_horizon(body.question):
            return Clarify(needs_horizon=True, prompt=HORIZON_PROMPT, options=HORIZON_OPTIONS)
        return Clarify(needs_horizon=False, prompt="", options=[])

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
            plan=r["plan"],
            plan_source=r["plan_source"],
            draft_source=r["draft_source"],
            findings=[FindingOut.model_validate(f) for f in sorted(r["checked"], key=lambda f: f.agent)],
            resolution=Resolution.model_validate(r["resolution"]),
            dropped=r["dropped"],
            trace=[TraceRow.model_validate(row) for row in r["log"]],
        )

    @app.get("/chart/{ticker}", summary="Daily closes and moving averages for the price chart",
             responses={404: {"model": Error, "description": "No price data for this ticker."},
                        409: {"model": Error, "description": "The server runs on mock data, which has no price history."}})
    def chart(ticker: str) -> ChartData:
        if mock:
            raise HTTPException(409, "Price charts need live data; this server runs on mock data.")
        t = ticker.strip().upper()
        if not _TICKER.fullmatch(t):
            raise HTTPException(422, "That does not look like a ticker.")
        try:
            df = prices.get_prices(t, "2y", log=_NoLog())   # two years, so the 200-day average covers the last one
        except prices.DataUnavailable:
            raise HTTPException(404, f"No price data for {t}.")
        close = df["Close"].dropna()
        keep = close.index[-CHART_DAYS:]

        def cents(series) -> list[float | None]:
            return [None if v != v else round(float(v), 2) for v in series.loc[keep]]   # v != v is NaN

        return ChartData(ticker=t, dates=[d.strftime("%Y-%m-%d") for d in keep], close=cents(close),
                         sma_50=cents(close.rolling(50).mean()), sma_200=cents(close.rolling(200).mean()),
                         source="yfinance")

    return app
