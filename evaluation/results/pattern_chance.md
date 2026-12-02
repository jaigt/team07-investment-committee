# Do real stocks form chart patterns more often than random prices?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. The detector scans each stock walk-forward (a test day every 5 trading days, seeing only the past two years). The chance rate is the same scan on 5 surrogate series per stock: the stock's own daily returns shuffled into a random order, which keeps its volatility and fat tails but removes any real structure. Rates are patterns found per 100 test days.

| Pattern | Direction | Real stocks | Shuffled (chance) | Ratio | Stocks above chance | 95% interval of the difference | More than chance? |
|---|---|---:|---:|---:|---|---|---|
| ascending_triangle | bullish | 0.15 | 0.19 | 0.76 | 7 of 20 | -0.16 to +0.07 | no |
| descending_triangle | bearish | 0.15 | 0.13 | 1.08 | 9 of 20 | -0.06 to +0.08 | no |
| double_bottom | bullish | 0.89 | 1.00 | 0.89 | 7 of 20 | -0.30 to +0.08 | no |
| double_top | bearish | 0.65 | 0.75 | 0.87 | 6 of 20 | -0.31 to +0.11 | no |
| head_and_shoulders | bearish | 0.38 | 0.36 | 1.07 | 10 of 20 | -0.10 to +0.14 | no |
| inverse_head_and_shoulders | bullish | 0.27 | 0.38 | 0.70 | 6 of 20 | -0.22 to -0.00 | no |
| resistance_breakout | bullish | 3.27 | 3.03 | 1.08 | 12 of 20 | -0.09 to +0.56 | no |
| support_breakdown | bearish | 2.35 | 2.14 | 1.10 | 13 of 20 | -0.02 to +0.44 | no |
| symmetrical_triangle | bearish | 0.57 | 0.66 | 0.86 | 10 of 20 | -0.28 to +0.10 | no |
| symmetrical_triangle | bullish | 0.45 | 0.50 | 0.89 | 8 of 20 | -0.19 to +0.08 | no |

A ratio near 1 means the detector finds about as many patterns in real prices as in random ones, so a detection says little. A ratio well above 1 means real prices have structure the detector is picking up. Shuffling also removes volatility clustering, so a ratio a little above 1 can come from that alone. The stocks are today's large caps.
