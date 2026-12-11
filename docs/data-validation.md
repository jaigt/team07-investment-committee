# Data validation

## Apple filing check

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

## WRDS extract and validation

Use a WRDS account with access to CRSP and Compustat. Set `WRDS_USERNAME` in your local `.env` and use your normal WRDS sign-in. Run the Apple extract and cross-check first, then run the full extract and repeat the check. The Apple cross-check compares the extract with a benchmark snapshot, so pass it the folder `python -m evaluation.capture_snapshot` wrote (see [evaluation.md](evaluation.md)). The overlap check's `--output` path is optional and must be new.

```
python -m pip install -r requirements-wrds.txt
python scripts/fetch_wrds_extract.py --tickers AAPL --start 2021-01-01 --end 2026-11-30 --with-secd
python scripts/check_wrds_aapl.py data/cache/snapshots/2026-11-21
python scripts/fetch_wrds_extract.py --start 2021-01-01 --end 2026-11-30 --with-secd
python scripts/check_wrds_overlap.py --output data/wrds/overlap_reproduced.csv
```

The extractor reads daily returns, volume and market cap from `crspq.dsf_v2` (`crsp.dsf_v2` ended on 31 December 2025), quarterly fundamentals from `comp.fundq` and annual ones from `comp.funda`. The window comes from `--start`/`--end` and is recorded in `data/wrds/manifest.json`; nothing downstream reads today's date. With `--with-secd`, `comp.secd` prices from the last CRSP day onward are saved separately in `prices_comp_secd.csv` (the file also holds adjusted open, high and low) and never mixed into the returns file; `get_wrds_prices` chains them onto the CRSP close through the shared last CRSP day, so the series runs to the end of the extract with no jump, and its frame has Open, High and Low (empty if the extract predates those columns). Re-run the extractor to get the new columns. Each fundamentals row has an `available_date`: Compustat's report date (`rdq`) where it has one, otherwise the period end plus 60 days for quarters or 90 days for annual figures, and the loaders take `as_of=` so a backtest sees only what had been reported. The default tickers are the evaluation list plus `data/universe.json`. Ticker and Compustat links are read from `crspq` too, falling back to the annual `crsp` library with a warning if the account cannot read them there. `python scripts/wrds_columns.py` prints which of the columns the extractor expects each table has; run it first.

WRDS is the validation and backtest source, and an optional price source for answers: the UI's **Data sources** panel logs in with your own WRDS account (held in memory only), refreshes the extract and switches answers between Yahoo and the extract (`docs/api.md`). Yahoo is the default and what the saved benchmark used; company financials always come from EDGAR. `get_wrds_prices` feeds `--source wrds` in the strategy backtest and the horizon-weights fit. The 2 December 2026 run (`--start 2016-12-01 --end 2026-11-30 --with-secd`, 57 tickers) saved 138,320 CRSP daily rows through 30 September 2026, 2,352 `comp.secd` rows for 1 October to 30 November, 2,713 quarterly and 646 annual Compustat rows. Only `ZZZZ` had no CRSP mapping. Apple's daily returns matched Yahoo within 0.82 basis points over 1,211 days, and its fiscal 2026 Compustat figures matched the eight EDGAR values above. The overlap check paired 2,469 days for each of 56 securities: 51 agreed within 0.006 basis points, and five (TSM, WMT, VFC, GAP, BJRI) had 13 days between them where CRSP and Compustat record a dividend or spin-off differently (largest gap 80 basis points, GAP on 6 April 2021), so the check exits 1. The strategy results on this extract are in `evaluation/results/wrds/` and reach the same conclusions as the Yahoo run; their cap segments are point-in-time from CRSP market cap.

The extractor skips the Tokyo listing `7203.T`, and `ZZZZ` is an intentional invalid-ticker control. The Apple cross-check allows a seven-day gap between Compustat's monthly fiscal date and the exact filing period-end date. The committed answer keys use the Yahoo Finance and EDGAR snapshots, not WRDS. Raw WRDS files stay in the git-ignored `data/wrds/`.
