"""HTTP API over the committee graph, for the chat UI.

    uvicorn --factory api:create_app --reload                    # live data; uses the LLM when OPENAI_API_KEY is set in .env
    COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload   # stub specialists and mock market data, no network or keys

    POST /clarify  {"question": "..."}    should the UI ask for a time frame first?
    POST /ask      {"question": "...", "portfolio": "demo", "horizon": "long", "use_llm": false}
    POST /portfolio, POST /portfolio/sync, GET /portfolio/{name}, GET /portfolio/{name}/briefings,
    POST /portfolio/{name}/restore
    GET  /chart/{ticker}?frame=weekly
    GET  /wrds/status, POST /wrds/connect, POST /wrds/disconnect, POST /wrds/refresh, POST /settings/price-source
    GET  /health
    GET  /docs     Swagger UI; the schema itself is at /openapi.json

Every request and response body is a Pydantic model below, so the Swagger page
is the field reference. docs/api.md covers what it cannot: run modes and the
known limitations.

CORS_ORIGINS is a comma-separated list of allowed browser origins; it defaults
to http://localhost:5173 (where frontend/README.md serves the page) and
http://localhost:3000.

Safety settings (all optional; see docs/safety.md):
    API_KEY                    if set, every route except /health needs the header `X-API-Key: <value>`
    ASK_RATE_PER_MINUTE        /ask requests per client per minute (default 30; 0 turns the limit off)
    PORTFOLIO_RATE_PER_MINUTE  portfolio requests per client per minute (default 60); /portfolio/sync gets a sixth of it
    CHART_RATE_PER_MINUTE      /chart requests per client per minute (default 120)
    WRDS_RATE_PER_MINUTE       /wrds and /settings requests per client per minute (default 10)
    LLM_DAILY_CAP              model-backed answers per day; past it, answers use the keyword router and plain draft
    TRUST_PROXY=1              take the client address from X-Forwarded-For (set only behind a proxy you control)
    GUARD_RETENTION_DAYS       delete guard events older than this at start-up (default 90; 0 keeps them)
"""
from __future__ import annotations

import hmac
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

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

import briefer
import briefing_store
import lead_graph
import technical as technical_agent
from common import llm
from common.guards import DISCLAIMER, audit
from common.guards.limits import DailyCap, RateLimiter, env_int
from common.sqlite_log import SqliteToolLog
from datalayer import broker, holdings, prices, source as data_source, wrds_session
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
    portfolio: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{3,40}$", description="Name of a saved portfolio, for example `demo`.")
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


class Ballot(BaseModel):
    """One analyst's line in the weighted vote: `confidence` x `weight` = `points`."""
    agent: Agent
    stance: Literal["bullish", "bearish"]
    confidence: float
    base_weight: float = Field(description="The horizon's weight for this analyst; 1 when no horizon was given.")
    weight: float = Field(description="The weight used. Half of `base_weight` when the analyst's calls failed their test.")
    points: float
    note: str = Field(description="Why the weight was cut, in plain words. Empty when it was not.")


class Resolution(BaseModel):
    """What the conflict rules decided."""
    stance: Stance = Field(description="The committee's stance. `neutral` when a split is left open.")
    rule: Literal[1, 3, 4] | None = Field(description="1 = a risk limit overrode another view, 3 = the horizon "
                                                      "weights decided, 4 = still split. `null` = no disagreement.")
    show_both_sides: bool = Field(description="True when the answer presents both views without a verdict.")
    trace: str = Field(description="One line on why this rule applied.")
    lean: Literal["bullish", "bearish"] | None = Field(None, description="Rule 4 only: which way the weighted vote "
                                                                         "leans. Not a verdict.")
    votes: Votes | None = Field(None, description="Rules 3 and 4: each side's points in the weighted vote.")
    ballots: list[Ballot] | None = Field(None, description="Rules 3 and 4: the vote line by line; `votes` is their sum by side.")
    win_share: float | None = Field(None, description="The share of the points a side needs to win under rule 3. "
                                                      "`null` when no horizon was given, so no side can win.")


