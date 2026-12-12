# Backend API

`api.py` puts the committee graph behind HTTP for the chat UI. It is the same graph `ask.py` runs.

## Run it

```
uvicorn --factory api:create_app --reload                    # live data; uses the LLM when OPENAI_API_KEY is set in .env
COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload   # stub specialists and mock market data, no network or keys
```

The server listens on `http://localhost:8000`.

Mock or live is fixed when the server starts. A request cannot switch it, because the briefer reads its data source from the environment. In mock mode every answer uses the same fixed numbers, which is enough to build the UI against.

| Variable | Effect |
|---|---|
| `COMMITTEE_MOCK` | `1` starts the server on stub specialists and mock data, and never calls OpenAI. |
| `CORS_ORIGINS` | Comma-separated browser origins allowed to call the API. Defaults to `http://localhost:5173,http://localhost:3000`. |
| `DB_PATH` | SQLite file for the tool log and holdings, as in the rest of the project. |

## Endpoints

| Endpoint | What it does |
|---|---|
| `POST /clarify` | `{"question": "..."}`. Says whether to ask the user for a time frame first: true only for a buy, sell or hold question about a named stock that gives none. Returns the prompt and the short, medium and long options to offer. Only the chat UI uses it; `/ask` is unchanged. |
| `POST /ask` | Runs one question through the graph. Returns the checked answer, the specialists' findings, the conflict resolution, the sentences the fact checker dropped, the run's tool-log rows, a `guardrails` report (`passed`, `modified`, `held`, `blocked` or `declined`, plus any reasons a person should check it) and a `disclaimer` to show beside the answer. A blocked or declined question returns 200 with a refusal and an empty trace. See `docs/safety.md`. |
| `GET /health` | Says the server is up, whether it is in mock mode, and whether it has an LLM key. |
| `GET /chart/{ticker}` | About a year of daily closes with the 50- and 200-day averages, for the UI's price chart. `?frame=weekly` returns five years of weekly closes with the 10- and 40-week averages, the chart the technical analyst reads for a long horizon. Display only: not written to the tool log and not evidence for any answer. Returns 409 in mock mode, which has no price history. |
| `GET /docs` | Swagger UI. Every field of every request and response is described there, and requests can be sent from the page. |
| `GET /openapi.json` | The same schema as JSON. |

The field reference lives in Swagger, generated from the Pydantic models in `api.py`, so it cannot fall behind the code. TypeScript types for the UI can be generated from the schema while the server is running:

```
npx openapi-typescript http://localhost:8000/openapi.json -o src/api.d.ts
```

## Example

```
curl -X POST localhost:8000/ask -H 'content-type: application/json' \
  -d '{"question": "Is AAPL cheap, and how is the trend?", "horizon": "long"}'
```

Only `question` is required. On a live server, a named `portfolio` has to be imported into the `DB_PATH` database before it is used; otherwise the risk and briefer findings say there are no holdings saved for it. For the demo portfolio:

```
python -c "from datalayer.holdings import import_holdings; import_holdings('data/sample_holdings.csv', 'demo')"
```

Mock mode needs no import. There, the example above returns (one of the two `trace` rows shown):

```json
{
  "run_id": "348a93a45a13",
  "question": "Is AAPL cheap, and how is the trend?",
  "answer": "AAPL is in an uptrend: the 50-day average of $221.9 is above the 200-day average of $209.4, and RSI is 58.3. AAPL trades at 31.2x earnings against a peer median of 27.8x. The specialists disagree; over a long-term horizon the bearish view carries more weight.",
  "tickers": ["AAPL"],
  "portfolio": null,
  "horizon": "long",
  "plan": ["value", "technical"],
  "plan_source": "keyword",
  "draft_source": "plain",
  "findings": [
    {
      "agent": "technical",
      "stance": "bullish",
      "confidence": 0.7,
      "summary": "AAPL is in an uptrend: the 50-day average of $221.9 is above the 200-day average of $209.4, and RSI is 58.3.",
      "evidence": [2],
      "risk_flags": [],
      "would_change": "The 50-day average crossing below the 200-day average."
    },
    {
      "agent": "value",
      "stance": "bearish",
      "confidence": 0.6,
      "summary": "AAPL trades at 31.2x earnings against a peer median of 27.8x.",
      "evidence": [1],
      "risk_flags": [],
      "would_change": "A P/E at or below the peer median."
    }
  ],
  "resolution": {
    "stance": "bearish",
    "rule": 3,
    "show_both_sides": false,
    "trace": "long horizon: bullish 0.35 vs bearish 1.80; stat check: technical weight x0.5 (...)",
    "lean": null,
    "votes": {"bullish": 0.35, "bearish": 1.8},
    "ballots": [
      {"agent": "technical", "stance": "bullish", "confidence": 0.7, "base_weight": 1.0, "weight": 0.5, "points": 0.35,
       "note": "Tested on 2016 to 2026 prices, stocks it called an uptrend returned ..."},
      {"agent": "value", "stance": "bearish", "confidence": 0.6, "base_weight": 3.0, "weight": 3.0, "points": 1.8, "note": ""}
    ],
    "win_share": 0.6
  },
  "ownership": {
    "numbers": "model",
    "stance": "model",
    "wording": "model",
    "llm_stance": null,
    "agrees": null,
    "reason": "The standard wording is used, not the language model's."
  },
  "confidence": {"llm": null, "statistical": []},
  "dropped": [],
  "trace": [
    {
      "id": 1,
      "run_id": "348a93a45a13",
      "tool": "value_snapshot",
      "args": {"ticker": "AAPL"},
      "output": {"ticker": "AAPL", "pe_ratio": 31.2, "peer_median_pe": 27.8, "revenue_growth": 0.062},
      "ts": "2026-11-22T16:39:02Z",
      "source": "mock",
      "as_of_date": null,
      "derived": true,
      "status": "ok",
      "error": null
    }
  ]
}
```

