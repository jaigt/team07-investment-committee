# Do patterns beat days that looked the same going in?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Same trades as the target-vs-stop test (entered at the close of the day the pattern was first seen, 2:1 reward to risk, closed at target, stop, or after 60 days; result in R). Each is compared with the same trade on random days of the same stock, and on days of the same stock whose prior 63-day return was within 5% of the pattern day's. 6 events with fewer than 10 matching days were left out.

| Pattern | Direction | Trades | Prior 3-month return | Average R | Edge vs random days | 95% interval | Beats? | Edge vs matched days | 95% interval | Beats? |
|---|---|---:|---:|---:|---:|---|---|---:|---|---|
| ascending_triangle | bullish | 16 | +11.7% | +0.46 | +0.15 | -0.40 to +0.70 | no | +0.19 | -0.33 to +0.71 | no |
| descending_triangle | bearish | 14 | -8.5% | -0.19 | +0.01 | -0.49 to +0.51 | no | +0.03 | -0.52 to +0.58 | no |
| double_bottom | bullish | 91 | +5.1% | +0.33 | +0.05 | -0.18 to +0.28 | no | +0.14 | -0.07 to +0.36 | no |
| double_top | bearish | 69 | -8.8% | -0.41 | -0.22 | -0.44 to -0.00 | no | -0.07 | -0.29 to +0.14 | no |
| head_and_shoulders | bearish | 42 | -5.5% | -0.12 | +0.04 | -0.24 to +0.33 | no | +0.12 | -0.19 to +0.42 | no |
| inverse_head_and_shoulders | bullish | 28 | +6.6% | -0.01 | -0.28 | -0.64 to +0.09 | no | -0.14 | -0.49 to +0.22 | no |
| resistance_breakout | bullish | 318 | +8.7% | +0.53 | +0.21 | +0.04 to +0.37 | yes | +0.23 | +0.07 to +0.40 | yes |
| support_breakdown | bearish | 238 | -13.0% | -0.07 | +0.06 | -0.12 to +0.23 | no | +0.11 | -0.07 to +0.29 | no |
| symmetrical_triangle | bearish | 58 | +0.6% | -0.14 | +0.05 | -0.13 to +0.23 | no | +0.07 | -0.11 to +0.24 | no |
| symmetrical_triangle | bullish | 47 | +3.2% | +0.33 | +0.01 | -0.24 to +0.27 | no | +0.11 | -0.16 to +0.37 | no |

"Beats" means the whole 95% interval of the edge is above zero. Trades overlap in time and the stocks are today's large caps, so the intervals are optimistic; no trading costs are included.
