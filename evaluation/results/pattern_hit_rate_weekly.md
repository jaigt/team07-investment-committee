# Chart-pattern hit rates (13-week horizon, weekly chart)

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test week every 1 week(s); detector sees five years of weekly bars up to that point only. Base rate: share of all 13-week windows on the same test points that went up (63.5%) or down (36.5%).

| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean fwd return | Beats base? |
|---|---|---:|---:|---|---:|---:|---:|---|
| ascending_triangle | bullish | 4 | 75.0% | 30.1% to 95.4% | 63.5% | +11.5% | +1.93% | no |
| descending_triangle | bearish | 4 | 50.0% | 15.0% to 85.0% | 36.5% | +13.5% | -1.12% | no |
| double_bottom | bullish | 31 | 54.8% | 37.8% to 70.8% | 63.5% | -8.7% | +1.65% | no |
| double_top | bearish | 25 | 20.0% | 8.9% to 39.1% | 36.5% | -16.5% | +15.57% | no |
| head_and_shoulders | bearish | 10 | 50.0% | 23.7% to 76.3% | 36.5% | +13.5% | +2.25% | no |
| inverse_head_and_shoulders | bullish | 6 | 100.0% | 61.0% to 100.0% | 63.5% | +36.5% | +18.62% | no |
| resistance_breakout | bullish | 67 | 74.6% | 63.1% to 83.5% | 63.5% | +11.1% | +11.01% | no |
| support_breakdown | bearish | 41 | 39.0% | 25.7% to 54.3% | 36.5% | +2.5% | +11.94% | no |
| symmetrical_triangle | bullish | 14 | 71.4% | 45.4% to 88.3% | 63.5% | +7.9% | +13.65% | no |
| symmetrical_triangle | bearish | 25 | 28.0% | 14.3% to 47.6% | 36.5% | -8.5% | +12.39% | no |

"Beats base" means the whole 95% interval sits above the base rate. Events overlap in time, so the intervals are optimistic; treat a "no" as no reliable edge, not as proof of none.