`confidence` is a **signal strength** from 0 to 1: how strongly an analyst's own numbers lean one way. It comes from a hand-made formula and has not been calibrated, so it is not a probability that the call is right. The committee's weighted vote (`resolution.votes`) is built from these scores and is a score too. Show it as "signal strength", never as a percentage chance.

`ownership` records who produced each part of the answer. `numbers` and `stance` are always `model`: the Python specialists and the conflict rules. `wording` is `llm` when the LLM's draft survived the fact check and `model` when the plain draft was used instead (the LLM was off, its call failed, or the fact checker removed at least as many sentences from its draft as it kept, and more than from the plain one; `draft_source` then reads `plain (llm draft failed the fact check)`). `llm_stance` is the LLM's own read of the findings and `agrees` says whether it matches `resolution.stance` (or `resolution.lean` when both sides are shown). A difference is recorded and never acted on. Both are `null` when the LLM was not used.

`confidence` reports two kinds, apart from each finding's signal strength. `llm` is the LLM's judgement, one extra call: `{"stance", "confidence": "low" | "medium" | "high", "reason"}`, how well the findings answer the question and how much they agree. It is `null` when the LLM is off or the call fails, and `reason` is `null` if it contained a digit. `statistical` lists figures the specialists already logged in this run, each with the `trace` row id (`row`) it was read from: `typical_month_move` (one standard deviation of a one-month move, a fraction, with `ticker`) and `var_95` (historical one-day value at risk, a fraction, with `usd` and `portfolio`). It is empty when no specialist logged one. Nothing in `confidence` is a probability that the answer is right.

On a what-if purchase of one named stock ("add 100 shares of Apple", "invest $5,000 in MSFT", "put another 10% of my portfolio into Nvidia") the risk manager's `portfolio_weights` row also carries `post_trade.trade_value`, `trade_cost_usd` and `trade_cost_fraction`, plus `ticker`, `added_shares` and, for a percent request, `reallocated_weight` (the weight if the money came from selling other holdings) (an assumed one-way cost from `common/costs.py`), and its summary states them. Its summary also gives the portfolio's return over the price history next to SPY's, when SPY prices could be fetched.

`plan` is in the order the router chose the specialists. `plan_source` is `keyword`, `llm`, or `llm (no specialist matched)` when the LLM planned the question and named no specialist; a failed LLM call appends `(llm failed: ErrorType)`. `findings` is sorted by agent name.

Each finding's `evidence` lists the ids of the `trace` rows its numbers came from, which is the link the visible tool trace needs.

A bad request (blank `question`, unknown `horizon`, a `portfolio` that is not 3 to 40 letters, digits, `-` or `_`) returns 422. With `API_KEY` set, a missing or wrong `X-API-Key` returns 401. Past a rate limit the response is 429 with `Retry-After`. If the graph raises, the response is a 500 whose `detail` names only the error type; the full error is in the server log, because it can contain request URLs.

## Portfolios

A portfolio is a name for a set of saved positions. The frontend makes up a private id (`p-` and 32 random hex digits) and keeps it in the browser. There are no accounts, so **anyone who knows an id can read or replace that portfolio**; `demo` and `default` are reserved and cannot be overwritten.

