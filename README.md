# team07-investment-committee

A multi-agent AI investment committee. A lead analyst routes each question to specialist agents, resolves their disagreements with fixed rules, and passes the answer through a fact checker that drops any number not found in the run's tool log.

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

## Status

| Part | Location | State |
|---|---|---|
| Lead analyst | `agents/lead-analyst/` | LangGraph supervisor graph. With an OpenAI key, an LLM picks the specialists and tickers and words the final answer; without one, or if a call fails, keyword routing and a plain joined draft run instead. Each answer records who owns what (`ownership.py`): numbers and the stance always come from the Python specialists and the conflict rules, and the LLM only words the answer; if the fact checker removes at least as many sentences from its draft as it keeps, the plain draft is used. The LLM also gives its own read of the findings (stance, low/medium/high confidence, a one-line reason), recorded as a second opinion and never acted on. Beside it the answer reports statistical ranges read from the tool log: the typical one-month move and the one-day value at risk. |
| Conflict rules | `agents/conflict-rules/` | Rules 1, 3 and 4, no LLM. The horizon is read from the question (`infer_horizon`). The vote includes a statistical check, with no setting to turn it off: it halves an agent's weight at a horizon where its calls failed the test: the technical analyst against `evaluation/results/signal_check.json` (1, 3 and 12 months), the value analyst against `evaluation/results/value_check.json` (12 months, at the medium and long horizons only; because that test has little power, value is cut only on evidence against its call, and the committed result is inconclusive, so value keeps its weight). Risk is a limit check, not a forecast, so it has no test and keeps its weight. When rule 4 applies, the answer shows both sides and reports which way the confidence-weighted vote leans ("on balance", never a verdict). |
| Fact checker | `agents/fact-checker/` | Pure Python, run-scoped. See its README for the log contract and matching rules. |
| Guardrails | `common/guards/`, `evaluation/red_team.py` | Input guard (injection, trade requests, personal data), output guard (advice, buy/sell verdicts, predictions, figures credited to analysts or company plans, direction words and tickers checked against the tool log), rate limits, tool-call budget, audit trail, and a pass^k red-team set. See [docs/safety.md](docs/safety.md). |
| Market briefer | `agents/market-briefer/` | Market, portfolio and per-ticker briefings through `brief()`, plus "what has changed since I last looked". Reads live prices, rates, 8-Ks, Form 4s and earnings dates with `BRIEFER_DATA=live` (what `ask.py`, the API and the evaluation set); the default `mock` reads `data/mock/`. Reads the time window, filing forms and series from the question. |
| Technical analyst | `agents/technical/` | A momentum sub-analyst and a mean-reversion sub-analyst (3-day, 5-day and 1-month reversals), defined once in `strategy/signals.py`, plus double top/bottom and support/resistance detection on live prices. The stance rests on momentum alone: the horizon weights in `data/strategy_weights.json` are used only where the walk-forward fit passed its adoption rule, and none did. Also reports the 1-year return next to SPY's, the cap segment and the liquidity percentile within `data/universe.json`. Wired into the lead graph. |
| Value analyst | `agents/value/` | P/E (on trailing-twelve-month EPS when the 10-Qs give it) against the company's own history and a peer median, plus margins, returns, leverage, growth and price multiples (EV/EBITDA, P/FCF, P/S) from Mosaic's valuation engine, on SEC financials and yfinance prices. Banks and other financials get price-to-book and return on equity instead of the cash-flow and EV items; foreign filers (20-F / 40-F) get no price-based multiples; funds get no valuation. Peers come from the hand-written `data/peer_groups.json`. Wired into the lead graph. |
| Risk manager | `agents/risk/` | Portfolio value, position weights, concentration (HHI), annualized volatility, maximum drawdown, historical 95% one-day Value at Risk, portfolio beta on the Ken French market factor when the question asks for it, the holdings' return next to SPY's over the same dates, on a what-if purchase of any one stock (shares, dollars or a percent of the portfolio) the new weight and the estimated trading cost (`common/costs.py`, 10 bps when liquidity is unknown), and, when asked about the efficient frontier or optimising, the long-only frontier of the stocks held (`agents/risk/frontier.py`: today's mix, lowest-risk mix, best return per unit of risk). Uses saved holdings and live adjusted prices. The `--mock` path uses fixed numbers. |
| Data layer | `datalayer/` | `get_prices`, `get_earnings_dates` (yfinance), `get_filings`, `get_financials`, `get_fundamentals` (EDGAR), `get_rates` (FRED), `get_factors` (Ken French), `import_holdings`, `get_holdings`. Cached in `data/cache/`, every call logged. |
| Evaluation | `evaluation/` | 60 questions (10 deliberate conflicts) with a dated answer key, a runner and a scorer. Baselines: one no-data chatbot call, and a fixed pipeline that runs every specialist. The scorer checks routing, numbers, untraceable claims and conflict handling; conflict handling is scored from the resolver's own decision (`resolution` in each run record) unless a reviewer's judgement overrides it. |
| Strategy and backtest | `strategy/`, `evaluation/strategy_backtest.py`, `evaluation/horizon_weights.py` | A long-only backtest of the analyst's momentum and reversal scores on 48 US stocks in large, mid and small cap segments, rebalanced weekly, monthly or quarterly, with costs by liquidity tier and every Sharpe ratio given with a 95% block-bootstrap interval against SPY and the equal-weight universe. Horizon weights are fitted by walk-forward regression with an embargo at least as long as the forward window, Newey-West errors, and ADF and VIF checks. Results are in `evaluation/results/strategy_backtest.md` and `horizon_weights.md`: over 2017 to 2026 no strategy beat either benchmark with an interval clear of zero, and no horizon's fitted weights were adopted. The universe was picked by 2026 market caps, which is survivorship and look-ahead bias. |

## Built on Mosaic

This project builds on [Mosaic](https://github.com/jaigt/mosaic), Jai's earlier SEC-filings research agent. Two files are copied from it unchanged: the deterministic valuation engine (`agents/value/mosaic_engine.py`) and the XBRL tag taxonomy (`datalayer/taxonomy.py`), with Mosaic's own engine tests in `tests/test_mosaic_engine.py`. The value analyst computes its ratios and multiples through that engine, and `datalayer/fundamentals.py` uses the taxonomy to pull the wider set of line items the engine needs. Everything else here (the agent graph, conflict rules, fact checker, data layer, tool log, technical and briefing agents, evaluation) is new.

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
python data_check.py                                          # checks each live data source is reachable
python -m pytest
```

For the chat UI, the same graph runs behind HTTP. Endpoints, the response shape and what is not built yet are in [docs/api.md](docs/api.md).

```
uvicorn --factory api:create_app --reload                    # POST /ask and GET /health on localhost:8000
COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload   # stub specialists, no network or keys
```

## Layout

```
agents/        lead-analyst, conflict-rules, fact-checker, market-briefer, technical, value, risk
strategy/      signals, universe, liquidity, backtest and horizon-weight fit
common/        Request/Finding contract, SqliteToolLog, llm (shared OpenAI client), trading cost assumptions
datalayer/     prices, earnings, edgar, fundamentals, taxonomy (from Mosaic), rates, factors, holdings, broker, wrds_extract
db/            schema.sql, init_db.py
data/          mock/ fixtures, sample_holdings.csv, peer_groups.json, universe.json, strategy_weights.json
evaluation/    queries/ (questions and answer key), runner, scorer, baselines, backtests, results/
scripts/       WRDS extract and cross-checks
frontend/      chat UI over api.py
docs/          api.md, demo-script.md, technical-analyst-accuracy.md
tests/
```

## Reproducing the evaluation

The 21 November 2026 evaluation uses adjusted Yahoo Finance OHLCV and earnings estimates, SEC annual fundamentals and filings, the FRED DGS10 series, Ken French daily factors, and the demo portfolio in `data/sample_holdings.csv`. The dated cache contains the captured responses and normalized exports. Keep that directory with the evaluation handoff to reproduce the committed key. Running capture on another date creates a new snapshot and requires a new key.

From the repository root, use Python 3.11 or newer. The capture was verified on Python 3.11.9 with pandas 2.2.3, NumPy 2.4.6, yfinance 1.8.0 and requests 2.34.2. The local committee and fixed baseline use LangGraph 1.2.24. Set `SEC_USER_AGENT` and `FRED_API_KEY` in `.env` before capture.

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
python -m evaluation.capture_snapshot
$snapshot = 'data/cache/snapshots/2026-11-21'
$key = 'evaluation/queries/expected_2026-11-21.json'
$questions = 'evaluation/queries/questions.csv'
python -m evaluation.answer_key $snapshot $key --questions $questions
python -m evaluation.run evaluation.systems:committee $snapshot $key data/cache/evaluation/committee.jsonl --questions $questions
python -m evaluation.run evaluation.systems:fixed $snapshot $key data/cache/evaluation/fixed.jsonl --questions $questions
python -m evaluation.run chatbot $snapshot $key data/cache/evaluation/chatbot.jsonl --questions $questions
python -m evaluation.score $key data/cache/evaluation/committee.jsonl data/cache/evaluation/committee_scores.json --judgements data/cache/evaluation/committee_review.json
```

The committee and fixed-pipeline run records include the resolver's `resolution`, so `evaluation.score` marks each conflict question pass or fail with no hand review (`conflict_source` is `auto`). Rule 2 passes when the final answer has no untraceable claim left. A question labelled `1_breach_recorded` (a limit breach with no disagreeing agent, such as Q42 on the dated snapshot) passes when the resolver recorded the breach; `1_risk_limits_win` still needs a real override. Add `"conflict_pass": true` or `false` for a question in the judgements file to override it (`manual`). The chatbot has no resolver, so its conflict questions stay unscored until reviewed by hand.

The non-LLM baselines (linear regression, ridge, lasso, XGBoost and an LSTM) use only price features and predict whether a stock closes higher 5 trading days later. They are scored walk-forward (expanding training window, a buffer of trading days, then a test window) on non-overlapping samples, with a Wilson interval on accuracy and a bootstrap interval on the Sharpe ratio of a long-or-flat strategy, next to buy-and-hold. The LSTM needs `torch`; without it that row is reported as skipped. The table also shows how often each model was long. On some Macs, loading XGBoost and torch in one process crashes, so run `--models lstm` as its own command.

```
python -m evaluation.ml_baselines AAPL MSFT --period 10y --buffer 63
python -m evaluation.ml_baselines --csv closes.csv --models linear ridge lasso xgboost

# freeze the exact closes a run used, then reproduce it from the saved files
python -m evaluation.ml_baselines AAPL MSFT --period 10y --save-prices frozen_prices
python -m evaluation.ml_baselines --csv frozen_prices/AAPL.csv frozen_prices/MSFT.csv
```

`--save-prices` writes one CSV per ticker plus a `manifest.json` (fetch time, period, row counts, file hashes) to a new folder. The baselines run on saved Yahoo closes rather than the dated benchmark snapshot, because the snapshot holds only about two years of prices, fewer than the 504-day minimum training window plus the buffer and a test window need. Samples are taken as every 5th row of the whole table, so no two kept 5-day returns overlap, including across test-window boundaries.

Set `OPENAI_API_KEY` for the chatbot baseline and LLM-enabled committee. Both default to the same `OPENAI_MODEL`. Set `LLM_DISABLED=1` for a deterministic committee smoke test and add `--ids Q13 Q28 Q35` for a small run. Each output path must be new. The fixed baseline invokes all four specialists through the same checker and resolver with deterministic drafting. The chatbot makes one call per question without data or tools.

The runner saves each answer, the agents called, and the run-scoped SQLite evidence rows. The scorer checks exact routing and counts unsupported checkable claims with the team's fact checker. For prose answers, reviewers transcribe the numbers actually stated, with their original sign and the units defined by the key, and record whether the conflict behaviour met the rubric. Missing metrics in a reviewed answer count as misses. Unreviewed rows remain pending. An empty `numbers` object records that a reviewer found no relevant numbers. The file maps question IDs to reviews, for example:

```json
{"Q13": {"numbers": {"sma50": 250.0}}, "Q39": {"numbers": {}, "conflict_pass": true}}
```

The key uses ordinary trading-day SMAs and RSI-14 with exponential smoothing initialized from the first daily change. Returns and rates are stored as fractions. Risk labels use daily sample volatility × √252, positive peak-to-trough drawdown, empirical 5th-percentile one-day VaR, and beta estimated from portfolio excess returns on overlapping Ken French dates. Portfolio weights use shares × each holding's latest close. The portfolio lookback is one year and the Apple trim leaves proceeds in cash with a zero daily return. P/E uses the latest adjusted close and trailing-twelve-month diluted EPS when the 10-Qs give it, otherwise the last fiscal year's diluted EPS. FCF subtracts positive capex from operating cash flow. The label definitions were reviewed against the questions on 3 Dec; the values are computed by `answer_key.py` from the snapshot and were not recomputed by hand. Q43 distinguishes a target weight from an incremental allocation. Q33 starts with no saved briefing.

### Briefer and fact-checker answer keys

Use the existing question IDs Q31–Q38 and Q57–Q60. Put reusable answer criteria in `expected_behavior` in `evaluation/answer_key.py` and regenerate `evaluation/queries/expected_2026-11-21.json` from the frozen snapshot using the command above. Keep question wording and expected specialist routes in `evaluation/queries/questions.csv`. Use the JSON key's `numbers` entries for numeric targets with tolerances and `filings` for dated EDGAR records. Include live-run observations and example tool traces in the PR description for review.

Q35 uses a 14-day window for Apple 8-Ks. Q38 uses a 30-day window for Tesla 8-Ks. Q36 scores the latest published FRED 10-year yield and its change from five published observations earlier. Q21–Q30 apply fixed current portfolio weights to historical returns and use NumPy's linear 5th percentile for historical VaR.

### Apple filing check

Apple's 26 September 2026 fiscal year matched the cached EDGAR output for all eight fields below. Capex is normalized to a positive cash outflow. [Apple FY2026 Form 10-K, pages 32–36](https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/aapl-20260926.htm)

| Field | Both sources, USD millions except EPS |
| --- | ---: |
| Net sales | 478,834 |
| Net income | 132,175 |
| Operating income | 158,063 |
| Operating cash flow | 145,097 |
| Capex | 9,041 |
| Total assets | 404,548 |
| Shareholders' equity | 112,093 |
| Diluted EPS | 8.98 |

### WRDS extract and validation

Use a WRDS account with access to CRSP and Compustat. Set `WRDS_USERNAME` in your local `.env` and use your normal WRDS sign-in. Run the Apple extract and cross-check first, then run the full extract and repeat the check.

```powershell
python -m pip install -r requirements-wrds.txt
python scripts/fetch_wrds_extract.py --tickers AAPL --start 2021-01-01 --end 2026-11-30 --with-secd
python scripts/check_wrds_aapl.py data/cache/snapshots/2026-11-21
python scripts/fetch_wrds_extract.py --start 2021-01-01 --end 2026-11-30 --with-secd
python scripts/check_wrds_overlap.py --output data/wrds/overlap_reproduced.csv
```

The extractor reads daily returns, volume and market cap from `crspq.dsf_v2` (`crsp.dsf_v2` ended on 31 December 2025), quarterly fundamentals from `comp.fundq` and annual ones from `comp.funda`. The window comes from `--start`/`--end` and is recorded in `data/wrds/manifest.json`; nothing downstream reads today's date. With `--with-secd`, `comp.secd` prices from the last CRSP day onward are saved separately in `prices_comp_secd.csv` (the file also holds adjusted open, high and low) and never mixed into the returns file; `get_wrds_prices` chains them onto the CRSP close through the shared last CRSP day, so the series runs to the end of the extract with no jump, and its frame has Open, High and Low (empty if the extract predates those columns). Re-run the extractor to get the new columns. Each fundamentals row has an `available_date`: Compustat's report date (`rdq`) where it has one, otherwise the period end plus 60 days for quarters or 90 days for annual figures, and the loaders take `as_of=` so a backtest sees only what had been reported. The default tickers are the evaluation list plus `data/universe.json`. Ticker and Compustat links are read from `crspq` too, falling back to the annual `crsp` library with a warning if the account cannot read them there. `python scripts/wrds_columns.py` prints which of the columns the extractor expects each table has; run it first.

WRDS is the validation and backtest source, and an optional price source for answers: the UI's **Data sources** panel logs in with your own WRDS account (held in memory only), refreshes the extract and switches answers between Yahoo and the extract (`docs/api.md`). Yahoo is the default and what the saved benchmark used; company financials always come from EDGAR. `get_wrds_prices` feeds `--source wrds` in the strategy backtest and the horizon-weights fit. The 2 December 2026 run (`--start 2016-12-01 --end 2026-11-30 --with-secd`, 57 tickers) saved 138,320 CRSP daily rows through 30 September 2026, 2,352 `comp.secd` rows for 1 October to 30 November, 2,713 quarterly and 646 annual Compustat rows. Only `ZZZZ` had no CRSP mapping. Apple's daily returns matched Yahoo within 0.82 basis points over 1,211 days, and its fiscal 2026 Compustat figures matched the eight EDGAR values above. The overlap check paired 2,469 days for each of 56 securities: 51 agreed within 0.006 basis points, and five (TSM, WMT, VFC, GAP, BJRI) had 13 days between them where CRSP and Compustat record a dividend or spin-off differently (largest gap 80 basis points, GAP on 6 April 2021), so the check exits 1. The strategy results on this extract are in `evaluation/results/wrds/` and reach the same conclusions as the Yahoo run; their cap segments are point-in-time from CRSP market cap. The paragraphs below describe the earlier 21 November extract on the old table.

The 21 November 2026 run saved 21,651 CRSP daily rows for 21 tickers and 111 annual Compustat rows for 18 tickers under `data/wrds/`. The available CRSP window ended on 31 December 2025. The extractor skips the Tokyo listing `7203.T`, and CRSP returned no mapping for the intentional negative control `ZZZZ`. QQQ, SPY and VTI had CRSP data but no company fundamentals.

For Apple, the cross-check compared 1,030 overlapping daily total returns through 31 December 2025. The largest CRSP–Yahoo difference was 0.821 basis points. Compustat revenue, net income, diluted EPS, operating cash flow and capex matched the EDGAR values across five fiscal years. The check allows a seven-day gap between Compustat's monthly fiscal date and the exact filing period-end date.

The committed benchmark key uses the original Yahoo Finance and EDGAR snapshot. That extract used annual CRSP through 31 December 2025. Raw WRDS files stay in the local ignored directory. The extract manifest records the available date range and ticker coverage.

A read-only coverage check for the 21 November 2026 benchmark found these common price dates across all 21 mapped securities. The invalid-ticker control `ZZZZ` was excluded.

| WRDS table | Latest shared usable date through the benchmark cutoff | 2026 observations per security |
| --- | --- | --- |
| `crspq.dsf_v2` | 30 September 2026 | 187 daily rows with a price and return |
| `comp.secd` | 20 November 2026 | 224 daily rows with a positive USD close |

The account could query both tables. Access to `crspm.dsf_v2` was denied. Compustat daily prices can cover the November benchmark window.

With the earlier fixed window, the overlap check matched 187 trading intervals for each of the 21 securities from 2 January through 30 September 2026. Sixteen securities passed the total-return comparison with a maximum gap of 0.38347 basis points. AMZN, CROX, NFLX, SHAK and TSLA had no Compustat total-return factor and passed a split-adjusted price-return comparison against CRSP returns excluding distributions, with a maximum gap of 0.00545 basis points. Every comparison was within one basis point. The check now takes its window and expected day count from the manifest and the CRSP rows.

Run the overlap check from the repository root after generating the full WRDS extract. The optional output path must be new.

```powershell
python scripts/check_wrds_overlap.py --output data/wrds/overlap_reproduced.csv
```
