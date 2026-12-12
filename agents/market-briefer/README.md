# Market briefer (owner: Shubhankar)

One call for the lead analyst:

```python
from interface import Request, brief          # agents/market-briefer on sys.path
res = brief(Request(question="...", run_id=run_id, tickers=["AAPL"], portfolio=None, horizon="medium"))
res["text"]      # draft answer; every number computed in Python and logged
res["row_ids"]   # ids of the tool_log rows this call wrote
res["kind"]      # "market" | "portfolio" | "ticker"
```

The lead decides which agents run. Inside `brief()` only the request decides the briefing:
portfolio set -> portfolio briefing; else tickers -> one briefing per ticker; else market-wide.
An unknown ticker logs an error row and answers "could not find data" with no numbers.

Always pass `run_id` explicitly (new_run() from `common/sqlite_log.py`, once per user question).
Then send the draft through the fact checker as the last step:

```python
rows = SqliteToolLog().for_run(run_id)
result = factcheck.check(draft, rows, run_id)    # clean_text, dropped_sentences, report()
```

Log rules for every agent: raw floats in real units, returns and ratios as fractions,
dates as ISO strings, derived numbers logged with derived=True. See `agents/fact-checker/README.md`.

Runs on `data/mock/` by default and on the live data layer with `BRIEFER_DATA=live`; both use the same dict shape.

## "What has changed since I last looked?"

A portfolio request whose question asks what changed (`since I last looked`, `what has changed`)
is compared with the last briefing saved for that portfolio in the `briefings` table
(`briefing_store.py`; the `portfolio_brief` output is kept as JSON in `text`). Every portfolio
briefing is saved, so each look becomes "last time". The comparison is logged as a derived
`changes_since` row (value change, price change per holding, new 8-Ks, new earnings dates), and
the sentences use only those numbers.

- No earlier briefing for that portfolio: it says so, gives today's briefing, and saves it.
- Same data date as the last briefing: it says there is nothing newer to compare.

## Live data

`live_market.build_market(tickers, log)` builds the market dict from the data layer (`get_prices`,
`get_rates`, `get_filings`, `get_earnings_dates`); `holdings_from_db(portfolio, log)` reads saved
holdings. `brief()` uses them when `BRIEFER_DATA=live` (`ask.py` sets it unless `--mock`); the default
stays the mock data so tests need no network.

- A ticker whose prices cannot be fetched is left out and named in the answer. Rates, earnings dates
  and filings that cannot be fetched are left out. Nothing is guessed.
- EDGAR gives an 8-K's form and date but no headline, so the answer says "filed an 8-K on <date>".
  By default only 8-Ks from the last 14 days before the data date are listed; a question that names other forms
  (10-K, 10-Q, Form 4, proxy statements) or another period gets those instead.
- The fetch rows the data layer logs are added to the answer's `row_ids`, next to the briefer's own
  rows, and the briefer's rows carry `source="datalayer"`.
- The 10-year yield needs `FRED_API_KEY`; without it the market briefing just leaves the yield out.

