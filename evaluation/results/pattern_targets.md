# Do patterns reach their target before their stop?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Each trade is opened at the close of the day the pattern was first seen (the detector sees only the past), and closed at the target, at the stop, or after 60 trading days. Reward to risk is 2:1. R is the result in units of risk: +2 for a win, -1 for a loss. The comparison is the same trade opened on random other days of the same stock.

| Pattern | Direction | Trades | Target first | Stop first | Timeout | Same trade, random days: target first | Average R | Random days: average R | Edge in R | 95% interval | Beats random days? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| ascending_triangle | bullish | 17 | 53% | 24% | 24% | 43% | +0.42 | +0.30 | +0.12 | -0.43 to +0.66 | no |
| descending_triangle | bearish | 13 | 15% | 38% | 46% | 11% | -0.22 | -0.16 | -0.06 | -0.57 to +0.46 | no |
| double_bottom | bullish | 105 | 44% | 45% | 11% | 48% | +0.13 | +0.25 | -0.12 | -0.34 to +0.09 | no |
| double_top | bearish | 70 | 33% | 59% | 9% | 28% | -0.19 | -0.21 | +0.02 | -0.23 to +0.27 | no |
| head_and_shoulders | bearish | 44 | 20% | 45% | 34% | 19% | -0.17 | -0.19 | +0.02 | -0.25 to +0.28 | no |
| inverse_head_and_shoulders | bullish | 41 | 46% | 32% | 22% | 41% | +0.31 | +0.21 | +0.10 | -0.22 to +0.42 | no |
| resistance_breakout | bullish | 529 | 47% | 50% | 3% | 42% | +0.47 | +0.32 | +0.15 | +0.03 to +0.28 | yes |
| support_breakdown | bearish | 412 | 30% | 69% | 1% | 30% | -0.08 | -0.07 | -0.01 | -0.14 to +0.13 | no |
| symmetrical_triangle | bearish | 60 | 12% | 27% | 62% | 8% | -0.11 | -0.17 | +0.06 | -0.14 to +0.26 | no |
| symmetrical_triangle | bullish | 53 | 19% | 23% | 58% | 25% | +0.29 | +0.33 | -0.04 | -0.30 to +0.21 | no |

"Beats random days" means the whole 95% interval of the edge is above zero. Trades overlap in time and the stocks are today's large caps, so the intervals are optimistic; no trading costs are included.
