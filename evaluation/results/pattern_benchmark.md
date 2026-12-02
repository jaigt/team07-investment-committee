# Can the detector name the pattern from the chart alone? (FinChaPS-1D benchmark)

10,800 charts, 1,200 drawn at random (seed 7) from each of the nine classes of FinChaPS-1D (Khorani et al., CC BY 4.0, DOI 10.17632/h9nb3bdntg.1). Run 2026-12-02, prices rescaled to 100 to 200. **The charts are machine-generated, idealised waves with noise. This tests recognition of textbook shapes, not of real market charts.**

## Charts of a shape the detector knows

| Class | Detector's pattern | Charts | Recognised (right pattern among those found) | Single call correct | Anything found |
|---|---|---:|---:|---:|---:|
| Double | double_top | 1,200 | 67.0% | 32.2% | 69.8% |
| Inverse Double | double_bottom | 1,200 | 62.3% | 22.2% | 69.6% |
| Head And Shoulder | head_and_shoulders | 1,200 | 66.4% | 65.2% | 70.5% |
| Inverse Head And Shoulder | inverse_head_and_shoulders | 1,200 | 59.2% | 58.6% | 74.0% |

## Charts of a shape the detector has no pattern for

| Class | Charts | Detector reported some pattern anyway |
|---|---:|---:|
| Single | 1,200 | 4.6% |
| Inverse Single | 1,200 | 2.3% |
| Triple | 1,200 | 73.0% |
| Inverse Triple | 1,200 | 70.7% |

## Charts with no pattern

False alarms: the detector reported one of its four patterns on 10.0% of 1,200 "Other" charts.

## What the detector called each chart (single call)

| True class | double_top | double_bottom | head_and_shoulders | inverse_head_and_shoulders | none |
|---|---:|---:|---:|---:|---:|
| Double | 386 | 438 | 14 | 0 | 362 |
| Inverse Double | 557 | 266 | 5 | 7 | 365 |
| Head And Shoulder | 2 | 41 | 782 | 21 | 354 |
| Inverse Head And Shoulder | 144 | 18 | 23 | 703 | 312 |
| Single | 19 | 30 | 6 | 0 | 1,145 |
| Inverse Single | 11 | 17 | 0 | 0 | 1,172 |
| Triple | 290 | 507 | 28 | 51 | 324 |
| Inverse Triple | 620 | 162 | 16 | 50 | 352 |
| Other | 45 | 42 | 26 | 7 | 1,080 |

## When it names a pattern, how often is it right?

| Pattern named | Times named | Of which the chart really was that class |
|---|---:|---:|
| double_bottom | 1,521 | 17.5% |
| double_top | 2,074 | 18.6% |
| head_and_shoulders | 900 | 86.9% |
| inverse_head_and_shoulders | 839 | 83.8% |

## Does the price scaling change the answer?

The detector's rules are percentages of price, so the same sequence looks like a bigger or smaller move depending on the price range it is rescaled to. Prices run from 100 up to the number shown. A range of 130 means the whole 200-bar sequence moves about 30%; 400 means 300%.

| Class | Recognised / single call correct, 100 to 130 | Recognised / single call correct, 100 to 200 | Recognised / single call correct, 100 to 400 |
|---|---:|---:|---:|
| Double | 82% / 36% | 67% / 32% | 66% / 40% |
| Inverse Double | 83% / 29% | 62% / 22% | 53% / 20% |
| Head And Shoulder | 88% / 86% | 66% / 65% | 55% / 54% |
| Inverse Head And Shoulder | 89% / 88% | 59% / 59% | 34% / 34% |

Limits: synthetic data; one scaling choice (the detector's rules are percentages of price, so the rescaling matters); single call = the widest pattern found; four of nine classes are outside the detector's repertoire by design.
