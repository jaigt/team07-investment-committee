# How accurate is the technical analyst?

The technical analyst reads a stock's price history and describes it: the trend, how volatile it is, how far it has fallen from a peak, a typical monthly range, and the chart levels to watch. This page says how far each part can be trusted, and what was tested to find out. Every figure comes from a report in [`evaluation/results/`](../evaluation/results/), and every test can be rerun (commands at the end).

Accuracy has three separate meanings here, and the answers differ a lot:

| Question | Short answer |
|---|---|
| **1. Recognition.** Does it name a chart pattern correctly? | Yes on clean shapes (90 to 98%), less so in realistic noise (65 to 73%). Not measured on real charts labelled by people. |
| **2. Prediction.** Does what it sees tell you what the price does next? | No, with one small exception. The trend call and the patterns do not predict returns. |
| **3. Risk.** Does it say how bumpy the road is? | Yes. This is the part that holds up. |

So it is a good description of a trend and a good read on risk. It is not a forecast, and the product says so on every answer.

## What it does

For one ticker it pulls five years of prices and computes: 50 and 200 day averages, the distance above the 200 day, 6 month and 12-1 month returns, nearness to the 52 week high, RSI, 1 month and 1 year volatility, the deepest fall from a peak, volume against its norm, and a typical one-month move. It reads chart patterns on the time frame the user picked (a daily chart for short and medium, a weekly chart for long). The stance (uptrend, downtrend, no clear trend) comes from the trend and momentum numbers alone. Patterns are described as levels and breakouts and do not move the stance. The "signal strength" is a hand-made score of how strongly those numbers lean one way. It has not been calibrated and is **not a probability**.

## 1. Can it recognise a pattern?

Three tests, from easy to hard.

**Textbook shapes** ([`pattern_benchmark.md`](../evaluation/results/pattern_benchmark.md)). 5,400 machine-generated charts, 600 per class, from the FinChaPS-1D benchmark (held-out half). The detector names a single pattern per chart:

| Chart | Named correctly |
|---|---:|
| Head and shoulders | 97.7% |
| Double top | 93.3% |
| Inverse head and shoulders | 92.5% |
| Double bottom | 89.8% |
| Charts with no pattern | 0.0% false alarms |

**Known shapes in real stock noise** ([`pattern_planted.md`](../evaluation/results/pattern_planted.md)). We draw a pattern, then give it a real stock's daily return shocks and its real high and low wick sizes (200 charts per class, 20 stocks). Reading closing prices:

| Chart | At the stock's own noise | At half that noise |
|---|---:|---:|
| Double top | 65.5% | 89.5% |
| Double bottom | 71.5% | 90.0% |
| Head and shoulders | 66.0% | 90.0% |
| Inverse head and shoulders | 72.5% | 93.5% |
| Flat chart, false alarms | 3.0% | 1.5% |

