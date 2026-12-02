# Strategy backtest: momentum and mean reversion against SPY and the equal-weight universe

Tickers (48): large: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, AMD, NFLX, DIS, BA, CAT; mid: AAL, RIG, ETSY, CLF, PBF, VIAV, ANF, MOS, AA, VFC, CROX, M, CAKE, GAP, DK; small: WHR, RH, JBLU, CPRI, CBRL, UAA, GT, KMT, BJRI, PZZA, ANDE, SBH, BLMN, GBX, SAH. Benchmark: SPY. Prices: WRDS extract via datalayer.wrds_extract.get_wrds_prices, 2016-12-01 to 2026-09-30, fetched 2026-12-02. Backtest days: 2017-12-05 to 2026-09-30 (2216 trading days); the first year of prices is used up by the 12-1 month return.

Method: on each rebalance day (last trading day of the week, month or quarter) rank the stocks that have a year of history and a full 63-day liquidity window by the score, using closes up to that day only; hold the top third in equal weight, bought at the next day's close; let weights drift until the next rebalance. Scores are the live analyst's: momentum = its momentum sub-analyst, reversal = its 3-day, 5-day and 1-month reversal sub-analyst, even blend = half each. Costs: each unit of turnover pays the stock's one-way cost for its liquidity tier that day (high 5 bps, mid 15 bps, low 40 bps; tier = 63-day average dollar volume percentile within the universe), times the cost multiplier. Sharpe ratios are annualised from daily returns with no risk-free rate subtracted; intervals are 95% circular block bootstrap (21-day blocks, 2000 draws). Max drawdown is on net returns, shown as the size of the fall from the running peak. Turnover is the share of the portfolio replaced per year (one-way). Share of eligible stock-days in each cost tier: 5 bps 33%, 15 bps 33%, 40 bps 33%.

Benchmark over the same days: SPY buy-and-hold Sharpe 0.82 (0.18 to 1.50), annual return +14.7%, max drawdown 33.7%.

## Whole universe, by rebalance frequency (costs at 1x the shared model)

| Strategy | Rebalance | Gross Sharpe (95% interval) | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return gross / net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---|---|---|---:|---:|---:|
| equal weight | weekly | 0.70 (0.01 to 1.41) | 0.69 (-0.01 to 1.39) |  | -0.13 (-0.44 to +0.17) | +16.4% / +15.9% | 106% | 0.51% | 49.0% |
| momentum | weekly | 0.84 (0.17 to 1.52) | 0.66 (-0.02 to 1.34) | -0.03 (-0.42 to +0.32) | -0.16 (-0.59 to +0.20) | +18.4% / +13.4% | 1174% | 4.95% | 34.3% |
| reversal | weekly | 0.54 (-0.16 to 1.27) | 0.18 (-0.51 to 0.89) | -0.51 (-0.79 to -0.24) | -0.64 (-1.07 to -0.22) | +13.2% / +0.5% | 2908% | 12.74% | 68.0% |
| even blend | weekly | 0.75 (0.09 to 1.44) | 0.43 (-0.22 to 1.09) | -0.25 (-0.59 to +0.05) | -0.38 (-0.78 to -0.04) | +17.1% / +8.1% | 2131% | 9.00% | 48.3% |
| equal weight | monthly | 0.69 (-0.01 to 1.38) | 0.68 (-0.02 to 1.37) |  | -0.14 (-0.45 to +0.17) | +15.9% / +15.6% | 55% | 0.26% | 48.0% |
| momentum | monthly | 1.01 (0.32 to 1.71) | 0.95 (0.27 to 1.64) | +0.26 (-0.07 to +0.60) | +0.13 (-0.25 to +0.49) | +23.2% / +21.5% | 403% | 1.78% | 38.7% |
| reversal | monthly | 0.44 (-0.24 to 1.14) | 0.34 (-0.34 to 1.02) | -0.34 (-0.58 to -0.12) | -0.48 (-0.88 to -0.13) | +9.5% / +5.8% | 818% | 3.63% | 60.2% |
| even blend | monthly | 0.71 (0.07 to 1.39) | 0.63 (-0.02 to 1.30) | -0.06 (-0.38 to +0.23) | -0.19 (-0.55 to +0.10) | +15.5% / +13.1% | 552% | 2.39% | 40.6% |
| equal weight | quarterly | 0.73 (0.02 to 1.42) | 0.72 (0.02 to 1.41) |  | -0.10 (-0.41 to +0.20) | +16.9% / +16.7% | 36% | 0.17% | 46.3% |
| momentum | quarterly | 0.90 (0.26 to 1.56) | 0.87 (0.23 to 1.54) | +0.15 (-0.19 to +0.48) | +0.05 (-0.31 to +0.37) | +20.4% / +19.7% | 173% | 0.75% | 37.1% |
| reversal | quarterly | 0.64 (-0.04 to 1.29) | 0.60 (-0.08 to 1.25) | -0.12 (-0.36 to +0.10) | -0.22 (-0.63 to +0.14) | +16.4% / +15.0% | 290% | 1.41% | 50.3% |
| even blend | quarterly | 0.86 (0.18 to 1.56) | 0.83 (0.15 to 1.52) | +0.11 (-0.16 to +0.37) | +0.01 (-0.33 to +0.34) | +21.0% / +20.0% | 226% | 1.00% | 45.9% |

## Cost sensitivity: net Sharpe at other cost levels

