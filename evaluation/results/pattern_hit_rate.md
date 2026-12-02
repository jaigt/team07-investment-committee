# Chart-pattern hit rates (20-day horizon)

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 day(s); detector sees two years up to that point only. Base rate: share of all 20-day windows on the same test points that went up (58.7%) or down (41.3%).

| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean fwd return | Beats base? |
|---|---|---:|---:|---|---:|---:|---:|---|
| ascending_triangle | bullish | 15 | 60.0% | 35.7% to 80.2% | 58.7% | +1.3% | +0.70% | no |
| descending_triangle | bearish | 12 | 66.7% | 39.1% to 86.2% | 41.3% | +25.3% | -0.34% | no |
| double_bottom | bullish | 89 | 51.7% | 41.5% to 61.8% | 58.7% | -7.0% | +0.34% | no |
| double_top | bearish | 62 | 38.7% | 27.6% to 51.2% | 41.3% | -2.6% | +3.21% | no |
| head_and_shoulders | bearish | 38 | 57.9% | 42.2% to 72.1% | 41.3% | +16.6% | -2.31% | yes |
| inverse_head_and_shoulders | bullish | 38 | 63.2% | 47.3% to 76.6% | 58.7% | +4.5% | +2.53% | no |
| resistance_breakout | bullish | 478 | 64.0% | 59.6% to 68.2% | 58.7% | +5.4% | +3.39% | yes |
| support_breakdown | bearish | 346 | 43.1% | 38.0% to 48.3% | 41.3% | +1.7% | +3.03% | no |
| symmetrical_triangle | bullish | 45 | 48.9% | 35.0% to 63.0% | 58.7% | -9.8% | +1.24% | no |
| symmetrical_triangle | bearish | 49 | 59.2% | 45.2% to 71.8% | 41.3% | +17.9% | -1.99% | yes |

"Beats base" means the whole 95% interval sits above the base rate. Events overlap in time, so the intervals are optimistic; treat a "no" as no reliable edge, not as proof of none.
