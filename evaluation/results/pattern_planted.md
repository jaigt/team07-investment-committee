# Can the detector find a known pattern hidden in real market texture?

200 charts per class per noise level, drawn by us and given the noise and the high/low wick sizes of real stocks (20 tickers, 2016-12-02 to 2026-12-01, fetched 2026-12-02). Noise x1 is a real stock's own daily return shocks; x0.5 is half as jumpy. Each chart ends 4 bars after the neckline breaks. **The pattern shapes are ours: this tests recognition in real-looking noise, not whether real stocks form these patterns or whether they pay.** Reading highs and lows is not the default because it did worse here.

## Noise x1

| True pattern | Reading | Charts | Named correctly | Called it nothing | Found anything |
|---|---|---:|---:|---:|---:|
| double_top | closes only | 200 | 65.5% | 29.0% | 71.0% |
| double_top | highs and lows | 200 | 54.0% | 37.0% | 63.0% |
| double_bottom | closes only | 200 | 71.5% | 22.5% | 77.5% |
| double_bottom | highs and lows | 200 | 56.0% | 33.0% | 67.0% |
| head_and_shoulders | closes only | 200 | 66.0% | 25.0% | 75.0% |
| head_and_shoulders | highs and lows | 200 | 65.0% | 22.5% | 77.5% |
| inverse_head_and_shoulders | closes only | 200 | 72.5% | 19.0% | 81.0% |
| inverse_head_and_shoulders | highs and lows | 200 | 70.5% | 19.0% | 81.0% |

False alarms on a flat chart with the same noise (x1):

| Reading | Charts | Reported a pattern |
|---|---:|---:|
| closes only | 200 | 3.0% |
| highs and lows | 200 | 14.0% |

## Noise x0.5

| True pattern | Reading | Charts | Named correctly | Called it nothing | Found anything |
|---|---|---:|---:|---:|---:|
| double_top | closes only | 200 | 89.5% | 9.0% | 91.0% |
| double_top | highs and lows | 200 | 67.0% | 24.0% | 76.0% |
| double_bottom | closes only | 200 | 90.0% | 8.5% | 91.5% |
| double_bottom | highs and lows | 200 | 70.0% | 19.0% | 81.0% |
| head_and_shoulders | closes only | 200 | 90.0% | 4.0% | 96.0% |
| head_and_shoulders | highs and lows | 200 | 73.5% | 11.0% | 89.0% |
| inverse_head_and_shoulders | closes only | 200 | 93.5% | 2.0% | 98.0% |
| inverse_head_and_shoulders | highs and lows | 200 | 75.5% | 5.5% | 94.5% |

False alarms on a flat chart with the same noise (x0.5):

| Reading | Charts | Reported a pattern |
|---|---:|---:|
| closes only | 200 | 1.5% |
| highs and lows | 200 | 5.5% |

