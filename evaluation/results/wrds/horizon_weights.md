# Horizon weights: should momentum and mean reversion be weighed by the user's horizon?

Tickers (48): AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, AMD, NFLX, DIS, BA, CAT, AAL, RIG, ETSY, CLF, PBF, VIAV, ANF, MOS, AA, VFC, CROX, M, CAKE, GAP, DK, WHR, RH, JBLU, CPRI, CBRL, UAA, GT, KMT, BJRI, PZZA, ANDE, SBH, BLMN, GBX, SAH. Prices: WRDS extract via datalayer.wrds_extract.get_wrds_prices, 2016-12-01 to 2026-09-30, fetched 2026-12-02. A sample every 5 trading days for each stock with a year of history; features are the live analyst's momentum and reversal scores from closes up to that day.

Target: the stock's forward return over the horizon minus the same-day average of the stocks in the set, so the fit asks which stocks beat the rest, not whether the market rose. Walk-forward: training starts with 504 trading days of samples and grows; an embargo of at least 63 trading days and never shorter than the forward window separates the last training day from the first test day, so no training label overlaps a test day; each test window is 63 trading days. Out-of-sample score: on each test date, the rank correlation across stocks between the score and the excess return, averaged over test dates; the 95% interval is a circular block bootstrap over test dates with blocks as long as the forward window.

## Pooled universe: out of sample

| Horizon | Forward days | Embargo days | Shortest train-test gap | Windows | Test dates | Fitted score | Momentum alone (live today) | Reversal alone | Windows with momentum coef > 0 | Adopted? |
|---|---:|---:|---:|---:|---:|---|---|---|---:|---|
| short | 21 | 63 | 70 | 27 | 324 | -0.013 (-0.055 to +0.029) | -0.017 (-0.062 to +0.029) | -0.013 (-0.040 to +0.013) | 96% | no |
| medium | 63 | 63 | 70 | 26 | 312 | -0.063 (-0.118 to -0.013) | -0.030 (-0.105 to +0.038) | -0.001 (-0.033 to +0.030) | 46% | no |
| long | 252 | 252 | 260 | 20 | 240 | -0.058 (-0.110 to -0.009) | +0.028 (-0.072 to +0.143) | -0.004 (-0.048 to +0.036) | 15% | no |

Test dates run from short: 2020-03-09 to 2026-08-12, medium: 2020-03-09 to 2026-05-15, long: 2020-12-07 to 2025-09-11.

## Pooled universe: full-sample fit

Coefficients are per unit of score (each score runs from -1 to 1) in forward excess return. t-statistics: naive OLS, and Driscoll-Kraay (Newey-West on the per-date sums, lags = forward window / sample step), which allows for overlapping windows and for stocks moving together.

| Horizon | Rows | Momentum coef | t naive | t HAC | Reversal coef | t naive | t HAC | Weights (momentum, reversal) | Durbin-Watson (mean per stock) | Breusch-Pagan p | Residual excess kurtosis |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| short | 21072 | +0.0001 | +0.07 | +0.04 | -0.0017 | -1.04 | -0.84 | (+0.05, -0.95) | 0.50 | 0.000 | 5.9 |
| medium | 20688 | -0.0022 | -0.86 | -0.32 | -0.0045 | -1.47 | -0.99 | (-0.33, -0.67) | 0.18 | 0.000 | 8.4 |
| long | 18864 | -0.0083 | -1.09 | -0.31 | -0.0267 | -2.93 | -1.83 | (-0.24, -0.76) | 0.07 | 0.000 | 29.5 |

## By cap segment (evidence only; the pooled fit decides)

