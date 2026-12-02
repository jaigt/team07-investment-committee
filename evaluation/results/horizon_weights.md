# Horizon weights: should momentum and mean reversion be weighed by the user's horizon?

Tickers (48): AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, AMD, NFLX, DIS, BA, CAT, AAL, RIG, ETSY, CLF, PBF, VIAV, ANF, MOS, AA, VFC, CROX, M, CAKE, GAP, DK, WHR, RH, JBLU, CPRI, CBRL, UAA, GT, KMT, BJRI, PZZA, ANDE, SBH, BLMN, GBX, SAH. Prices: Yahoo Finance via datalayer.prices.get_prices, 2016-12-02 to 2026-12-02, fetched 2026-12-02. A sample every 5 trading days for each stock with a year of history; features are the live analyst's momentum and reversal scores from closes up to that day.

Target: the stock's forward return over the horizon minus the same-day average of the stocks in the set, so the fit asks which stocks beat the rest, not whether the market rose. Walk-forward: training starts with 504 trading days of samples and grows; an embargo of at least 63 trading days and never shorter than the forward window separates the last training day from the first test day, so no training label overlaps a test day; each test window is 63 trading days. Out-of-sample score: on each test date, the rank correlation across stocks between the score and the excess return, averaged over test dates; the 95% interval is a circular block bootstrap over test dates with blocks as long as the forward window.

## Pooled universe: out of sample

| Horizon | Forward days | Embargo days | Shortest train-test gap | Windows | Test dates | Fitted score | Momentum alone (live today) | Reversal alone | Windows with momentum coef > 0 | Adopted? |
|---|---:|---:|---:|---:|---:|---|---|---|---:|---|
| short | 21 | 63 | 70 | 27 | 324 | -0.021 (-0.063 to +0.018) | -0.019 (-0.063 to +0.026) | +0.002 (-0.024 to +0.029) | 100% | no |
| medium | 63 | 63 | 70 | 27 | 324 | -0.077 (-0.130 to -0.029) | -0.030 (-0.100 to +0.032) | +0.007 (-0.021 to +0.033) | 37% | no |
| long | 252 | 252 | 260 | 20 | 240 | -0.069 (-0.128 to -0.016) | +0.029 (-0.069 to +0.141) | +0.002 (-0.035 to +0.035) | 15% | no |

Test dates run from short: 2020-03-10 to 2026-08-13, medium: 2020-03-10 to 2026-08-13, long: 2020-12-08 to 2025-09-12.

## Pooled universe: full-sample fit

Coefficients are per unit of score (each score runs from -1 to 1) in forward excess return. t-statistics: naive OLS, and Driscoll-Kraay (Newey-West on the per-date sums, lags = forward window / sample step), which allows for overlapping windows and for stocks moving together.

| Horizon | Rows | Momentum coef | t naive | t HAC | Reversal coef | t naive | t HAC | Weights (momentum, reversal) | Durbin-Watson (mean per stock) | Breusch-Pagan p | Residual excess kurtosis |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| short | 21504 | +0.0007 | +0.54 | +0.30 | +0.0004 | +0.22 | +0.18 | (+0.68, +0.32) | 0.51 | 0.000 | 5.7 |
| medium | 21072 | -0.0015 | -0.60 | -0.23 | -0.0003 | -0.11 | -0.07 | (-0.83, -0.17) | 0.18 | 0.000 | 10.1 |
| long | 19296 | -0.0057 | -0.75 | -0.21 | -0.0209 | -2.38 | -1.53 | (-0.21, -0.79) | 0.07 | 0.000 | 29.1 |

## By cap segment (evidence only; the pooled fit decides)