| Call | What it does |
|---|---|
| `POST /portfolio` `{"name", "csv"}` | Saves CSV text (`ticker`, `shares`, optional `cost_basis`), replacing what was saved under that name; the previous version is kept for `restore`. Shares must be positive and at most 1,000,000,000, and cost per share positive and at most 10,000,000 (`inf`, `nan` and negative values are refused). The header row is optional: without one, each line is ticker, shares, then cost per share, split on commas, spaces or tabs. Tickers must look like tickers and a portfolio holds at most 200 positions. 422 with the reason if the CSV is wrong. |
| `GET /portfolio/{name}` | The saved positions, or 404. On a live server each position also has `last_price`, `market_value`, `weight` (share of the priced total) and `gain_pct` (against `cost_basis`); a ticker with no price comes back without them. |
| `GET /portfolio/{name}/briefings` | The briefings saved for that portfolio, newest first, up to 20. One is saved each time the market briefer answers about it. `text` is rendered from the saved snapshot. |
| `POST /portfolio/{name}/restore` | Undoes the last replace: brings back the previous version (the last 5 are kept), and keeps the version it replaces so calling it again swaps back. 404 if there is no earlier version. |
| `POST /portfolio/sync` `{"name", "provider": "alpaca", "key_id"?, "secret"?}` | Reads the long positions from an Alpaca account and saves them. With `key_id` and `secret` (the caller's own **paper** keys) it uses those; without them it uses the server's own account, if it has one. 502 if the broker is unreachable or refuses the keys. |

`GET /health` lists `brokers`: the providers this server has keys for. Broker keys stay in the server's environment (`ALPACA_KEY_ID`, `ALPACA_SECRET_KEY`, and `ALPACA_BASE_URL`, which defaults to Alpaca's paper-trading account). The caller's own keys are used for that one request only: never saved, never logged, never echoed back (validation errors leave the request body out), and only ever sent to Alpaca's paper-trading address. The code only reads positions; it has no order calls. A saved portfolio is then used by passing its name as `portfolio` to `/ask`.

## Data sources (WRDS)

The chat UI's **Data sources** panel logs in to WRDS with the user's own account, brings the saved extract (`data/wrds/`) up to date, and chooses where answers get **prices**: Yahoo (the default, and what the saved benchmark used) or the WRDS extract (CRSP daily data continued with Compustat daily prices, so it runs to the extract's end date). Company financials always come from SEC EDGAR, and a ticker the extract does not have falls back to Yahoo. Each price pull is logged with its source (`yfinance` or `wrds_extract`) and dates.

| Call | What it does |
|---|---|
| `GET /wrds/status` | `connected`, `username`, the saved extract's date coverage (`extract`, null if none), the current `price_source` and the state of any refresh. |
| `POST /wrds/connect` `{"username", "password"}` | Checks the login against WRDS and keeps it **in the server's memory only**: never written to disk, the tool log or the audit trail, never echoed in an error (validation errors leave the body out), forgotten on restart. 400 with WRDS's reason if it is refused. |
| `POST /wrds/disconnect` | Forgets the login. |
| `POST /wrds/refresh` `{"full"?: false}` | Runs in the background, one at a time. `full` false re-pulls only the Compustat daily prices after CRSP's last day (seconds); true re-runs the whole extract (minutes). Poll `GET /wrds/status`. 400 if not connected or already running. |
| `POST /settings/price-source` `{"source": "yahoo" \| "wrds"}` | Chooses where answers get prices for this server. Also set at start by `PRICE_SOURCE`. |

The login is one for the whole server, so the three `POST` calls above are refused (403) from any other machine unless the server has an `API_KEY`. A request that came through a proxy (`TRUST_PROXY` on, or an `X-Forwarded-For`, `Forwarded` or `X-Real-IP` header) never counts as the server's own machine, so behind a proxy or tunnel these calls need the `API_KEY`. They are rate-limited (`WRDS_RATE_PER_MINUTE`, default 10). `WRDS_USERNAME` and `WRDS_PASSWORD` set in the server's environment count as a login too. The value analyst always reads Yahoo prices, because it needs the dividend and split columns the WRDS frame does not carry.

## Not included yet

These were left out of the first version on purpose. Each one waits on a decision.

- **Listing portfolios.** There is no list endpoint on purpose: there are no accounts, so a list would show everyone's portfolios. The browser remembers its own ids.
- **User accounts.** `API_KEY` (one shared key, optional) and per-client rate limits now exist, but there are no per-user accounts. Do not put this on a public URL without at least `API_KEY` and `ASK_RATE_PER_MINUTE` set, and restrict access at the Cloud Run level too: every request spends the class OpenAI key. `docs/safety.md` lists the settings.
- **Streaming.** `/ask` returns once the whole graph has finished. There are no partial results while specialists run.
- **Conversation history.** Each request is one independent question with its own `run_id`.

Asked about the efficient frontier or optimising, the same row carries a `frontier` block: `current`, `min_variance` and `max_sharpe` (each `return`, `volatility`, `sharpe`, `weights`), the `frontier` curve, and `return_at_current_risk`. It is long-only over the stocks held, from the same price history, and is not a forecast.
