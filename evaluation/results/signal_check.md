# Does the analyst's trend and momentum view point the right way?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; the analyst sees only the closes up to that day and its indicators set the call (no chart patterns). Forward return is the stock's return over the next month (short), quarter (medium) or year (long).

| Horizon | Call | Days | Avg forward return | Share up | All days: avg | All days: share up | Edge | 95% interval | Bullish minus bearish | Rank correlation |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| short | bullish | 3046 | +1.94% | 57% | +2.05% | 59% | -0.11% | -0.51% to +0.29% | -0.49% | -0.015 |
| short | neutral | 3280 | +1.85% | 60% | +2.05% | 59% | -0.20% | -0.54% to +0.14% | -0.49% | -0.015 |
| short | bearish | 2614 | +2.43% | 60% | +2.05% | 59% | +0.38% | -0.07% to +0.82% | -0.49% | -0.015 |
| medium | bullish | 4333 | +5.94% | 64% | +6.37% | 64% | -0.43% | -0.98% to +0.13% | -1.07% | -0.022 |
| medium | neutral | 2479 | +6.61% | 63% | +6.37% | 64% | +0.24% | -0.59% to +1.07% | -1.07% | -0.022 |
| medium | bearish | 1948 | +7.01% | 65% | +6.37% | 64% | +0.64% | -0.27% to +1.55% | -1.07% | -0.022 |
| long | bullish | 5418 | +25.11% | 72% | +29.47% | 74% | -4.35% | -5.90% to -2.80% | -15.31% | -0.070 |
| long | neutral | 378 | +27.95% | 68% | +29.47% | 74% | -1.51% | -7.98% to +4.96% | -15.31% | -0.070 |
| long | bearish | 2204 | +40.42% | 78% | +29.47% | 74% | +10.96% | +7.59% to +14.32% | -15.31% | -0.070 |

Edge is the average forward return after the call minus the average over all test days. Days overlap (a year-long window is shared by about fifty test days), so the intervals are far too narrow; read them as a rough guide. The stocks are today's large caps, and no trading costs are included.
