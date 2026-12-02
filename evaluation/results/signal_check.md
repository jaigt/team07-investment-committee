# Does the analyst's trend and momentum view point the right way?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; the analyst sees only the closes up to that day and its indicators set the call (no chart patterns). Forward return is the stock's return over the next month (short), quarter (medium) or year (long).

| Horizon | Call | Days | Avg forward return | Share up | All days: avg | All days: share up | Edge | 95% interval | Bullish minus bearish | Rank correlation |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| short | bullish | 2568 | +1.75% | 57% | +2.05% | 59% | -0.30% | -0.70% to +0.10% | -0.83% | -0.022 |
| short | neutral | 4887 | +2.05% | 59% | +2.05% | 59% | -0.00% | -0.31% to +0.31% | -0.83% | -0.022 |
| short | bearish | 1485 | +2.58% | 61% | +2.05% | 59% | +0.53% | -0.04% to +1.09% | -0.83% | -0.022 |
| medium | bullish | 4148 | +5.40% | 63% | +6.37% | 64% | -0.97% | -1.52% to -0.42% | -2.14% | -0.046 |
| medium | neutral | 2807 | +7.05% | 64% | +6.37% | 64% | +0.68% | -0.10% to +1.47% | -2.14% | -0.046 |
| medium | bearish | 1805 | +7.53% | 66% | +6.37% | 64% | +1.17% | +0.20% to +2.14% | -2.14% | -0.046 |
| long | bullish | 5383 | +24.60% | 72% | +29.47% | 74% | -4.86% | -6.41% to -3.32% | -18.92% | -0.121 |
| long | neutral | 511 | +22.78% | 70% | +29.47% | 74% | -6.68% | -11.13% to -2.23% | -18.92% | -0.121 |
| long | bearish | 2106 | +43.52% | 79% | +29.47% | 74% | +14.06% | +10.50% to +17.61% | -18.92% | -0.121 |

Edge is the average forward return after the call minus the average over all test days. Days overlap (a year-long window is shared by about fifty test days), so the intervals are far too narrow; read them as a rough guide. The stocks are today's large caps, and no trading costs are included.