| Strategy | Rebalance | Gross | 0.5x costs | 1x costs | 2x costs |
|---|---|---:|---:|---:|---:|
| equal weight | weekly | 0.70 | 0.69 | 0.69 | 0.67 |
| equal weight | monthly | 0.69 | 0.69 | 0.68 | 0.67 |
| equal weight | quarterly | 0.73 | 0.72 | 0.72 | 0.71 |
| momentum | weekly | 0.84 | 0.75 | 0.66 | 0.47 |
| momentum | monthly | 1.01 | 0.98 | 0.95 | 0.88 |
| momentum | quarterly | 0.90 | 0.88 | 0.87 | 0.84 |
| reversal | weekly | 0.54 | 0.36 | 0.18 | -0.19 |
| reversal | monthly | 0.44 | 0.39 | 0.34 | 0.23 |
| reversal | quarterly | 0.64 | 0.62 | 0.60 | 0.56 |
| even blend | weekly | 0.75 | 0.59 | 0.43 | 0.12 |
| even blend | monthly | 0.71 | 0.67 | 0.63 | 0.54 |
| even blend | quarterly | 0.86 | 0.85 | 0.83 | 0.80 |

## By cap segment (monthly rebalancing, costs at 1x)

Segment membership is point-in-time from the daily caps in the source (large at or above $10 billion, mid $2 to 10 billion, small $300 million to $2 billion).

| Segment | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus segment equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| large | equal weight | 19 | 0.91 (0.23 to 1.60) |  | +0.10 (-0.09 to +0.27) | +19.2% | 69% | 0.15% | 33.8% |
| large | momentum | 6 | 0.75 (0.11 to 1.40) | -0.16 (-0.56 to +0.16) | -0.07 (-0.48 to +0.29) | +16.8% | 554% | 0.99% | 34.1% |
| large | reversal | 6 | 0.56 (-0.11 to 1.22) | -0.36 (-0.66 to -0.06) | -0.26 (-0.62 to +0.03) | +11.8% | 797% | 1.31% | 47.7% |
| large | even blend | 6 | 0.83 (0.18 to 1.50) | -0.08 (-0.44 to +0.23) | +0.02 (-0.38 to +0.36) | +18.8% | 637% | 1.09% | 32.7% |
| mid | equal weight | 18 | 0.35 (-0.34 to 1.06) |  | -0.47 (-0.88 to -0.06) | +6.2% | 154% | 0.85% | 69.2% |
| mid | momentum | 6 | 0.61 (-0.11 to 1.33) | +0.26 (-0.09 to +0.62) | -0.21 (-0.72 to +0.31) | +16.2% | 438% | 2.67% | 65.7% |
| mid | reversal | 6 | 0.15 (-0.50 to 0.83) | -0.20 (-0.52 to +0.12) | -0.66 (-1.12 to -0.21) | -1.8% | 861% | 4.21% | 74.9% |
| mid | even blend | 6 | 0.24 (-0.40 to 0.92) | -0.11 (-0.44 to +0.23) | -0.58 (-1.05 to -0.12) | +2.1% | 634% | 3.30% | 71.5% |
| small | equal weight | 11 | 0.66 (-0.02 to 1.31) |  | -0.15 (-0.71 to +0.34) | +18.9% | 191% | 1.71% | 56.4% |
| small | momentum | 4 | 0.45 (-0.25 to 1.12) | -0.21 (-0.57 to +0.13) | -0.37 (-0.98 to +0.17) | +10.4% | 474% | 4.18% | 67.3% |
| small | reversal | 4 | 0.35 (-0.30 to 1.00) | -0.31 (-0.70 to +0.04) | -0.47 (-1.15 to +0.07) | +6.1% | 860% | 7.19% | 58.3% |
| small | even blend | 4 | 0.25 (-0.42 to 0.88) | -0.42 (-0.75 to -0.11) | -0.57 (-1.22 to +0.01) | +1.9% | 670% | 5.39% | 66.1% |

## Reading the tables

Net Sharpe above the equal-weight stocks of the same set, with the whole 95% interval of the difference above zero: none. Reliably below it: reversal (whole universe, weekly), reversal (whole universe, monthly), reversal (large, monthly), even blend (small, monthly). Reliably above SPY: none. An interval that spans zero means the backtest cannot tell the strategy from the benchmark over these years.

## Caveats

- Survivorship and look-ahead in the universe: every stock was picked in 2026 from today's market cap and trading volume, and the large caps are well-known names. Stocks that were delisted, acquired or went bankrupt over the ten years are missing, which flatters every long-only result here, and segment labels use today's cap (fallen stocks sit in small, winners in large).
- Momentum on today's winners: a ranking that buys what went up is helped most by a list built from what ended up large; the large-cap momentum result is the one most exposed to this.
- Many comparisons (three scores, three frequencies, four cost levels, four sets): a single interval that clears zero by a little is what chance alone would produce somewhere in a table this size.
- Costs are assumptions (common/costs.py), not measured fills; there is no market impact beyond the tier cost, no borrowing (long only) and no taxes. The trade is at the next day's close after the signal.
- Sharpe ratios have no risk-free rate subtracted, which flatters every row, the benchmarks included, by about the average T-bill yield over volatility (roughly 0.1 here).
- Prices are dividend- and split-adjusted closes, so returns include dividends; dollar volume uses the close as traded.
