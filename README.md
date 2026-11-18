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
| Lead analyst | `agents/lead-analyst/` | LangGraph supervisor graph. Routing and drafting are deterministic keyword stand-ins for the LLM steps. |
| Conflict rules | `agents/conflict-rules/` | Rules 1, 3 and 4, no LLM. |
| Fact checker | `agents/fact-checker/` | Pure Python, run-scoped. See its README for the log contract and matching rules. |
| Market briefer | `agents/market-briefer/` | Market, portfolio and per-ticker briefings through `brief()`. Runs on `data/mock/`. |
| Technical analyst | `agents/technical/` | Trend, momentum and mean-reversion signals plus double top/bottom and support/resistance detection on live prices. Not yet wired into the lead graph, which still calls a stub. |
| Value analyst | `agents/value/` | P/E against the company's own history and a peer median, plus growth figures, from SEC annual financials and yfinance prices. Peers come from the hand-written `data/peer_groups.json`. Wired into the lead graph. |
| Risk manager | `agents/risk/` | Stub with fixed mock numbers. |
| Data layer | `datalayer/` | `get_prices`, `get_earnings_dates` (yfinance), `get_filings`, `get_financials` (EDGAR), `get_rates` (FRED), `get_factors` (Ken French), `import_holdings`, `get_holdings`. Cached in `data/cache/`, every call logged. |
| Evaluation | `evaluation/queries/questions_draft.csv` | Draft of 60 questions, 10 of them deliberate conflicts. |

## Setup

```
pip install -r requirements.txt
cp .env.example .env        # set FRED_API_KEY and SEC_USER_AGENT (your email)
python db/init_db.py        # creates the SQLite database at DB_PATH
```

## Run

```
python ask.py "Is COST cheap?"                                # full graph on live data: plan, log, findings, resolution, answer
python ask.py --mock "Is AAPL cheap, and how is the trend?"   # same graph with stub specialists, no network
python demo.py                                                # briefer -> draft -> fact checker on mock data, no keys needed
python data_check.py                                          # checks each live data source is reachable
python -m pytest
```

## Layout

```
agents/        lead-analyst, conflict-rules, fact-checker, market-briefer, technical, value, risk
common/        Request/Finding contract, SqliteToolLog
datalayer/     prices, earnings, edgar, rates, factors, holdings
db/            schema.sql, init_db.py
data/          mock/ fixtures, sample_holdings.csv, peer_groups.json
evaluation/    queries/, conflicts/
tests/
```
