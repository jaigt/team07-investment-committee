# team07-investment-committee

A multi-agent AI investment committee. A lead analyst routes each question to specialist agents, resolves their disagreements with fixed rules, and passes the answer through a fact checker that drops any number not found in the run's tool log.

## Quick start

Python 3.11 or newer. Tested on macOS with Python 3.12.14 and pandas 2.2.3, numpy 2.5.5, scipy 1.18.1, yfinance 1.8.0, requests 2.34.2, python-dotenv 1.2.4, pytest 9.2.0, langgraph 1.2.22, langchain-core 1.8.2, openai 3.56.0, fastapi 0.165.0, pydantic 2.14.3, uvicorn 0.54.0, httpx 0.28.1, scikit-learn 1.9.1, xgboost 3.4.1 and statsmodels 0.15.0.

```
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Without any keys (stub specialists and mock data, no network):

```
python ask.py --mock "Is AAPL cheap, and how is the trend?"   # prints the plan, tool log, findings, resolution and answer
python -m pytest                                              # the test suite
python -m evaluation.red_team                                 # the guardrail red-team set
```

On live data:

```
cp .env.example .env        # Windows: copy. Then set SEC_USER_AGENT (your name and email), FRED_API_KEY and OPENAI_API_KEY
python db/init_db.py        # creates the SQLite database at DB_PATH
python data_check.py        # checks each live data source is reachable
python ask.py "Is Costco cheap?"                # full graph: plan, log, findings, resolution, answer
python ask.py --no-llm "Is COST cheap?"         # the same on live data, but never calls OpenAI
```

The chat UI runs the same graph behind HTTP. Use two terminals, then open http://localhost:5173:

```
uvicorn --factory api:create_app --reload            # the API on localhost:8000; put COMMITTEE_MOCK=1 in front for mock data and no keys
python3 -m http.server 5173 --directory frontend     # the page
```

On a live server the `demo` portfolio has to be imported once:

```
python -c "from datalayer.holdings import import_holdings; import_holdings('data/sample_holdings.csv', 'demo')"
```

Endpoints, the response shape and the known limitations are in [docs/api.md](docs/api.md); the UI is described in [frontend/README.md](frontend/README.md).

## API keys

Keys are read from environment variables only. Locally they live in `.env`, which is git-ignored; `.env.example` lists the names with placeholders. Never put a key in code, a test, a notebook or a commit.

| Variable | Used for | Needed |
|---|---|---|
| `OPENAI_API_KEY` | LLM routing and answer wording (`common/llm.py`) | Optional. Without it the graph runs on keyword routing and a plain draft. |
| `OPENAI_MODEL` | Which OpenAI model to call | Optional, defaults to `gpt-5.4-mini`. |
| `FRED_API_KEY` | Interest rates | For `get_rates`. |
| `SEC_USER_AGENT` | EDGAR requests (the SEC requires a name and email) | For any SEC data. |

`.env.example` lists the optional settings as well, and [docs/safety.md](docs/safety.md) describes the safety ones.

Every agent that needs an LLM calls `common.llm` rather than creating its own client. The LLM plans and explains; Python computes every number, and the LLM's wording goes through the fact checker.

When deployed (for example on GCP Cloud Run), the same variables come from the platform's secret store (GCP Secret Manager) instead of `.env`. The code does not change.

## How a question flows

```
route -> [chosen specialists, in parallel] -> check_findings -> resolve -> draft + assess -> fact_check -> ownership -> final_guard
```

An input guard runs before `route` and an output guard (`final_guard`) after the fact checker; see [docs/safety.md](docs/safety.md).

Every specialist is a callable `(Request, log) -> Finding` (`common/contract.py`). It computes its numbers in Python, records them in the SQLite `tool_log`, and returns the log row ids as evidence. Conflict rules, in order:

1. Risk limits win: a finding with `risk_flags` stands against any disagreeing agent. The risk manager raises the flag only for a breach in the stock asked about or traded (a question about the whole portfolio counts every breach); an existing breach in another holding is reported but raises no objection.
2. Untraceable claims are dropped (the fact checker, run on each finding and on the final answer).
3. The user's horizon sets the weights: short leans on technical, long on value.
4. Otherwise show both sides: no horizon given, or the weighted vote is too close to call.

## Components

These are the parts that run when a question is answered.

| Part | Location | What it does |
|---|---|---|
| Lead analyst | `agents/lead-analyst/` | LangGraph supervisor graph. With an OpenAI key, an LLM picks the specialists and tickers and words the final answer; without one, or if a call fails, keyword routing and a plain joined draft run instead. Each answer records who owns what (`ownership.py`): numbers and the stance always come from the Python specialists and the conflict rules, and the LLM only words the answer; if the fact checker removes at least as many sentences from its draft as it keeps, the plain draft is used. The LLM also gives its own read of the findings (stance, low/medium/high confidence, a one-line reason), recorded as a second opinion and never acted on. Beside it the answer reports statistical ranges read from the tool log: the typical one-month move and the one-day value at risk. |
| Conflict rules | `agents/conflict-rules/` | Rules 1, 3 and 4, no LLM. The horizon is read from the question (`infer_horizon`). The vote includes a statistical check, with no setting to turn it off: it halves an agent's weight at a horizon where its calls failed the test: the technical analyst against `evaluation/results/signal_check.json` (1, 3 and 12 months), the value analyst against `evaluation/results/value_check.json` (12 months, at the medium and long horizons only; because that test has little power, value is cut only on evidence against its call, and the committed result is inconclusive, so value keeps its weight). Risk is a limit check, not a forecast, so it has no test and keeps its weight. When rule 4 applies, the answer shows both sides and reports which way the confidence-weighted vote leans ("on balance", never a verdict). |
| Fact checker | `agents/fact-checker/` | Pure Python, run-scoped. See its README for the log contract and matching rules. |
| Guardrails | `common/guards/`, `evaluation/red_team.py` | Input guard (injection, trade requests, personal data), output guard (advice, buy/sell verdicts, predictions, figures credited to analysts or company plans, direction words and tickers checked against the tool log), rate limits, tool-call budget, audit trail, and a pass^k red-team set. See [docs/safety.md](docs/safety.md). |
| Market briefer | `agents/market-briefer/` | Market, portfolio and per-ticker briefings through `brief()`, plus "what has changed since I last looked". Reads live prices, rates, 8-Ks, Form 4s and earnings dates with `BRIEFER_DATA=live` (what `ask.py`, the API and the evaluation set); the default `mock` reads `data/mock/`. Reads the time window, filing forms and series from the question. |
| Technical analyst | `agents/technical/` | A momentum sub-analyst and a mean-reversion sub-analyst (3-day, 5-day and 1-month reversals), defined once in `strategy/signals.py`, plus double top/bottom and support/resistance detection on live prices. The stance rests on momentum alone: the horizon weights in `data/strategy_weights.json` are used only where the walk-forward fit passed its adoption rule, and none did. Also reports the 1-year return next to SPY's, the cap segment and the liquidity percentile within `data/universe.json`. |
| Value analyst | `agents/value/` | P/E (on trailing-twelve-month EPS when the 10-Qs give it) against the company's own history and a peer median, plus margins, returns, leverage, growth and price multiples (EV/EBITDA, P/FCF, P/S) from Mosaic's valuation engine, on SEC financials and yfinance prices. Banks and other financials get price-to-book and return on equity instead of the cash-flow and EV items; foreign filers (20-F / 40-F) get no price-based multiples; funds get no valuation. Peers come from the hand-written `data/peer_groups.json`. |
| Risk manager | `agents/risk/` | Portfolio value, position weights, concentration (HHI), annualized volatility, maximum drawdown, historical 95% one-day Value at Risk, portfolio beta on the Ken French market factor when the question asks for it, the holdings' return next to SPY's over the same dates, on a what-if purchase of any one stock (shares, dollars or a percent of the portfolio) the new weight and the estimated trading cost (`common/costs.py`, 10 bps when liquidity is unknown), and, when asked about the efficient frontier or optimising, the long-only frontier of the stocks held (`agents/risk/frontier.py`: today's mix, lowest-risk mix, best return per unit of risk). Uses saved holdings and live adjusted prices. The `--mock` path uses fixed numbers. |
| Data layer | `datalayer/` | `get_prices`, `get_earnings_dates` (yfinance), `get_filings`, `get_financials`, `get_fundamentals` (EDGAR), `get_rates` (FRED), `get_factors` (Ken French), `import_holdings`, `get_holdings`. Cached in `data/cache/`, every call logged. |

## Evaluation and supporting analysis

None of this runs when a question is answered. Each row says what the committee reads from it, if anything.

| Part | Location | What it is | What the committee reads from it |
|---|---|---|---|
| Benchmark | `evaluation/queries/`, `evaluation/` (`capture_snapshot`, `answer_key`, `run`, `score`, `compare`) | 60 questions (10 deliberate conflicts) with a dated answer key, a runner and a scorer. Baselines: one no-data chatbot call, and a fixed pipeline that runs every specialist. The scorer checks routing, numbers, untraceable claims and conflict handling; conflict handling is scored from the resolver's own decision (`resolution` in each run record) unless a reviewer's judgement overrides it. Results on the real LLM: [llm_comparison.md](evaluation/results/llm_comparison.md). How to rerun: [docs/evaluation.md](docs/evaluation.md). | Nothing. |
| Checks on the analysts' calls | `evaluation/signal_check.py`, `evaluation/value_check.py` | Replays the technical analyst's stance and the value analyst's cheap-or-expensive call on past data with no look-ahead, and compares each with what the stock did next. | The conflict vote reads `evaluation/results/signal_check.json` and `value_check.json` (see Conflict rules above). |
| Technical analyst studies | `evaluation/pattern_*.py`, `range_coverage.py`, `signal_components.py`, `end_to_end.py` | How far the pattern recognition, the trend call and the risk figures can be trusted, written up in [docs/technical-analyst-accuracy.md](docs/technical-analyst-accuracy.md). | Nothing at run time. They are why chart patterns are described but carry no weight in the stance. |
| Horizon-weight fit | `strategy/horizon.py`, `evaluation/horizon_weights.py` | Momentum and reversal weights per horizon, fitted by walk-forward regression with an embargo at least as long as the forward window, Newey-West errors, and ADF and VIF checks. Results: [horizon_weights.md](evaluation/results/horizon_weights.md). | `data/strategy_weights.json`, loaded by the technical analyst. No horizon's fitted weights were adopted. |
| Strategy backtest | `strategy/backtest.py`, `strategy/walkforward.py`, `evaluation/strategy_backtest.py` | A long-only backtest of the analyst's momentum and reversal scores on 48 US stocks in large, mid and small cap segments, rebalanced weekly, monthly or quarterly, with costs by liquidity tier and every Sharpe ratio given with a 95% block-bootstrap interval against SPY and the equal-weight universe. Over 2017 to 2026 no strategy beat either benchmark with an interval clear of zero ([strategy_backtest.md](evaluation/results/strategy_backtest.md)). The universe was picked by 2026 market caps, which is survivorship and look-ahead bias. | Nothing. |
| Non-LLM baselines | `evaluation/ml_baselines.py` | Linear regression, ridge, lasso, XGBoost and an LSTM on price features, scored walk-forward; method and result in [docs/evaluation.md](docs/evaluation.md). | Nothing. |
| Data validation | `scripts/` | EDGAR against Apple's 10-K, and the WRDS extract (CRSP, Compustat) against Yahoo: [docs/data-validation.md](docs/data-validation.md). The backtest and the horizon fit were also run on the WRDS extract, with the same conclusions ([evaluation/results/wrds/](evaluation/results/wrds/)). | Nothing, unless the price source is switched to WRDS (`docs/api.md`). |

## Query set and data

- Query set: [evaluation/queries/questions.csv](evaluation/queries/questions.csv), 60 questions with the specialists each should reach and, for the conflict questions, the rule that should decide.
- Expected answers: [evaluation/queries/expected_2026-12-03.json](evaluation/queries/expected_2026-12-03.json) (the key behind the LLM comparison) and the earlier `expected_2026-11-21.json`; [docs/evaluation.md](docs/evaluation.md) says how they differ. The red-team cases with their expected outcomes are in [evaluation/red_team_cases.json](evaluation/red_team_cases.json).
- Data sample: `data/sample_holdings.csv` (the demo portfolio) and `data/mock/` (the fixtures behind `--mock`).
- Fetching data: live prices, filings, rates and factors are fetched when a question needs them and cached in the git-ignored `data/cache/`. `python -m evaluation.capture_snapshot` freezes a dated benchmark snapshot, and `scripts/fetch_wrds_extract.py` pulls the WRDS extract with your own WRDS account. No raw WRDS data is in the repository; the extract stays in the git-ignored `data/wrds/`.

## Built on Mosaic

This project builds on [Mosaic](https://github.com/jaigt/mosaic), Jai's earlier SEC-filings research agent. Two files are copied from it unchanged: the deterministic valuation engine (`agents/value/mosaic_engine.py`) and the XBRL tag taxonomy (`datalayer/taxonomy.py`), with Mosaic's own engine tests in `tests/test_mosaic_engine.py`. The value analyst computes its ratios and multiples through that engine, and `datalayer/fundamentals.py` uses the taxonomy to pull the wider set of line items the engine needs. Everything else here (the agent graph, conflict rules, fact checker, data layer, tool log, technical and briefing agents, evaluation) is new.

## Layout

```
agents/        lead-analyst, conflict-rules, fact-checker, market-briefer, technical, value, risk
strategy/      signals, universe, liquidity, backtest and horizon-weight fit
common/        Request/Finding contract, SqliteToolLog, llm (shared OpenAI client), trading cost assumptions, guards/ (guardrails)
datalayer/     prices, earnings, edgar, fundamentals, taxonomy (from Mosaic), rates, factors, holdings, broker, cache, source, wrds_extract, wrds_session
db/            schema.sql, init_db.py
data/          mock/ fixtures, sample_holdings.csv, peer_groups.json, universe.json, strategy_weights.json
evaluation/    queries/ (questions and answer key), runner, scorer, baselines, backtests, results/
scripts/       WRDS extract and cross-checks
frontend/      chat UI over api.py
docs/          api.md, safety.md, evaluation.md, data-validation.md, technical-analyst-accuracy.md
tests/
```

## More documentation

- [docs/api.md](docs/api.md): the HTTP API.
- [docs/safety.md](docs/safety.md): guardrails and the red-team set.
- [docs/evaluation.md](docs/evaluation.md): the benchmark, answer key, scorer and non-LLM baselines, and how to rerun them.
- [docs/data-validation.md](docs/data-validation.md): EDGAR against Apple's 10-K and the WRDS cross-checks.
- [docs/technical-analyst-accuracy.md](docs/technical-analyst-accuracy.md): how far the technical analyst can be trusted, and the tests behind each claim.
- [frontend/README.md](frontend/README.md): the chat UI.
- [agents/fact-checker/README.md](agents/fact-checker/README.md) and [agents/market-briefer/README.md](agents/market-briefer/README.md): those two agents' interfaces.