class Ownership(BaseModel):
    """Who produced each part of the answer."""
    numbers: Literal["model"] = Field(description="Always `model`: every number comes from the Python specialists "
                                                  "and the tool log, never from the LLM.")
    stance: Literal["model"] = Field(description="Always `model`: the stance comes from the conflict rules.")
    wording: Literal["llm", "model"] = Field(description="`llm` when the LLM's draft survived the fact check. `model` "
                                                         "when the plain draft was used because the LLM was off, "
                                                         "failed, or lost most of its draft to the fact checker.")
    llm_stance: Stance | None = Field(description="The LLM's own read of the findings. `null` when the LLM was not "
                                                  "used or its call failed. Kept as a second opinion, never acted on.")
    agrees: bool | None = Field(description="Whether `llm_stance` equals `resolution.stance`, or `resolution.lean` when both sides are shown. `null` without an LLM read.")
    reason: str = Field(description="One plain sentence on who wrote the wording and, if the LLM read differs, why it did not change the stance.")


class LlmConfidence(BaseModel):
    """The LLM's judgement of how well the findings answer the question. It is not a statistic."""
    stance: Stance
    confidence: Literal["low", "medium", "high"] = Field(description="How well the findings answer the question and "
                                                                     "how much they agree.")
    reason: str | None = Field(description="One sentence with no digits. `null` when the LLM gave none, or gave one "
                                           "with a digit in it.")


class StatConfidence(BaseModel):
    """A range or loss figure a specialist computed in Python and logged in this run."""
    measure: Literal["typical_month_move", "var_95"] = Field(description="`typical_month_move`: a one-standard-deviation "
                                                                         "one-month move, technical analyst. `var_95`: "
                                                                         "historical one-day value at risk, risk manager.")
    value: float = Field(description="A fraction (0.083 is 8.3%).")
    usd: float | None = Field(None, description="`var_95` only: the same loss in dollars.")
    ticker: str | None = Field(None, description="`typical_month_move` only.")
    portfolio: str | None = Field(None, description="`var_95` only.")
    basis: str = Field(description="What the figure means, in a few plain words.")
    row: int | None = Field(description="Id of the `trace` row the figure was read from.")


class Confidence(BaseModel):
    """Two kinds of confidence, kept apart. Each finding's own `confidence` is a signal strength, not either of these."""
    llm: LlmConfidence | None = Field(description="`null` when the LLM was not used or its call failed.")
    statistical: list[StatConfidence] = Field(description="Figures already in the tool log; empty when no specialist logged one.")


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


class GuardEvent(BaseModel):
    rule: str = Field(description="Which check fired, for example `advice_to_act` or `unsupported_ticker`.")
    action: Literal["dropped", "flagged", "held"]
    text: str = Field(description="The sentence it fired on, shortened.")


class GuardInfo(BaseModel):
    """What the guardrails did to this question and its answer. See docs/safety.md."""
    status: Literal["passed", "modified", "held", "blocked", "declined"] = Field(
        description="`passed`: nothing changed. `modified`: the output guard removed sentences. `held`: no answer was "
                    "safe to show. `blocked`: the question tried to steer the assistant. `declined`: the request was "
                    "outside a research tool's job, such as placing a trade.")
    input_flags: list[str] = Field(default_factory=list, description="Things noted on the question, such as `redacted:email`.")
    events: list[GuardEvent] = Field(default_factory=list, description="Sentences the output guard removed or flagged.")
    escalate: bool = Field(description="True when a person should look at this answer before relying on it.")
    reasons: list[str] = Field(default_factory=list, description="Why `escalate` is true.")
    consistency: float | None = Field(None, description="Only with GUARD_SELFCHECK: how often repeated drafts agreed, 0 to 1.")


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
    draft_source: str = Field(description="`llm` or `plain`. If an LLM call failed, `(llm failed: ErrorType)` follows; "
                                          "`plain (llm draft failed the fact check)` when the LLM's wording was set aside.")
    findings: list[FindingOut] = Field(description="One per specialist whose summary survived the fact check.")
    resolution: Resolution
    ownership: Ownership | None = Field(description="Who owns the numbers, the stance and the wording. `null` only if "
                                                    "recording it failed; the answer is unaffected.")
    confidence: Confidence
    dropped: list[str] = Field(description="Sentences the fact checker removed because a number could not be traced.")
    trace: list[TraceRow] = Field(description="Every tool_log row written during this run, in order.")
    guardrails: GuardInfo
    disclaimer: str = Field(description="Show this next to the answer.")

    @field_validator("plan_source", "draft_source")
    @classmethod
    def _redact_source(cls, v: str) -> str:
        return redact_source(v)


