# Does the value analyst's cheap-or-expensive call point the right way?

Stocks: 51 with WRDS prices and fundamentals (AA, AAL, AAPL, AMD, AMZN, ANDE, ANF, BA, BJRI, BLMN, CAKE, CAT, CBRL, CLF, COST, CPRI, CROX, DIS, DK, ETSY, GAP, GBX, GOOGL, GT, JBLU, JNJ, JPM, KMT, KO, M, META, MOS, MSFT, NFLX, NVDA, PBF, PEP, PG, PZZA, RH, RIG, SAH, SBH, SHAK, TSLA, UAA, VFC, VIAV, WHR, WMT, XOM). Prices and fundamentals: WRDS extract of 2026-12-02; month-end test dates 2018-04-30 to 2025-09-30 for the 12-month window. The stance rule is the live analyst's: P/E (market value over net income, report dates respected) against its own five fiscal years and against its peers. Forward return is the total return over the next 12 or 36 months.

**How much of the call was replayed.** Of the 4377 stock-months in the 12-month window, 79.8% have a comparison with the stock's own history and only 12.1% have a peer comparison (5 tickers: AAPL, AMZN, GOOGL, META, MSFT); 9.9% have both. Most peer groups have fewer than two members in the extract. So this mainly tests the 'P/E against its own history' half of the call; the peer half and the both-votes-agree case are barely tested.

**Dates dropped.** A test date counts only with at least 3 bullish and 3 bearish stocks; 16 of 106 month-ends fail that (by year: 2016 1, 2017 12, 2018 3). Dropping dates by the call's own spread can tilt the sample, so read the result with that in mind.

| Window | Call | Test dates | Stock-months | Avg forward return | All stocks: avg | Edge | 95% interval | Bullish minus bearish | 95% interval |
|---|---|---:|---:|---:|---:|---:|---|---:|---|
| 12m | bullish | 90 | 1649 | +15.23% | +16.97% | -1.74% | -5.63% to +1.74% | -0.44% | -8.35% to +6.93% |
| 12m | neutral | 90 | 1543 | +18.04% | +16.97% | +1.08% | -3.81% to +5.42% | -0.44% | -8.35% to +6.93% |
| 12m | bearish | 90 | 1185 | +15.67% | +16.97% | -1.30% | -5.39% to +3.04% | -0.44% | -8.35% to +6.93% |
| 36m | bullish | 66 | 1254 | +49.01% | +55.73% | -6.71% | -12.93% to +0.55% | -4.26% | -23.97% to +16.25% |
| 36m | neutral | 66 | 1324 | +58.17% | +55.73% | +2.44% | -7.07% to +11.99% | -4.26% | -23.97% to +16.25% |
| 36m | bearish | 66 | 816 | +53.28% | +55.73% | -2.45% | -17.77% to +12.44% | -4.26% | -23.97% to +16.25% |

Pass rule (set before the run, the technical check's): bullish minus bearish above zero and the bullish edge interval above zero. 12-month window: fail. 36-month window (robustness, not used by the vote): fail.

That rule has little power here: with about 90 overlapping month-ends the bullish edge interval is several points wide on each side, so cheap stocks would have to beat the average by more than that every year to pass. A fail therefore mostly means 'could not tell'. The vote (decided after review of this run, not before it) cuts value's weight only on evidence against the call: a bullish-minus-bearish interval entirely below zero. 12-month window for the vote: **inconclusive**.

Edge is the average forward return after the call minus the average over all stocks on the same date. Intervals are block bootstraps over the test dates, block length in months: 12m 12, 36m 16 (the window, capped at a quarter of the test dates), because neighbouring windows share most of their months. The stocks are those in the extract (the 48 names in data/universe.json plus the megacaps), not a random draw, and the ten years held a long stretch in which expensive growth stocks beat cheap ones. Read a fail as 'did not work in this sample', not as 'value does not work'.
