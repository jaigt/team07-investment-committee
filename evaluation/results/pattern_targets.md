# Do patterns reach their target before their stop?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Each trade is opened at the close of the day the pattern was first seen (the detector sees only the past), and closed at the target, at the stop, or after 60 trading days. Reward to risk is 2:1. R is the result in units of risk: +2 for a win, -1 for a loss. The comparison is the same trade opened on random other days of the same stock.

| Pattern | Direction | Trades | Target first | Stop first | Timeout | Same trade, random days: target first | Average R | Random days: average R | Edge in R | 95% interval | Beats random days? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| ascending_triangle | bullish | 16 | 50% | 19% | 31% | 41% | +0.46 | +0.29 | +0.16 | -0.37 to +0.70 | no |
| descending_triangle | bearish | 14 | 14% | 29% | 57% | 8% | -0.19 | -0.26 | +0.07 | -0.40 to +0.53 | no |
| double_bottom | bullish | 91 | 46% | 36% | 18% | 45% | +0.33 | +0.24 | +0.09 | -0.14 to +0.32 | no |
| double_top | bearish | 69 | 22% | 65% | 13% | 23% | -0.41 | -0.25 | -0.16 | -0.38 to +0.06 | no |
| head_and_shoulders | bearish | 42 | 17% | 45% | 38% | 16% | -0.12 | -0.18 | +0.06 | -0.23 to +0.35 | no |
| inverse_head_and_shoulders | bullish | 28 | 25% | 39% | 36% | 36% | -0.01 | +0.26 | -0.27 | -0.64 to +0.09 | no |
| resistance_breakout | bullish | 320 | 48% | 47% | 5% | 41% | +0.53 | +0.32 | +0.21 | +0.04 to +0.37 | yes |
| support_breakdown | bearish | 241 | 30% | 68% | 1% | 28% | -0.08 | -0.13 | +0.05 | -0.13 to +0.23 | no |
| symmetrical_triangle | bearish | 59 | 7% | 25% | 68% | 5% | -0.15 | -0.16 | +0.01 | -0.17 to +0.19 | no |
| symmetrical_triangle | bullish | 47 | 15% | 21% | 64% | 21% | +0.33 | +0.31 | +0.01 | -0.24 to +0.27 | no |

"Beats random days" means the whole 95% interval of the edge is above zero. Trades overlap in time and the stocks are today's large caps, so the intervals are optimistic; no trading costs are included.