class Health(BaseModel):
    status: Literal["ok"]
    mock: bool = Field(description="True when the server runs stub specialists on mock data.")
    llm: bool = Field(description="True when the server has an OpenAI key and is not in mock mode.")
    brokers: list[str] = Field(default_factory=list, description="Brokers this server can read positions from, such as `alpaca`.")


# A portfolio is named by a private id the browser makes up. There are no accounts, so anyone who knows the id can
# read or replace that portfolio, and the API never lists portfolios.
_PORTFOLIO_NAME = re.compile(r"[A-Za-z0-9_-]{3,40}")
_RESERVED = frozenset({"demo", "default"})


class PortfolioUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(description="A private id for this portfolio, 3 to 40 letters, digits, `-` or `_`. `demo` and `default` are reserved.")
    csv: str = Field(max_length=100_000, description="CSV text with columns `ticker`, `shares` and optionally `cost_basis`.")


class PortfolioSync(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    provider: Literal["alpaca"]
    key_id: SecretStr | None = Field(None, max_length=200, description="Your own Alpaca paper-trading key id. Used for this request only, never stored or logged.")
    secret: SecretStr | None = Field(None, max_length=200, description="The matching secret. Give both or neither; with neither, the server's own account is used.")


class Position(BaseModel):
    ticker: str
    shares: float
    cost_basis: float | None = None
    last_price: float | None = Field(None, description="Latest close, when live prices are available.")
    market_value: float | None = Field(None, description="shares times last_price.")
    weight: float | None = Field(None, description="Share of the priced portfolio's value, 0 to 1.")
    gain_pct: float | None = Field(None, description="Gain or loss against cost_basis, as a fraction (0.1 is +10%).")


class PortfolioOut(BaseModel):
    portfolio: str
    positions: list[Position]


class Error(BaseModel):
    detail: str


class WrdsLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64, description="Your WRDS username.")
    password: SecretStr = Field(min_length=1, max_length=256, description="Your WRDS password. Held in the server's memory only.")


class WrdsRefresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full: bool = Field(default=False, description="True re-runs the whole extract (minutes); false only adds the newest daily prices (seconds).")


class PriceSourceChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["yahoo", "wrds"] = Field(description="Where answers get prices. Fundamentals always come from SEC EDGAR.")


class WrdsStatus(BaseModel):
    connected: bool
    username: str | None = None
    from_environment: bool = Field(description="True when the login comes from WRDS_USERNAME and WRDS_PASSWORD on the server.")
    price_source: Literal["yahoo", "wrds"]
    extract: dict[str, Any] | None = Field(description="Date coverage of the saved extract; null when none has been made.")
    refresh: dict[str, Any]


class Briefing(BaseModel):
    """One saved portfolio briefing. `text` is rendered from the saved snapshot, so it holds no new numbers."""
    id: int
    created_at: str = Field(description="When the briefing was made, UTC, ISO 8601.")
    as_of: str = Field(description="The market date the briefing's numbers refer to.")
    portfolio_value: float
    text: str


class ChartData(BaseModel):
    """About one year of daily closes with the 50- and 200-day averages, for drawing the price chart.

    Display only: these numbers are not evidence for any answer, so they are not written to the tool log."""
    ticker: str
    frame: Literal["daily", "weekly"]
    dates: list[str] = Field(description="Trading days (or week-ending Fridays), oldest first, YYYY-MM-DD.")
    close: list[float]
    sma_50: list[float | None] = Field(description="The fast average: 50 days, or 10 weeks on the weekly frame. "
                                                   "`null` until enough closes are available.")
    sma_200: list[float | None] = Field(description="The slow average: 200 days, or 40 weeks on the weekly frame.")
    fast_label: str = Field(description="What `sma_50` is on this frame, for example `50-day` or `10-week`.")
    slow_label: str
    source: str


class ClarifyRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    portfolio: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{3,40}$",
                                  description="The selected portfolio, so selling or keeping a stock it holds is "
                                              "answered from the position without asking for a time frame.")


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


def needs_horizon(question: str, portfolio: str | None = None, log=None) -> bool:
    """A buy, sell or hold question about a named stock that gives no time frame. Other questions
    (risk, valuation, what happened) do not depend on one, so they are never held up. Selling or keeping a stock
    the selected portfolio holds is a question about the user's position, answered from it without a time frame;
    buying more still asks, because the horizon decides how the analysts' views are weighed."""
    tickers = lead_graph.extract_tickers(question)
    if not (_DECISION.search(question) and tickers and lead_graph.infer_horizon(question) is None):
        return False
    if (portfolio and holdings.SELL_OR_HOLD.search(question) and not holdings.BUY_MORE.search(question)
            and holdings.held(portfolio, tickers, log)):
        return False
    return True


