# Chart-pattern hit rates (13-week horizon, weekly chart)

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test week every 1 week(s); detector sees five years of weekly bars up to that point only. Base rate: share of all 13-week windows on the same test points that went up (63.5%) or down (36.5%).

| Pattern | Direction | Events | Hit rate | 95% interval | Base rate | Edge | Mean fwd return | Beats base? |
|---|---|---:|---:|---|---:|---:|---:|---|
| ascending_triangle | bullish | 3 | 66.7% | 20.8% to 93.9% | 63.5% | +3.2% | -2.95% | no |
| descending_triangle | bearish | 1 | 0.0% | 0.0% to 79.3% | 36.5% | -36.5% | +14.62% | no |
| double_bottom | bullish | 9 | 88.9% | 56.5% to 98.0% | 63.5% | +25.4% | +12.30% | no |
| double_top | bearish | 2 | 50.0% | 9.5% to 90.5% | 36.5% | +13.5% | +9.76% | no |
| head_and_shoulders | bearish | 7 | 42.9% | 15.8% to 75.0% | 36.5% | +6.4% | +1.09% | no |
| inverse_head_and_shoulders | bullish | 3 | 100.0% | 43.8% to 100.0% | 63.5% | +36.5% | +3.55% | no |
| resistance_breakout | bullish | 32 | 75.0% | 57.9% to 86.7% | 63.5% | +11.5% | +7.26% | no |
| support_breakdown | bearish | 10 | 10.0% | 1.8% to 40.4% | 36.5% | -26.5% | +17.82% | no |
| symmetrical_triangle | bullish | 11 | 81.8% | 52.3% to 94.9% | 63.5% | +18.3% | +20.28% | no |
| symmetrical_triangle | bearish | 23 | 26.1% | 12.5% to 46.5% | 36.5% | -10.4% | +12.13% | no |

"Beats base" means the whole 95% interval sits above the base rate. Events overlap in time, so the intervals are optimistic; treat a "no" as no reliable edge, not as proof of none.