**Real stocks, checked against a second detector** ([`pattern_cross_check.md`](../evaluation/results/pattern_cross_check.md)). With no human labels, we built a second head-and-shoulders detector from the published Lo, Mamaysky and Wang definition (kernel smoothing, Savin et al.'s rules) and compared it with ours on the same 20 stocks over 10 years. On charts we drew in real-stock noise it finds the pattern 39 to 50% of the time against our 76 to 92%, so it is the stricter of the two. On real stocks it found almost nothing of comparable size (0 to 16 patterns across all 20 stocks per setting, against our 14 to 56), and **none of the two detectors' patterns coincided**. So our real-stock head-and-shoulders detections are not backed by an independent definition. This is agreement, not accuracy, and it is consistent with the finding in section 2 below that real stocks form no more of these patterns than shuffled prices.

**Real charts labelled by people.** Not measured. We searched and found no public set of real charts with trustworthy pattern labels, and no study that reports how often experts agree on them (see below).

What goes wrong:
- It cannot tell a triple top or bottom from a double. It has no triple pattern, so it reports some pattern on 99.7% of triples, and calls about 94% of them a double.
- When it says "double top" or "double bottom" it is right only 47 to 50% of the time on the benchmark, because triples are mixed in. Head and shoulders calls are right 90 to 97% of the time.
- Accuracy falls when moves are very large. Inverse double drops from 90% to 62% when prices run 100 to 400 instead of 100 to 200.
- Reading highs and lows instead of closes was worse (54 to 70% at full noise, 14% false alarms on a flat chart), so closes stay the default.

## 2. Does it predict what the price does next?

**The stance.** Over 10 years on 20 large caps ([`signal_check.md`](../evaluation/results/signal_check.md)), bullish calls did not beat bearish ones. Bullish minus bearish forward return was −0.75% over a month, −2.08% over a quarter and −19.34% over a year (the rank correlation with returns is −0.03, −0.06 and −0.11). The trend call is mildly backwards in this sample, which is why it is presented as a description and not a prediction.

**The numbers behind it** ([`signal_components.md`](../evaluation/results/signal_components.md)). None of the direction numbers is a reliable predictor of returns. Over three months the rank correlations are −0.04 for 12-1 month return, −0.12 for nearness to the 52 week high, −0.01 for 1 month return, −0.03 for RSI and −0.01 for MACD. Nearness to the 52 week high and 12-1 month return are negative within the same stock over a year (−0.23 and −0.21).

**The patterns.** Two tests, following the methods of other studies:
- *Do real stocks form more patterns than random prices?* ([`pattern_chance.md`](../evaluation/results/pattern_chance.md)) No. Against each stock's own returns shuffled into a random order, the real-to-shuffled ratio is 0.70 to 1.10 for every pattern, and none is above chance. A detection alone says little.
- *Do patterns beat days that looked the same going in?* ([`pattern_matched.md`](../evaluation/results/pattern_matched.md)) Only the **resistance breakout** does: +0.21 R against random days and +0.23 R against days with a similar prior three-month trend, over 318 trades. Double tops, double bottoms, head and shoulders and triangles do not beat either comparison. Bearish double tops did significantly worse than random days (−0.22 R) because stocks mostly rose.

So patterns are shown as levels and breakouts, and the breakout is the only one with any evidence behind it.

## 3. Does it say how risky a stock is?

**Volatility predicts volatility** ([`signal_components.md`](../evaluation/results/signal_components.md)). The rank correlation between the 1 month volatility and the next quarter's realised volatility is +0.70 across all days. Within each stock it has the right sign in **20 of 20 stocks**. The 1 year drawdown has the right sign in 15 of 20.

**The typical monthly range holds** ([`range_coverage.md`](../evaluation/results/range_coverage.md)). A "typical" move is one standard deviation, so about 68% of months should land inside it and 95% inside twice it. Over 8,940 test days the range the analyst states held **69.1%** and **93.2%**. Actual moves ran about 10% bigger than stated, mostly in the tails, so very large moves happen somewhat more often than the range implies.

## What we can say, and what we cannot

| Say | Do not say |
|---|---|
| It describes the trend, key levels and risk from the price history. | It predicts the price or tells you when to buy or sell. |
| Its typical monthly range held about two thirds of months in testing. | The range is a guarantee. Large moves are somewhat more common than it implies. |
| It recognises textbook patterns 90 to 98% of the time, and about 65 to 73% when buried in real-stock noise. | It is 90%+ accurate on real charts. That was never measured. |
| Only resistance breakouts showed an edge over chance. | Chart patterns are a reliable signal. |
| Signal strength shows how strongly its numbers lean one way. | Signal strength is the chance the call is right. |

When someone asks for a certain "buy" call, the honest answer is that nothing here can give one. The committee's value and risk analysis does work that a price history cannot.

## Limits that apply to every test above

- **The stocks are today's large caps** (20 tickers, 2016 to 2026). They have survived and grown, so direction results lean optimistic.
- **Overlapping windows.** A year-long window is shared by about fifty test days, so the confidence intervals are tighter than they should be.
- **No trading costs** are included.
- **The pattern shapes in the recognition tests are ours** (generated or drawn), so they test recognition, not whether real stocks form such patterns.
- The 10 years include the 2020 crash, so the risk results reflect one unusual episode.

## How others tested this

We could not find a public benchmark of real charts with expert labels, and no study that reports expert agreement. The field mostly tests whether patterns predict returns, not whether the detection is right:
- Lo, Mamaysky and Wang (2000) compare return distributions after a pattern with the usual distribution, on US stocks 1962 to 1996, and report that several indicators carry incremental information.
- Savin, Weller and Zvingelis (2007) calibrate the detector on Bulkowski's published examples, then test head and shoulders against factor-adjusted returns. Standalone trading showed no profit for large stocks and weak evidence for small ones; part of the excess return was prior negative momentum.
- Shine, Gentle and Perry (2015) run the detector on random data to find how often it fires by chance (about one in 200 peaks), then judge real detections by eye: 12 of 130 head-and-shoulders patterns were followed by the predicted downtrend.

We borrowed the shuffled baseline from the third and the prior-trend matching from the second. We add a planted-pattern test and a range-coverage check, which we did not find elsewhere. Sources: [Savin, Weller and Zvingelis](https://www.biz.uiowa.edu/faculty/gsavin/papers/HSrevision_paw_10%2019%2006.pdf), [Shine, Gentle and Perry](https://ww2.amstat.org/meetings/proceedings/2015/data/assets/pdf/234153.pdf), [Lo, Mamaysky and Wang](https://www.nber.org/papers/w7613), [FinChaPS](https://data.mendeley.com/datasets/h9nb3bdntg/1).

## Reproducing it, and the safety net

```bash
python -m evaluation.pattern_benchmark --csv FinChaPS-1D.csv --part test    # recognition on textbook shapes (needs the dataset)
python -m evaluation.pattern_planted             # recognition in real-stock noise
python -m evaluation.signal_check                # does the stance predict returns
python -m evaluation.signal_components           # each number alone: direction, and risk
python -m evaluation.range_coverage              # does the typical monthly range hold
python -m evaluation.pattern_chance              # real stocks against shuffled prices
python -m evaluation.pattern_matched             # patterns against days with the same prior trend
python -m evaluation.pattern_cross_check         # our detector against an independent published-rules detector (slow, about 10 minutes)
python -m evaluation.end_to_end                  # 20 real questions through the live app
```

`tests/test_safety_net.py` runs automatically with the rest of the tests. It fails if recognition of planted patterns drops below a floor, if a flat chart starts raising false alarms, or if any of 12 realistic questions (run offline through the real router, analyst, conflict rules and fact checker) breaks a rule: a downtrend called bullish, a timing or volatility question getting a call, a one-stock question answered with a portfolio message, or a skipped ticker going unmentioned. The floors sit below today's scores, so they catch breakage and not small drift.
