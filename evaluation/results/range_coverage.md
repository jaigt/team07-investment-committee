# Does the 'typical one-month move' hold up?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. Test day every 5 trading days; the range is computed from the closes up to that day only, and compared with the stock's actual move over the next 21 trading days. A range of one standard deviation should hold about 68% of months, and twice that about 95%. The spread of actual moves divided by the stated range should be about 1.0.

| Version of the range | Test days | Inside 1x range | Inside 2x range | Spread of move / range | Stocks within 10 points of 68% | Worst stock | Best stock |
|---|---:|---:|---:|---:|---|---:|---:|
| recent (1-month vol) | 8940 | 65.5% | 90.4% | 1.23 | 20 of 20 | 61% | 69% |
| long (1-year vol) | 8940 | 70.5% | 93.5% | 1.08 | 20 of 20 | 66% | 75% |
| blend (what the analyst uses) | 8940 | 69.1% | 93.2% | 1.10 | 20 of 20 | 64% | 73% |

Reading it: inside 1x well below 68% means the range is too narrow (it understates risk); well above means too wide. A spread above 1.0 means actual moves are bigger than stated. Test days overlap (a month-long window is shared by about four test days), the stocks are today's large caps, and the 10 years include the 2020 crash, so the result is a rough guide.
