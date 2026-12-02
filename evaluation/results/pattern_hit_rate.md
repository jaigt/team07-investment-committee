# Chart-pattern hit rates (20-day horizon)

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 day(s); detector sees two years up to that point only. Base rate: share of all 20-day windows on the same test points that went up (58.7%) or down (41.3%).

| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean fwd return | Beats base? |
|---|---|---:|---:|---|---:|---:|---:|---|
| ascending_triangle | bullish | 13 | 69.2% | 42.4% to 87.3% | 58.7% | +10.6% | +4.59% | no |
| descending_triangle | bearish | 13 | 76.9% | 49.7% to 91.8% | 41.3% | +35.6% | -3.46% | yes |
| double_bottom | bullish | 80 | 60.0% | 49.0% to 70.0% | 58.7% | +1.3% | +1.70% | no |
| double_top | bearish | 58 | 36.2% | 25.1% to 49.1% | 41.3% | -5.1% | +2.65% | no |
| head_and_shoulders | bearish | 34 | 50.0% | 34.1% to 65.9% | 41.3% | +8.7% | +1.48% | no |
| inverse_head_and_shoulders | bullish | 24 | 54.2% | 35.1% to 72.1% | 58.7% | -4.5% | +0.77% | no |
| resistance_breakout | bullish | 292 | 66.1% | 60.5% to 71.3% | 58.7% | +7.4% | +2.78% | yes |
| support_breakdown | bearish | 210 | 40.0% | 33.6% to 46.7% | 41.3% | -1.3% | +3.08% | no |
| symmetrical_triangle | bullish | 40 | 52.5% | 37.5% to 67.1% | 58.7% | -6.2% | +3.26% | no |
| symmetrical_triangle | bearish | 51 | 54.9% | 41.4% to 67.7% | 41.3% | +13.6% | -0.75% | yes |

"Beats base" means the whole 95% interval sits above the base rate. Events overlap in time, so the intervals are optimistic; treat a "no" as no reliable edge, not as proof of none.
