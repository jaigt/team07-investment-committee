# Which of the analyst's numbers carry information?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; each number is computed from the closes up to that day only. Rank correlation runs from -1 to +1; about 0 means no information.

## Direction: does a higher number mean higher returns ahead?

| Signal | Looking ahead | Rank correlation (all days) | Within each stock (average) | Stocks with positive sign | Top third minus bottom third |
|---|---|---:|---:|---|---:|
| 12-1 month return | 1 month | -0.008 | -0.047 | 6 of 20 | -0.21% |
| 12-1 month return | 3 months | -0.042 | -0.099 | 3 of 20 | -1.10% |
| 12-1 month return | 12 months | -0.110 | -0.208 | 4 of 20 | -16.35% |
| Nearness to 52-week high | 1 month | -0.055 | -0.087 | 3 of 20 | -1.33% |
| Nearness to 52-week high | 3 months | -0.122 | -0.155 | 1 of 20 | -5.56% |
| Nearness to 52-week high | 12 months | -0.189 | -0.225 | 1 of 20 | -24.83% |
| Distance above 200-day average | 1 month | +0.001 | -0.059 | 5 of 20 | +0.56% |
| Distance above 200-day average | 3 months | -0.011 | -0.092 | 4 of 20 | +1.03% |
| Distance above 200-day average | 12 months | -0.047 | -0.135 | 4 of 20 | -0.85% |
| 6-month return | 1 month | -0.015 | -0.074 | 4 of 20 | +0.11% |
| 6-month return | 3 months | -0.006 | -0.072 | 5 of 20 | +1.28% |
| 6-month return | 12 months | -0.046 | -0.115 | 4 of 20 | -2.67% |
| 1-month return | 1 month | -0.012 | -0.036 | 5 of 20 | -0.27% |
| 1-month return | 3 months | -0.008 | -0.047 | 6 of 20 | +0.07% |
| 1-month return | 12 months | +0.017 | -0.029 | 7 of 20 | +7.72% |
| RSI-14 | 1 month | -0.006 | -0.027 | 8 of 20 | -0.06% |
| RSI-14 | 3 months | -0.034 | -0.066 | 4 of 20 | -0.57% |
| RSI-14 | 12 months | -0.019 | -0.056 | 3 of 20 | +2.93% |
| MACD histogram | 1 month | +0.001 | -0.002 | 10 of 20 | +0.25% |
| MACD histogram | 3 months | -0.007 | -0.014 | 7 of 20 | -0.79% |
| MACD histogram | 12 months | +0.019 | +0.013 | 15 of 20 | +3.81% |

## Risk: does the number say how bumpy the next quarter will be?

Outcome: the stock's realised volatility over the next 63 trading days (annualised). Deeper drawdown is scored as higher risk.

| Signal | Rank correlation (all days) | Within each stock (average) | Stocks with positive sign |
|---|---:|---:|---|
| 1-month volatility | +0.695 | +0.296 | 20 of 20 |
| 1-year volatility | +0.697 | +0.058 | 11 of 20 |
| 1-year max drawdown | +0.554 | +0.108 | 15 of 20 |

Test days overlap (a year-long window is shared by about fifty test days), so a correlation that looks reliable may be less so than it appears. The stocks are today's large caps, which have survived and grown, and that flatters momentum-style signals. No trading costs are included.
