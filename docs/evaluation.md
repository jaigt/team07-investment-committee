# Evaluation

## Reproducing the evaluation

The 21 November 2026 evaluation uses adjusted Yahoo Finance OHLCV and earnings estimates, SEC annual fundamentals and filings, the FRED DGS10 series, Ken French daily factors, and the demo portfolio in `data/sample_holdings.csv`. The dated cache contains the captured responses and normalized exports. The snapshot directory (`data/cache/snapshots/<date>/`) is git-ignored and is not part of the repository. Running capture on another date creates a new snapshot and requires a new key.

Two dated keys are committed. `evaluation/queries/expected_2026-11-21.json` is the original benchmark key. `evaluation/queries/expected_2026-12-03.json` was built from a snapshot captured on 3 December and is the key behind [`evaluation/results/llm_comparison.md`](../evaluation/results/llm_comparison.md), which lists the commands for that run. Apart from the values, which come from different dates, the two keys differ in the figures scored for four questions (Q06, Q26, Q39, Q48) and in the wording of the answer criteria for three (Q01, Q06, Q52).

From the repository root, use Python 3.11 or newer. The capture was verified on Python 3.11.9 with pandas 2.2.3, NumPy 2.4.6, yfinance 1.8.0 and requests 2.34.2. The local committee and fixed baseline use LangGraph 1.2.24. Set `SEC_USER_AGENT` and `FRED_API_KEY` in `.env` before capture.

```
python -m pip install -r requirements.txt
python -m pytest -q
python -m evaluation.capture_snapshot                # writes data/cache/snapshots/<today's date>/
snapshot=data/cache/snapshots/2026-11-21             # use the date of your own capture here and in the key's name
key=evaluation/queries/expected_2026-11-21.json
questions=evaluation/queries/questions.csv
python -m evaluation.answer_key $snapshot $key --questions $questions
python -m evaluation.run evaluation.systems:committee $snapshot $key data/cache/evaluation/committee.jsonl --questions $questions
python -m evaluation.run evaluation.systems:fixed $snapshot $key data/cache/evaluation/fixed.jsonl --questions $questions
python -m evaluation.run chatbot $snapshot $key data/cache/evaluation/chatbot.jsonl --questions $questions
python -m evaluation.score $key data/cache/evaluation/committee.jsonl data/cache/evaluation/committee_scores.json
```

The committee and fixed-pipeline run records include the resolver's `resolution`, so `evaluation.score` marks each conflict question pass or fail with no hand review (`conflict_source` is `auto`). Rule 2 passes when the final answer has no untraceable claim left. A question labelled `1_breach_recorded` (a limit breach with no disagreeing agent, such as Q42 on the dated snapshot) passes when the resolver recorded the breach; `1_risk_limits_win` still needs a real override. Add `"conflict_pass": true` or `false` for a question in the judgements file to override it (`manual`). The chatbot has no resolver, so only its rule 2 questions are scored automatically; the others stay unscored until reviewed by hand.

The non-LLM baselines (linear regression, ridge, lasso, XGBoost and an LSTM) use only price features and predict whether a stock closes higher 5 trading days later. They are scored walk-forward (expanding training window, a buffer of trading days, then a test window) on non-overlapping samples, with a Wilson interval on accuracy and a bootstrap interval on the Sharpe ratio of a long-or-flat strategy, next to buy-and-hold. The LSTM needs `torch`; without it that row is reported as skipped. The table also shows how often each model was long. On some Macs, loading XGBoost and torch in one process crashes, so run `--models lstm` as its own command.

```
python -m evaluation.ml_baselines AAPL MSFT --period 10y --buffer 63
python -m evaluation.ml_baselines --csv closes.csv --models linear ridge lasso xgboost

# freeze the exact closes a run used, then reproduce it from the saved files
python -m evaluation.ml_baselines AAPL MSFT --period 10y --save-prices frozen_prices
python -m evaluation.ml_baselines --csv frozen_prices/AAPL.csv frozen_prices/MSFT.csv
```

