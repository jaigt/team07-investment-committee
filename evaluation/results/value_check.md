# Does the value analyst's cheap-or-expensive call point the right way?

Stocks: 51 with WRDS prices and fundamentals (AA, AAL, AAPL, AMD, AMZN, ANDE, ANF, BA, BJRI, BLMN, CAKE, CAT, CBRL, CLF, COST, CPRI, CROX, DIS, DK, ETSY, GAP, GBX, GOOGL, GT, JBLU, JNJ, JPM, KMT, KO, M, META, MOS, MSFT, NFLX, NVDA, PBF, PEP, PG, PZZA, RH, RIG, SAH, SBH, SHAK, TSLA, UAA, VFC, VIAV, WHR, WMT, XOM). Prices and fundamentals: WRDS extract of 2026-12-02; month-end test dates 2018-04-30 to 2025-09-30 for the 12-month window (dates with at least 3 bullish and 3 bearish stocks). The call is the live analyst's: P/E against its own five fiscal years and against its peers (market value over net income, report dates respected). Forward return is the total return over the next 12 or 36 months.

| Window | Call | Test dates | Stock-months | Avg forward return | All stocks: avg | Edge | 95% interval | Bullish minus bearish | 95% interval |
|---|---|---:|---:|---:|---:|---:|---|---:|---|
| 12m | bullish | 90 | 1649 | +15.23% | +16.97% | -1.74% | -5.63% to +1.74% | -0.44% | -8.35% to +6.93% |
| 12m | neutral | 90 | 1543 | +18.04% | +16.97% | +1.08% | -3.81% to +5.42% | -0.44% | -8.35% to +6.93% |
| 12m | bearish | 90 | 1185 | +15.67% | +16.97% | -1.30% | -5.39% to +3.04% | -0.44% | -8.35% to +6.93% |
| 36m | bullish | 66 | 1254 | +49.01% | +55.73% | -6.71% | -12.93% to +0.55% | -4.26% | -23.97% to +16.25% |
| 36m | neutral | 66 | 1324 | +58.17% | +55.73% | +2.44% | -7.07% to +11.99% | -4.26% | -23.97% to +16.25% |
| 36m | bearish | 66 | 816 | +53.28% | +55.73% | -2.45% | -17.77% to +12.44% | -4.26% | -23.97% to +16.25% |

Pass rule (set before the run, the technical check's): bullish minus bearish above zero and the bullish edge interval above zero. 12-month window: fail. 36-month window (robustness, not used by the vote): fail.

Edge is the average forward return after the call minus the average over all stocks on the same date. Intervals are block bootstraps over the test dates with a block as long as the window, because neighbouring windows share most of their months. The stocks are those in the extract (a 48-name backtest universe plus the megacaps), not a random draw, and the ten years held a long stretch in which expensive growth stocks beat cheap ones. Read a fail as 'did not work in this sample', not as 'value does not work'.
