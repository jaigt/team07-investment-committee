# Can the detector name the pattern from the chart alone? (FinChaPS-1D benchmark)

5,400 charts, 600 drawn at random (seed 7) from each of the nine classes of FinChaPS-1D (Khorani et al., CC BY 4.0, DOI 10.17632/h9nb3bdntg.1). Run 2026-12-02, prices rescaled to 100 to 200. **The charts are machine-generated, idealised waves with noise. This tests recognition of textbook shapes, not of real market charts.**

## Charts of a shape the detector knows

| Class | Detector's pattern | Charts | Recognised (right pattern among those found) | Single call correct | Anything found |
|---|---|---:|---:|---:|---:|
| Double | double_top | 600 | 93.5% | 93.3% | 94.2% |
| Inverse Double | double_bottom | 600 | 89.8% | 89.8% | 90.3% |
| Head And Shoulder | head_and_shoulders | 600 | 97.7% | 97.7% | 99.2% |
| Inverse Head And Shoulder | inverse_head_and_shoulders | 600 | 92.5% | 92.5% | 97.2% |

## Charts of a shape the detector has no pattern for

| Class | Charts | Detector reported some pattern anyway |
|---|---:|---:|
| Single | 600 | 0.0% |
| Inverse Single | 600 | 0.3% |
| Triple | 600 | 99.7% |
| Inverse Triple | 600 | 99.7% |

## Charts with no pattern

False alarms: the detector reported one of its four patterns on 0.0% of 600 "Other" charts.

## What the detector called each chart (single call)

| True class | double_top | double_bottom | head_and_shoulders | inverse_head_and_shoulders | none |
|---|---:|---:|---:|---:|---:|
| Double | 560 | 2 | 1 | 2 | 35 |
| Inverse Double | 0 | 539 | 0 | 3 | 58 |
| Head And Shoulder | 3 | 5 | 586 | 1 | 5 |
| Inverse Head And Shoulder | 28 | 0 | 0 | 555 | 17 |
| Single | 0 | 0 | 0 | 0 | 600 |
| Inverse Single | 0 | 1 | 0 | 1 | 598 |
| Triple | 407 | 172 | 15 | 4 | 2 |
| Inverse Triple | 192 | 354 | 0 | 52 | 2 |
| Other | 0 | 0 | 0 | 0 | 600 |

## When it names a pattern, how often is it right?

| Pattern named | Times named | Of which the chart really was that class |
|---|---:|---:|
| double_bottom | 1,073 | 50.2% |
| double_top | 1,190 | 47.1% |
| head_and_shoulders | 602 | 97.3% |
| inverse_head_and_shoulders | 618 | 89.8% |

## Does the price scaling change the answer?

The detector's rules are percentages of price, so the same sequence looks like a bigger or smaller move depending on the price range it is rescaled to. Prices run from 100 up to the number shown. A range of 130 means the whole 200-bar sequence moves about 30%; 400 means 300%.

| Class | Recognised / single call correct, 100 to 130 | Recognised / single call correct, 100 to 200 | Recognised / single call correct, 100 to 400 |
|---|---:|---:|---:|
| Double | 97% / 96% | 94% / 93% | 82% / 82% |
| Inverse Double | 100% / 100% | 90% / 90% | 62% / 62% |
| Head And Shoulder | 92% / 92% | 98% / 98% | 84% / 84% |
| Inverse Head And Shoulder | 98% / 98% | 92% / 92% | 70% / 70% |

Limits: synthetic data; one scaling choice (the detector's rules are percentages of price, so the rescaling matters); single call = the widest pattern found; four of nine classes are outside the detector's repertoire by design.
