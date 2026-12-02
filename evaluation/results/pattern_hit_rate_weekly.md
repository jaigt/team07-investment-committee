# Chart-pattern hit rates (13-week horizon, weekly chart)

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test week every 1 week(s); detector sees five years of weekly bars up to that point only. Base rate: share of all 13-week windows on the same test points that went up (63.5%) or down (36.5%).

| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean fwd return | Beats base? |
|---|---|---:|---:|---|---:|---:|---:|---|
| ascending_triangle | bullish | 4 | 75.0% | 30.1% to 95.4% | 63.5% | +11.5% | +1.93% | no |
| descending_triangle | bearish | 3 | 66.7% | 20.8% to 93.9% | 36.5% | +30.2% | -10.09% | no |
| double_bottom | bullish | 19 | 52.6% | 31.7% to 72.7% | 63.5% | -10.9% | +2.07% | no |
| double_top | bearish | 4 | 25.0% | 4.6% to 69.9% | 36.5% | -11.5% | +13.25% | no |
| head_and_shoulders | bearish | 6 | 50.0% | 18.8% to 81.2% | 36.5% | +13.5% | +2.63% | no |
| inverse_head_and_shoulders | bullish | 5 | 100.0% | 56.6% to 100.0% | 63.5% | +36.5% | +10.67% | no |
| resistance_breakout | bullish | 67 | 74.6% | 63.1% to 83.5% | 63.5% | +11.1% | +11.01% | no |
| support_breakdown | bearish | 41 | 39.0% | 25.7% to 54.3% | 36.5% | +2.5% | +11.94% | no |
| symmetrical_triangle | bullish | 7 | 71.4% | 35.9% to 91.8% | 63.5% | +7.9% | +15.71% | no |
| symmetrical_triangle | bearish | 20 | 35.0% | 18.1% to 56.7% | 36.5% | -1.5% | +11.51% | no |

"Beats base" means the whole 95% interval sits above the base rate. Events overlap in time, so the intervals are optimistic; treat a "no" as no reliable edge, not as proof of none.
