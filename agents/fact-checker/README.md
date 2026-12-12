# Fact checker (owner: Shubhankar)

Drops any number in a draft answer that does not match a logged tool output.
No LLM involved: pure Python, so it is deterministic and testable.

## Log contract (SQLite table `tool_log`, one row per tool call)

| column     | type          | example                                      |
|------------|---------------|----------------------------------------------|
| id         | integer       | 1                                            |
| run_id     | text          | one per user query, e.g. `run-1`             |
| tool       | text          | `get_prices`, `portfolio_brief`              |
| args       | JSON          | `{"ticker": "AAPL"}`                         |
| output     | JSON          | `{"ret_1d": -0.0312}`                        |
| ts         | ISO timestamp | `2026-11-12T14:00:00Z`                       |
| source     | text          | yfinance / EDGAR / FRED / French             |
| as_of_date | ISO date      | date of the underlying data                  |
| status     | text          | `ok` or `error`                              |
| error      | text          | error message when status is `error`         |
| derived    | 0/1           | 1 for numbers computed inside an agent tool  |

Rules for `output`:
- Raw floats in real units: `-0.0312` not `"-3.1%"`; `3450000000000` not `"3.45T"`; SEC values in dollars.
- Returns and ratios as fractions; prices in plain currency units; dates as ISO strings.
- Derived numbers (weights, % changes, risk figures) must be logged too, from the agent tools that compute them.
- Failed pulls are logged with `status = error`.

The checker only trusts rows from the current `run_id` with `status = ok`.
Implementation: `common/sqlite_log.py` (`SqliteToolLog`) and `db/schema.sql`. Read the real table with
`load_log_sqlite(db_path, run_id)`; mock rows are in `data/mock/tool_log.json`.

## Matching rules
- Checked: `$` amounts, `%`, K/M/B/T suffixes, decimals, comma-grouped numbers.
- Ignored: bare integers and years ("6 agents", "2026").
- A claim matches if a logged number equals it at the precision written
  ("$3.45 trillion" = 3.45e12; "18.4%" = 0.184 or 18.4).
- A sentence with any unmatched number is dropped from the clean answer.

## Derived numbers
Off by default. A row with many values makes chance matches easy (an invented
"7.2%" can equal some a/b), so the safe route is: compute the number in an agent
tool and log it with `derived=1`. `check(..., allow_derived=True)` is a fallback:
claims with 3+ significant digits may match a difference, ratio or percent
change of two numbers in the SAME row, and `result.verified[i].match` says which.

## Output
`check()` returns `verified`, `dropped`, `dropped_sentences`, `clean_text`.
`result.report()` prints what was verified (and against which log row) and what was dropped.

## Limits
The fact checker does not verify direction (up vs down), only magnitude. The output guard checks direction words such as
"cheap" or "downtrend" against the logged rows (see `docs/safety.md`). Ranges ("$3 to $4") are not parsed.

Run its tests from the repository root: `python -m pytest tests/test_factcheck.py`