class _NoLog:
    """get_prices logs every pull; chart data is not evidence, so its pull goes nowhere."""
    def record(self, *args, **kwargs) -> dict:
        return {"id": 0}


_TICKER = holdings.TICKER
CHART_DAYS = 252
# frame -> (history to pull, bars shown, fast average, slow average, unit). The weekly frame is the one the
# technical analyst reads for a long horizon; 10 and 40 weeks are the weekly twins of 50 and 200 days.
CHART_FRAMES = {"daily": ("2y", CHART_DAYS, 50, 200, "day"),
                "weekly": (technical_agent.HISTORY_PERIOD, technical_agent.FRAMES["long"][0], 10, 40, "week")}
MAX_BRIEFINGS = 20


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

    ask_limit = RateLimiter(env_int("ASK_RATE_PER_MINUTE", 30))
    portfolio_limit = RateLimiter(env_int("PORTFOLIO_RATE_PER_MINUTE", 60))
    sync_limit = RateLimiter(max(1, env_int("PORTFOLIO_RATE_PER_MINUTE", 60) // 6) if env_int("PORTFOLIO_RATE_PER_MINUTE", 60) > 0 else 0)
    chart_limit = RateLimiter(env_int("CHART_RATE_PER_MINUTE", 120))
    wrds_limit = RateLimiter(env_int("WRDS_RATE_PER_MINUTE", 10))
    llm_cap = DailyCap(env_int("LLM_DAILY_CAP", 0))
    db_path = (log or SqliteToolLog()).db_path
    audit.purge(db_path, env_int("GUARD_RETENTION_DAYS", 90))

    def client_key(request: Request) -> str:
        if _is_on(os.getenv("TRUST_PROXY")):
            fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            if fwd:
                return fwd
        return request.client.host if request.client else "unknown"

    @app.middleware("http")
    async def _guard_requests(request: Request, call_next):
        """API key (when one is set) and rate limits, before any handler runs. Both fail closed."""
        path = request.url.path
        if request.method != "OPTIONS" and path not in ("/health",) and not path.startswith(("/docs", "/openapi", "/redoc")):
            key = os.getenv("API_KEY", "")
            if key and not hmac.compare_digest(request.headers.get("x-api-key", ""), key):
                audit.record(db_path, "limit", "blocked", "bad_api_key", detail=path)
                return JSONResponse({"detail": "A valid X-API-Key header is required."}, status_code=401)
            limiter = (ask_limit if path == "/ask" else sync_limit if path == "/portfolio/sync"
                       else portfolio_limit if path.startswith("/portfolio") else chart_limit if path.startswith("/chart")
                       else wrds_limit if path.startswith(("/wrds", "/settings")) else None)
            wait = limiter.retry_after(client_key(request)) if limiter else 0
            if wait:
                audit.record(db_path, "limit", "rate_limited", path)
                return JSONResponse({"detail": f"Too many requests. Try again in {wait} seconds."}, status_code=429,
                                    headers={"Retry-After": str(wait)})
        return await call_next(request)

    # Added last, so it is the outermost layer: a 401 or 429 above still carries the CORS headers the browser needs to read it.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", _DEV_ORIGINS).split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def _invalid(_request, exc: RequestValidationError):
        # FastAPI's default 422 echoes each bad input back, which would include pasted broker keys.
        return JSONResponse({"detail": [{k: v for k, v in e.items() if k not in ("input", "ctx", "url")}
                                        for e in exc.errors()]}, status_code=422)

    @app.get("/health", summary="Is the server up, and in which mode")
    def health() -> Health:
        return Health(status="ok", mock=mock, llm=llm.available() and not mock, brokers=broker.configured())

    def _own_machine(request: Request) -> None:
        """The WRDS login is one for the whole server, so only its own machine (or a caller with the API key) may change it."""
        local = request.client is not None and request.client.host in ("127.0.0.1", "::1", "localhost", "testclient")
        # Behind a proxy on this host every caller's socket address is loopback, so it proves nothing.
        if _is_on(os.getenv("TRUST_PROXY")) or any(h in request.headers for h in ("x-forwarded-for", "forwarded", "x-real-ip")):
            local = False
        if not local and not os.getenv("API_KEY", ""):
            raise HTTPException(403, "WRDS settings can only be changed from the machine that runs the server, "
                                     "or when the server has an API key.")

    @app.get("/wrds/status", summary="The WRDS login, the saved extract's dates and the price source")
    def wrds_status() -> WrdsStatus:
        return WrdsStatus(**wrds_session.status())

    @app.post("/wrds/connect", summary="Log in to WRDS with your own account",
              responses={400: {"model": Error}, 403: {"model": Error},
                         503: {"model": Error, "description": "The WRDS packages are not installed on the server."}})
    def wrds_connect(body: WrdsLogin, request: Request) -> WrdsStatus:
        _own_machine(request)
        try:
            return WrdsStatus(**wrds_session.connect(body.username, body.password.get_secret_value()))
        except ImportError:        # the server was set up without the WRDS packages: say so, not a 500
            raise HTTPException(503, "WRDS support is not installed on this server. Run "
                                     "`pip install -r requirements-wrds.txt` and restart it.")
        except wrds_session.WrdsError as e:
            audit.record(db_path, "wrds", "login_failed", "wrds_connect")
            raise HTTPException(400, f"WRDS did not accept that login: {e}")

    @app.post("/wrds/disconnect", summary="Forget the WRDS login held in memory", responses={403: {"model": Error}})
    def wrds_disconnect(request: Request) -> WrdsStatus:
        _own_machine(request)
        return WrdsStatus(**wrds_session.disconnect())

    @app.post("/wrds/refresh", summary="Bring the saved WRDS extract up to date",
              responses={400: {"model": Error}, 403: {"model": Error}})
    def wrds_refresh(body: WrdsRefresh, request: Request) -> WrdsStatus:
        _own_machine(request)
        try:
            return WrdsStatus(**wrds_session.start_refresh(full=body.full))
        except wrds_session.WrdsError as e:
            raise HTTPException(400, str(e))

    @app.post("/settings/price-source", summary="Choose where answers get prices", responses={403: {"model": Error}})
    def set_price_source(body: PriceSourceChoice, request: Request) -> WrdsStatus:
        _own_machine(request)
        data_source.set_price_source(body.source)
        if body.source == "wrds":
            wrds_session.refresh_if_stale()      # answers then get Compustat's latest day, not the last saved one
        return WrdsStatus(**wrds_session.status())

    def _name(name: str, *, allow_demo: bool = False) -> str:
        name = name.strip()
        if not _PORTFOLIO_NAME.fullmatch(name) or (name in _RESERVED and not (allow_demo and name == "demo")):
            raise HTTPException(422, "Portfolio names are 3 to 40 letters, digits, - or _, and cannot be demo or default.")
        return name

    def _saved(name: str, rows: list[dict], priced: bool = False) -> PortfolioOut:
        out = [Position.model_validate(r) for r in rows]
        if priced and not mock:
            for p in out:       # a ticker with no price just shows without one
                try:
                    p.last_price = round(float(prices.get_prices(p.ticker, "1mo", log=_NoLog())["Close"].dropna().iloc[-1]), 2)
                except Exception:
                    continue
                p.market_value = round(p.shares * p.last_price, 2)
                if p.cost_basis:
                    p.gain_pct = round(p.last_price / p.cost_basis - 1, 4)
            total = sum(p.market_value or 0 for p in out)
            for p in out:
                if p.market_value is not None and total:
                    p.weight = round(p.market_value / total, 4)
        return PortfolioOut(portfolio=name, positions=out)

    @app.post("/portfolio", summary="Save a portfolio from CSV text",
              responses={422: {"model": Error, "description": "A bad name, or a CSV that could not be read."}})
    def save_portfolio(body: PortfolioUpload) -> PortfolioOut:
        name = _name(body.name)
        try:
            return _saved(name, holdings.import_holdings_text(body.csv, name, log))
        except ValueError as e:
            raise HTTPException(422, redact(str(e)))

    @app.get("/portfolio/{name}", summary="The positions saved under a portfolio name",
             responses={404: {"model": Error, "description": "Nothing is saved under this name."}})
    def read_portfolio(name: str) -> PortfolioOut:
        rows = holdings.get_holdings(_name(name, allow_demo=True), log)
        if not rows:
            raise HTTPException(404, "No holdings are saved under this name.")
        return _saved(name.strip(), rows, priced=True)

    @app.post("/portfolio/sync", summary="Fill a portfolio from a connected broker (read-only)",
              responses={422: {"model": Error, "description": "A bad name."},
                         502: {"model": Error, "description": "The broker could not be reached or refused the keys."}})
    def sync_portfolio(body: PortfolioSync) -> PortfolioOut:
        name = _name(body.name)
        try:
            positions = broker.fetch_positions(
                body.provider, body.key_id.get_secret_value() if body.key_id else None,
                body.secret.get_secret_value() if body.secret else None)
            if not positions:
                raise broker.BrokerError("That account has no long positions to import.")
            return _saved(name, holdings.import_holdings_text(
                broker.to_csv(positions), name, log, label=body.provider, source=body.provider))
        except broker.BrokerError as e:
            raise HTTPException(502, str(e))

    @app.post("/portfolio/{name}/restore", summary="Undo the last replace of a portfolio",
              responses={404: {"model": Error, "description": "There is no earlier version to bring back."}})
    def restore_portfolio(name: str) -> PortfolioOut:
        name = _name(name)
        try:
            return _saved(name, holdings.restore_previous(name, log))
        except ValueError as e:
            raise HTTPException(404, str(e))

    @app.post("/clarify", summary="Should the user be asked for a time frame first?")
    def clarify(body: ClarifyRequest) -> Clarify:
        if needs_horizon(body.question, body.portfolio, log):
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
            use_llm = False if mock else body.use_llm
            if use_llm is not False and llm.available() and not llm_cap.take():
                use_llm = False        # over the daily cap: still answered, by the keyword router and the plain draft
            r = lead_graph.run(question, horizon=body.horizon, portfolio=body.portfolio or None,
                               graph=graph, log=log, use_llm=use_llm)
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
            ownership=r.get("ownership"),
            confidence=r.get("confidence") or {"llm": None, "statistical": []},
            dropped=r["dropped"],
            trace=[TraceRow.model_validate(row) for row in r["log"]],
            guardrails=GuardInfo.model_validate(r["guards"]),
            disclaimer=DISCLAIMER,
        )

    @app.get("/chart/{ticker}", summary="Daily closes and moving averages for the price chart",
             responses={404: {"model": Error, "description": "No price data for this ticker."},
                        409: {"model": Error, "description": "The server runs on mock data, which has no price history."}})
    def chart(ticker: str, frame: Literal["daily", "weekly"] = "daily") -> ChartData:
        if mock:
            raise HTTPException(409, "Price charts need live data; this server runs on mock data.")
        t = ticker.strip().upper()
        if not _TICKER.fullmatch(t):
            raise HTTPException(422, "That does not look like a ticker.")
        period, bars, fast, slow, unit = CHART_FRAMES[frame]
        try:
            df = prices.get_prices(t, period, log=_NoLog())   # longer than what is shown, so the slow average is filled in
        except prices.DataUnavailable:
            raise HTTPException(404, f"No price data for {t}.")
        close = (technical_agent.weekly(df)["Close"] if frame == "weekly" else df["Close"]).dropna()
        keep = close.index[-bars:]

        def cents(series) -> list[float | None]:
            return [None if v != v else round(float(v), 2) for v in series.loc[keep]]   # v != v is NaN

        return ChartData(ticker=t, frame=frame, dates=[d.strftime("%Y-%m-%d") for d in keep], close=cents(close),
                         sma_50=cents(close.rolling(fast).mean()), sma_200=cents(close.rolling(slow).mean()),
                         fast_label=f"{fast}-{unit}", slow_label=f"{slow}-{unit}", source="yfinance")

    @app.get("/portfolio/{name}/briefings", summary="Past briefings for a portfolio, newest first")
    def briefings(name: str) -> list[Briefing]:
        out = []
        for b in briefing_store.history((log or SqliteToolLog()).db_path, _name(name, allow_demo=True), limit=MAX_BRIEFINGS):
            snap = b["snapshot"]
            try:
                out.append(Briefing(id=b["id"], created_at=b["created_at"], as_of=snap["as_of"],
                                    portfolio_value=snap["portfolio_value"], text=briefer.render_portfolio(snap)))
            except (KeyError, TypeError, ValueError):
                continue   # a snapshot saved by an older version of the briefer
        return out

    return app
