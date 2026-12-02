# Do two independent head-and-shoulders detectors find the same patterns?

Tickers: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, CROX, AMD, NFLX, DIS, BA, CAT, SPY. Prices: Yahoo Finance via datalayer.get_prices, 2016-12-02 to 2026-12-01, fetched 2026-12-02. The kernel detector (Lo, Mamaysky and Wang 2000 with the Savin, Weller and Zvingelis 2007 rules R1 to R9) rolls over the whole history; ours walks forward with the past two years in view. Two detections match if they are the same pattern and the span from left to right shoulder overlaps by at least 50%. Only patterns spanning at least 30 bars (and ours no longer than the kernel window) are compared, since the kernel detector also finds many short wiggles of about two weeks. 'Shifted' is the same comparison with our patterns moved to a random other place in the history, which is the overlap luck alone would give. **Agreement is not accuracy:** it shows where two independent definitions coincide, not that either is right.

## Real stocks

| Window | Bandwidth | Pattern | Kernel finds | We find | Kernel's found by us | (shifted) | Ours found by kernel | (shifted) |
|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 63 bars | x1 | head_and_shoulders | 0 | 14 | n/a | n/a | 0% | 0% |
| 63 bars | x1 | inverse_head_and_shoulders | 0 | 16 | n/a | n/a | 0% | 0% |
| 63 bars | x2.5 | head_and_shoulders | 3 | 14 | 0% | 2% | 0% | 0% |
| 63 bars | x2.5 | inverse_head_and_shoulders | 11 | 16 | 0% | 0% | 0% | 0% |
| 126 bars | x1 | head_and_shoulders | 1 | 47 | 0% | 0% | 0% | 0% |
| 126 bars | x1 | inverse_head_and_shoulders | 1 | 35 | 0% | 0% | 0% | 0% |
| 126 bars | x2.5 | head_and_shoulders | 4 | 47 | 0% | 6% | 0% | 1% |
| 126 bars | x2.5 | inverse_head_and_shoulders | 16 | 35 | 0% | 1% | 0% | 0% |
| 252 bars | x1 | head_and_shoulders | 0 | 56 | n/a | n/a | 0% | 0% |
| 252 bars | x1 | inverse_head_and_shoulders | 0 | 41 | n/a | n/a | 0% | 0% |
| 252 bars | x2.5 | head_and_shoulders | 5 | 56 | 0% | 1% | 0% | 0% |
| 252 bars | x2.5 | inverse_head_and_shoulders | 11 | 41 | 0% | 1% | 0% | 0% |

## Calibration: patterns we drew in real-stock noise

How often each detector reports a head and shoulders (either kind) on a chart that has one, and on a flat chart. The kernel detector looks at the whole chart as one window.

| Noise | Chart | Kernel detector | Ours |
|---:|---|---:|---:|
| x0.5 | head_and_shoulders | 45% | 92% |
| x0.5 | inverse_head_and_shoulders | 50% | 91% |
| x0.5 | none | 5% | 0% |
| x1 | head_and_shoulders | 42% | 76% |
| x1 | inverse_head_and_shoulders | 39% | 79% |
| x1 | none | 6% | 1% |

The stocks are today's large caps. Both detectors fire on noise, so a match is a coincidence of two definitions, not a proof.