| Segment | Horizon | Fitted score, out of sample | Momentum alone | Reversal alone | Full-sample weights (momentum, reversal) | t HAC (momentum, reversal) |
|---|---|---|---|---|---|---|
| large | short | -0.009 (-0.054 to +0.037) | -0.001 (-0.060 to +0.054) | -0.017 (-0.059 to +0.023) | (-0.07, -0.93) | (-0.15, -2.04) |
| large | medium | -0.056 (-0.119 to +0.007) | -0.024 (-0.114 to +0.066) | -0.011 (-0.057 to +0.037) | (-0.33, -0.67) | (-0.48, -1.21) |
| large | long | +0.053 (-0.099 to +0.179) | -0.062 (-0.219 to +0.131) | -0.007 (-0.056 to +0.034) | (-0.53, -0.47) | (-2.23, -2.64) |
| mid | short | -0.004 (-0.044 to +0.037) | -0.001 (-0.054 to +0.052) | -0.003 (-0.042 to +0.036) | (+0.36, +0.64) | (+0.91, +1.72) |
| mid | medium | -0.040 (-0.105 to +0.022) | -0.007 (-0.085 to +0.064) | -0.004 (-0.047 to +0.032) | (+0.11, +0.89) | (+0.08, +0.80) |
| mid | long | -0.068 (-0.176 to +0.053) | -0.067 (-0.172 to +0.052) | +0.014 (-0.021 to +0.050) | (+0.78, +0.22) | (+1.32, +0.49) |
| small | short | +0.068 (+0.021 to +0.113) | -0.073 (-0.124 to -0.023) | +0.035 (-0.001 to +0.073) | (-0.88, +0.12) | (-3.58, +0.54) |
| small | medium | +0.060 (+0.003 to +0.119) | -0.089 (-0.170 to -0.009) | +0.049 (+0.013 to +0.085) | (-0.81, +0.19) | (-3.31, +1.16) |
| small | long | +0.032 (-0.016 to +0.095) | -0.031 (-0.114 to +0.052) | +0.058 (+0.014 to +0.103) | (-0.51, +0.49) | (-1.05, +1.73) |

## Statistics checks

Stationarity (augmented Dickey-Fuller, per stock, on the sampled feature series; 5% level): momentum: unit root rejected for 67% of 48 stocks, median p 0.030; reversion: unit root rejected for 100% of 48 stocks, median p 0.000.

Multicollinearity: correlation between the two scores -0.28; VIF momentum 1.09, reversion 1.09. Sub-signal VIFs: trend 3.1, ret_6m 3.2, ret_12_1 2.0, near_high 2.5, macd 1.5, rev_3d 2.2, rev_5d 2.8, rev_1m 1.9.

## Decision

A horizon's fitted weights replace the analyst's momentum-only (1, 0) only if (1) the pooled out-of-sample rank correlation between the fitted score and the forward excess return has a 95% block-bootstrap interval entirely above zero, and (2) the fitted momentum weight is not negative. Rule 2 is there because the analyst's wording and its trend guard read a rising trend as bullish; a negative momentum weight would make it a contrarian analyst, which is a change of design and not a reweighting.

- short: not adopted, out-of-sample rank correlation -0.021, 95% interval -0.063 to +0.018, does not exclude zero. The analyst keeps momentum alone (1, 0).
- medium: not adopted, out-of-sample rank correlation -0.077 is negative (95% interval -0.130 to -0.029). The analyst keeps momentum alone (1, 0).
- long: not adopted, out-of-sample rank correlation -0.069 is negative (95% interval -0.128 to -0.016). The analyst keeps momentum alone (1, 0).

## Caveats

- Overlap: a year-long forward window spans about fifty samples, so the long horizon has only a handful of independent observations out of sample; its interval is wide for that reason.
- The universe is today's stocks chosen by today's cap and volume (see strategy/universe.py): survivorship and look-ahead bias. The target is relative to the same stocks, which removes the market's direction but not the selection.
- A significant full-sample t-statistic is not evidence the fit works going forward; only the out-of-sample row is. The coefficients change sign between windows when the relation is unstable, which is the non-stationarity that matters here, more than whether each feature series has a unit root.
- Momentum sub-signals overlap (trend, 6-month return, 12-1 month return and nearness to the high move together), which is why the analyst fits two summary scores and not eight sub-signals.