| Segment | Horizon | Fitted score, out of sample | Momentum alone | Reversal alone | Full-sample weights (momentum, reversal) | t HAC (momentum, reversal) |
|---|---|---|---|---|---|---|
| large | short | -0.005 (-0.049 to +0.040) | -0.004 (-0.065 to +0.056) | -0.019 (-0.060 to +0.019) | (-0.10, -0.90) | (-0.23, -2.34) |
| large | medium | -0.056 (-0.127 to +0.011) | -0.017 (-0.124 to +0.082) | -0.018 (-0.060 to +0.026) | (-0.24, -0.76) | (-0.41, -1.75) |
| large | long | +0.042 (-0.100 to +0.160) | -0.054 (-0.212 to +0.145) | -0.005 (-0.046 to +0.036) | (-0.54, -0.46) | (-2.18, -2.46) |
| mid | short | -0.025 (-0.070 to +0.022) | +0.003 (-0.052 to +0.059) | -0.024 (-0.065 to +0.016) | (+0.73, +0.27) | (+0.55, +0.21) |
| mid | medium | -0.033 (-0.103 to +0.032) | -0.001 (-0.079 to +0.077) | -0.021 (-0.065 to +0.022) | (-0.07, -0.93) | (-0.01, -0.12) |
| mid | long | -0.061 (-0.169 to +0.057) | -0.062 (-0.175 to +0.056) | -0.005 (-0.047 to +0.038) | (+0.91, -0.09) | (+1.27, -0.16) |
| small | short | +0.067 (+0.019 to +0.113) | -0.072 (-0.120 to -0.023) | +0.030 (-0.008 to +0.070) | (-0.93, +0.07) | (-4.27, +0.35) |
| small | medium | +0.067 (+0.010 to +0.128) | -0.101 (-0.182 to -0.025) | +0.054 (+0.013 to +0.098) | (-0.91, +0.09) | (-3.50, +0.47) |
| small | long | +0.021 (-0.047 to +0.099) | -0.042 (-0.125 to +0.041) | +0.050 (+0.000 to +0.110) | (-0.54, +0.46) | (-1.08, +1.66) |

## Statistics checks

Stationarity (augmented Dickey-Fuller, per stock, on the sampled feature series; 5% level): momentum: unit root rejected for 62% of 48 stocks, median p 0.029; reversion: unit root rejected for 100% of 48 stocks, median p 0.000.

Multicollinearity: correlation between the two scores -0.28; VIF momentum 1.09, reversion 1.09. Sub-signal VIFs: trend 3.1, ret_6m 3.2, ret_12_1 2.1, near_high 2.5, macd 1.5, rev_3d 2.0, rev_5d 2.7, rev_1m 1.8.

## Decision

A horizon's fitted weights replace the analyst's momentum-only (1, 0) only if (1) the pooled out-of-sample rank correlation between the fitted score and the forward excess return has a 95% block-bootstrap interval entirely above zero, and (2) the fitted momentum weight is not negative. Rule 2 is there because the analyst's wording and its trend guard read a rising trend as bullish; a negative momentum weight would make it a contrarian analyst, which is a change of design and not a reweighting.

- short: not adopted, out-of-sample rank correlation -0.013, 95% interval -0.055 to +0.029, does not exclude zero. The analyst keeps momentum alone (1, 0).
- medium: not adopted, out-of-sample rank correlation -0.063 is negative (95% interval -0.118 to -0.013). The analyst keeps momentum alone (1, 0).
- long: not adopted, out-of-sample rank correlation -0.058 is negative (95% interval -0.110 to -0.009). The analyst keeps momentum alone (1, 0).

## Caveats

- Overlap: a year-long forward window spans about fifty samples, so the long horizon has only a handful of independent observations out of sample; its interval is wide for that reason.
- The universe is today's stocks chosen by today's cap and volume (see strategy/universe.py): survivorship and look-ahead bias. The target is relative to the same stocks, which removes the market's direction but not the selection.
- A significant full-sample t-statistic is not evidence the fit works going forward; only the out-of-sample row is. The coefficients change sign between windows when the relation is unstable, which is the non-stationarity that matters here, more than whether each feature series has a unit root.
- Momentum sub-signals overlap (trend, 6-month return, 12-1 month return and nearness to the high move together), which is why the analyst fits two summary scores and not eight sub-signals.
