# Does the analyst's trend and momentum view point the right way?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; the analyst sees only the closes up to that day and its indicators set the call (no chart patterns). Forward return is the stock's return over the next month (short), quarter (medium) or year (long).

| Horizon | Call | Days | Avg forward return | Share up | All days: avg | All days: share up | Edge | 95% interval | Bullish minus bearish | Rank correlation |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| short | bullish | 3029 | +1.91% | 57% | +2.05% | 59% | -0.15% | -0.54% to +0.25% | -0.60% | -0.018 |
| short | neutral | 3239 | +1.81% | 59% | +2.05% | 59% | -0.24% | -0.58% to +0.11% | -0.60% | -0.018 |
| short | bearish | 2672 | +2.51% | 60% | +2.05% | 59% | +0.46% | +0.02% to +0.90% | -0.60% | -0.018 |
| medium | bullish | 4170 | +5.42% | 63% | +6.37% | 64% | -0.94% | -1.49% to -0.39% | -2.35% | -0.048 |
| medium | neutral | 2746 | +6.85% | 64% | +6.37% | 64% | +0.48% | -0.30% to +1.26% | -2.35% | -0.048 |
| medium | bearish | 1844 | +7.78% | 66% | +6.37% | 64% | +1.41% | +0.44% to +2.38% | -2.35% | -0.048 |
| long | bullish | 5383 | +24.60% | 72% | +29.47% | 74% | -4.86% | -6.41% to -3.32% | -18.92% | -0.121 |
| long | neutral | 511 | +22.78% | 70% | +29.47% | 74% | -6.68% | -11.13% to -2.23% | -18.92% | -0.121 |
| long | bearish | 2106 | +43.52% | 79% | +29.47% | 74% | +14.06% | +10.50% to +17.61% | -18.92% | -0.121 |

Edge is the average forward return after the call minus the average over all test days. Days overlap (a year-long window is shared by about fifty test days), so the intervals are far too narrow; read them as a rough guide. The stocks are today's large caps, and no trading costs are included.