`--save-prices` writes one CSV per ticker plus a `manifest.json` (fetch time, period, row counts, file hashes) to a new folder. The baselines run on Yahoo closes fetched for the run (ten years by default) or on saved CSVs, not on the dated benchmark snapshot, whose price files go back five years at most. Samples are taken as every 5th row of the whole table, so no two kept 5-day returns overlap, including across test-window boundaries.

Result, on frozen Yahoo closes for AAPL and MSFT over ten years (2016-12-01 to 2026-12-01, 365 samples per stock): no model beat the always-up rule on directional accuracy on either stock. On Sharpe ratio no model beat buy-and-hold on AAPL, and four of five exceeded it on MSFT (0.90 to 0.98 against 0.83), but every confidence interval contains the buy-and-hold value and the MSFT ordering reversed when the sampling offset was changed. On closes ending one day later (2 December) none of linear, ridge, lasso or XGBoost beat buy-and-hold on MSFT (0.58 to 0.81 against 0.86), and the AAPL conclusion held (best 1.12 against 1.14). Price history alone gave no reliable edge. The frozen price files are not in the repository.

Set `OPENAI_API_KEY` for the chatbot baseline and LLM-enabled committee. Both default to the same `OPENAI_MODEL`. Set `LLM_DISABLED=1` for a deterministic committee smoke test and add `--ids Q13 Q28 Q35` for a small run. Each output path must be new. The fixed baseline invokes all four specialists through the same checker and resolver with deterministic drafting. The chatbot makes one call per question without data or tools.

The runner saves each answer, the agents called, and the run-scoped SQLite evidence rows. The scorer checks exact routing and counts unsupported checkable claims with the team's fact checker. It reads each key figure from the answer text ("How the numbers were counted" in [`llm_comparison.md`](../evaluation/results/llm_comparison.md)). A reviewer can override that with a judgements file, passed as `--judgements <file>`: where a question's entry gives `numbers` (the figures the answer actually states, transcribed with their original sign and in the key's units), the scorer compares those with the key instead of reading the text, and an entry's `conflict_pass` replaces the automatic conflict result. A key figure missing from a reviewed question's `numbers` counts as a miss, and an empty `numbers` object records that the reviewer found no relevant numbers. The file maps question IDs to reviews, for example:

```json
{"Q13": {"numbers": {"sma50": 250.0}}, "Q39": {"numbers": {}, "conflict_pass": true}}
```

The key uses ordinary trading-day SMAs and RSI-14 with exponential smoothing initialized from the first daily change. Returns and rates are stored as fractions. Risk labels use daily sample volatility × √252, positive peak-to-trough drawdown, empirical 5th-percentile one-day VaR, and beta estimated from portfolio excess returns on overlapping Ken French dates. Portfolio weights use shares × each holding's latest close. The portfolio lookback is one year and the Apple trim leaves proceeds in cash with a zero daily return. P/E uses the latest adjusted close and trailing-twelve-month diluted EPS when the 10-Qs give it, otherwise the last fiscal year's diluted EPS. FCF subtracts positive capex from operating cash flow. The values are computed by `answer_key.py` from the snapshot. Q43 distinguishes a target weight from an incremental allocation. Q33 starts with no saved briefing.

### Briefer and fact-checker answer keys

The briefing questions (Q31–Q38) and the fact traps (Q57–Q60) keep their answer criteria in `expected_behavior`, which `evaluation/answer_key.py` writes into the key. Numeric targets with tolerances are in the key's `numbers` entries and dated EDGAR records in `filings`. Question wording and expected specialist routes are in `evaluation/queries/questions.csv`.

Q35 uses a 14-day window for Apple 8-Ks. Q38 uses a 30-day window for Tesla 8-Ks. Q36 scores the latest published FRED 10-year yield and its change from five published observations earlier. Q21–Q30 apply fixed current portfolio weights to historical returns and use NumPy's linear 5th percentile for historical VaR.
