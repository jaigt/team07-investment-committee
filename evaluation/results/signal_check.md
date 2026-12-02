# Does the analyst's trend and momentum view point the right way?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; the analyst sees only the closes up to that day and its indicators set the call (no chart patterns). Forward return is the stock's return over the next month (short), quarter (medium) or year (long).

| Horizon | Call | Days | Avg forward return | Share up | All days: avg | All days: share up | Edge | 95% interval | Bullish minus bearish | Rank correlation |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| short | bullish | 5983 | +1.83% | 59% | +2.05% | 59% | -0.22% | -0.48% to +0.04% | -0.75% | -0.034 |
| short | neutral | 630 | +2.16% | 60% | +2.05% | 59% | +0.11% | -0.69% to +0.90% | -0.75% | -0.034 |
| short | bearish | 2327 | +2.58% | 59% | +2.05% | 59% | +0.53% | +0.02% to +1.04% | -0.75% | -0.034 |
| medium | bullish | 5860 | +5.81% | 63% | +6.37% | 64% | -0.56% | -1.05% to -0.07% | -2.08% | -0.061 |
| medium | neutral | 620 | +6.05% | 64% | +6.37% | 64% | -0.31% | -1.80% to +1.18% | -2.08% | -0.061 |
| medium | bearish | 2280 | +7.88% | 66% | +6.37% | 64% | +1.52% | +0.63% to +2.41% | -2.08% | -0.061 |
| long | bullish | 5361 | +24.79% | 72% | +29.47% | 74% | -4.68% | -6.24% to -3.12% | -19.34% | -0.114 |
| long | neutral | 570 | +20.25% | 69% | +29.47% | 74% | -9.21% | -13.16% to -5.27% | -19.34% | -0.114 |
| long | bearish | 2069 | +44.13% | 80% | +29.47% | 74% | +14.66% | +11.05% to +18.27% | -19.34% | -0.114 |

Edge is the average forward return after the call minus the average over all test days. Days overlap (a year-long window is shared by about fifty test days), so the intervals are far too narrow; read them as a rough guide. The stocks are today's large caps, and no trading costs are included.
