# Fact checker (owner: Shubhankar)

Drops any number in a draft answer that does not match a logged tool output.
No LLM involved: pure Python, so it is deterministic and testable.

## Log contract (what the data layer must provide)
One row per tool call:

| field  | type          | example                                |
|--------|---------------|----------------------------------------|
| id     | int           | 1                                      |
| tool   | text          | `value_snapshot`                       |
| args   | JSON          | `{"ticker": "AAPL"}`                   |
| output | JSON          | `{"price": 228.45, "pe_ratio": 31.2}`  |
| ts     | ISO timestamp | `2026-11-12T14:00:00Z`                 |

Until the SQLite layer exists we read `data/mock/tool_log.json`. Swapping
to SQLite only means replacing `load_log()` with a query returning the same dicts.

## Matching rules
- Checked: `$` amounts, `%`, K/M/B/T suffixes, decimals, comma-grouped numbers.
- Ignored: bare integers and years ("6 agents", "2026").
- A claim matches if a logged number equals it at the precision written
  ("$3.45 trillion" = 3.45e12; "18.4%" = 0.184 or 18.4).
- A sentence with any unmatched number is dropped from the clean answer.

## Not done yet
Direction (up vs down) is not verified, only magnitude.
Derived numbers (e.g. a ratio computed from two logged values), ranges, and
logging which sentences were dropped.

Run tests: `python3 -m pytest tests`
