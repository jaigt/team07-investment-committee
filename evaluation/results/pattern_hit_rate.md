# Chart-pattern hit rates (20-day horizon)

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; detector sees two years up to that day only. Base rate: share of all 20-day windows on the same test days that went up (58.7%) or down (41.3%).

| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean 20d return | Beats base? |
|---|---|---:|---:|---|---:|---:|---:|---|
| ascending_triangle | bullish | 29 | 62.1% | 44.0% to 77.3% | 58.7% | +3.4% | +3.36% | no |
| descending_triangle | bearish | 16 | 56.2% | 33.2% to 76.9% | 41.3% | +14.9% | +0.72% | no |
| double_bottom | bullish | 167 | 54.5% | 46.9% to 61.9% | 58.7% | -4.2% | +1.44% | no |
| double_top | bearish | 162 | 38.9% | 31.7% to 46.6% | 41.3% | -2.4% | +3.14% | no |
| head_and_shoulders | bearish | 48 | 56.2% | 42.3% to 69.3% | 41.3% | +14.9% | -1.08% | yes |
| inverse_head_and_shoulders | bullish | 46 | 60.9% | 46.5% to 73.6% | 58.7% | +2.2% | +2.08% | no |
| resistance_breakout | bullish | 478 | 64.0% | 59.6% to 68.2% | 58.7% | +5.4% | +3.39% | yes |
| support_breakdown | bearish | 346 | 43.1% | 38.0% to 48.3% | 41.3% | +1.7% | +3.03% | no |
| symmetrical_triangle | bullish | 57 | 52.6% | 39.9% to 65.0% | 58.7% | -6.0% | +1.84% | no |
| symmetrical_triangle | bearish | 67 | 55.2% | 43.4% to 66.5% | 41.3% | +13.9% | -1.44% | yes |

"Beats base" means the whole 95% interval sits above the base rate. Events overlap in time, so the intervals are optimistic; treat a "no" as no reliable edge, not as proof of none.
