# team07-investment-committee

A multi-agent AI investment committee. A lead analyst routes each question to specialist agents, resolves their disagreements with fixed rules, and passes the answer through a fact checker that drops any number not found in the run's tool log.

## How a question flows

```
route -> [chosen specialists, in parallel] -> check_findings -> resolve -> draft -> fact_check
```

Every specialist is a callable `(Request, log) -> Finding` (`common/contract.py`). It computes its numbers in Python, records them in the SQLite `tool_log`, and returns the log row ids as evidence. Conflict rules, in order:

1. Risk limits win: a finding with `risk_flags` stands against any disagreeing agent.
2. Untraceable claims are dropped (the fact checker, run on each finding and on the final answer).
3. The user's horizon sets the weights: short leans on technical, long on value.
4. Otherwise show both sides: no horizon given, or the weighted vote is too close to call.

## Status

| Part | Location | State |
|---|---|---|
| Lead analyst | `agents/lead-analyst/` | LangGraph supervisor graph. With an OpenAI key, an LLM picks the specialists and tickers and words the final answer; without one, or if a call fails, keyword routing and a plain joined draft run instead. |
| Conflict rules | `agents/conflict-rules/` | Rules 1, 3 and 4, no LLM. |
| Fact checker | `agents/fact-checker/` | Pure Python, run-scoped. See its README for the log contract and matching rules. |
| Market briefer | `agents/market-briefer/` | Market, portfolio and per-ticker briefings through `brief()`. Runs on `data/mock/`. |
| Technical analyst | `agents/technical/` | Trend, momentum and mean-reversion signals plus double top/bottom and support/resistance detection on live prices. Wired into the lead graph. |
| Value analyst | `agents/value/` | P/E against the company's own history and a peer median, plus margins, returns, leverage, growth and price multiples (EV/EBITDA, P/FCF, P/S) from Mosaic's valuation engine, on SEC annual financials and yfinance prices. Peers come from the hand-written `data/peer_groups.json`. Wired into the lead graph. |
| Risk manager | `agents/risk/` | Stub with fixed mock numbers. |
| Data layer | `datalayer/` | `get_prices`, `get_earnings_dates` (yfinance), `get_filings`, `get_financials`, `get_fundamentals` (EDGAR), `get_rates` (FRED), `get_factors` (Ken French), `import_holdings`, `get_holdings`. Cached in `data/cache/`, every call logged. |
| Evaluation | `evaluation/queries/questions_draft.csv` | Draft of 60 questions, 10 of them deliberate conflicts. |

## Built on Mosaic

This project builds on [Mosaic](https://github.com/jaigt/mosaic), Jai's earlier SEC-filings research agent. Two files are copied from it unchanged into `mosaic/`: the deterministic valuation engine (`engine.py`) and the XBRL tag taxonomy (`taxonomy.py`), with Mosaic's own engine tests in `tests/test_mosaic_engine.py`. The value analyst computes its ratios and multiples through that engine, and `datalayer/fundamentals.py` uses the taxonomy to pull the wider set of line items the engine needs. Everything else here (the agent graph, conflict rules, fact checker, data layer, tool log, technical and briefing agents, evaluation) is new.

## Setup

```
pip install -r requirements.txt
cp .env.example .env        # set OPENAI_API_KEY, FRED_API_KEY and SEC_USER_AGENT (your name and email)
python db/init_db.py        # creates the SQLite database at DB_PATH
```

## API keys

Keys are read from environment variables only. Locally they live in `.env`, which is git-ignored; `.env.example` lists the names with placeholders. Never put a key in code, a test, a notebook or a commit.

| Variable | Used for | Needed |
|---|---|---|
| `OPENAI_API_KEY` | LLM routing and answer wording (`common/llm.py`) | Optional. Without it the graph runs on keyword routing and a plain draft. Use the class-provided key. |
| `OPENAI_MODEL` | Which OpenAI model to call | Optional, defaults to `gpt-5.4-mini`. |
| `FRED_API_KEY` | Interest rates | For `get_rates`. |
| `SEC_USER_AGENT` | EDGAR requests (the SEC requires a name and email) | For any SEC data. |

Every agent that needs an LLM calls `common.llm` rather than creating its own client. The LLM plans and explains; Python computes every number, and the LLM's wording goes through the fact checker.

When deployed (for example on GCP Cloud Run), the same variables come from the platform's secret store (GCP Secret Manager) instead of `.env`. The code does not change.

## Run

```
python ask.py "Is Costco cheap?"                              # full graph on live data: plan, log, findings, resolution, answer
python ask.py --no-llm "Is COST cheap?"                       # live data, but never calls OpenAI
python ask.py --mock "Is AAPL cheap, and how is the trend?"   # stub specialists, no network and no OpenAI call
python demo.py                                                # briefer -> draft -> fact checker on mock data, no keys needed
python data_check.py                                          # checks each live data source is reachable
python -m pytest
```

## Layout

```
agents/        lead-analyst, conflict-rules, fact-checker, market-briefer, technical, value, risk
mosaic/        valuation engine and XBRL tag taxonomy, copied unchanged from Mosaic
common/        Request/Finding contract, SqliteToolLog, llm (shared OpenAI client)
datalayer/     prices, earnings, edgar, rates, factors, holdings
db/            schema.sql, init_db.py
data/          mock/ fixtures, sample_holdings.csv, peer_groups.json
evaluation/    queries/, conflicts/
tests/
```
