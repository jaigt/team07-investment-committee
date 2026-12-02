# Strategy backtest: momentum and mean reversion against SPY and the equal-weight universe

Tickers (48): large: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, AMD, NFLX, DIS, BA, CAT; mid: AAL, RIG, ETSY, CLF, PBF, VIAV, ANF, MOS, AA, VFC, CROX, M, CAKE, GAP, DK; small: WHR, RH, JBLU, CPRI, CBRL, UAA, GT, KMT, BJRI, PZZA, ANDE, SBH, BLMN, GBX, SAH. Benchmark: SPY. Prices: Yahoo Finance via datalayer.prices.get_prices, 2016-12-05 to 2026-12-02, fetched 2026-12-02. Backtest days: 2017-12-07 to 2026-12-02 (2258 trading days); the first year of prices is used up by the 12-1 month return.

Method: on each rebalance day (last trading day of the week, month or quarter) rank the stocks that have a year of history and a full 63-day liquidity window by the score, using closes up to that day only; hold the top third in equal weight, bought at the next day's close; let weights drift until the next rebalance. Scores are the live analyst's: momentum = its momentum sub-analyst, reversal = its 3-day, 5-day and 1-month reversal sub-analyst, even blend = half each. Costs: each unit of turnover pays the stock's one-way cost for its liquidity tier that day (high 5 bps, mid 15 bps, low 40 bps; tier = 63-day average dollar volume percentile within the universe), times the cost multiplier. Sharpe ratios are annualised from daily returns with no risk-free rate subtracted; intervals are 95% circular block bootstrap (21-day blocks, 2000 draws). Max drawdown is on net returns, shown as the size of the fall from the running peak. Turnover is the share of the portfolio replaced per year (one-way). Share of eligible stock-days in each cost tier: 5 bps 33%, 15 bps 33%, 40 bps 33%.

Benchmark over the same days: SPY buy-and-hold Sharpe 0.78 (0.17 to 1.45), annual return +13.9%, max drawdown 33.7%.

## Whole universe, by rebalance frequency (costs at 1x the shared model)

| Strategy | Rebalance | Gross Sharpe (95% interval) | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return gross / net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---|---|---|---:|---:|---:|
| equal weight | weekly | 0.69 (0.03 to 1.37) | 0.68 (0.01 to 1.35) |  | -0.11 (-0.41 to +0.19) | +16.1% / +15.5% | 106% | 0.51% | 49.1% |
| momentum | weekly | 0.84 (0.19 to 1.52) | 0.66 (0.02 to 1.31) | -0.02 (-0.37 to +0.33) | -0.12 (-0.55 to +0.26) | +18.4% / +13.5% | 1174% | 4.94% | 34.3% |
| reversal | weekly | 0.50 (-0.18 to 1.20) | 0.14 (-0.52 to 0.78) | -0.54 (-0.83 to -0.29) | -0.64 (-1.05 to -0.27) | +11.6% / -0.9% | 2901% | 12.53% | 68.2% |
| even blend | weekly | 0.73 (0.05 to 1.43) | 0.42 (-0.25 to 1.10) | -0.25 (-0.58 to +0.04) | -0.36 (-0.74 to -0.02) | +16.7% / +7.8% | 2134% | 8.96% | 48.4% |
| equal weight | monthly | 0.68 (0.02 to 1.36) | 0.67 (0.01 to 1.35) |  | -0.11 (-0.41 to +0.19) | +15.6% / +15.3% | 55% | 0.26% | 48.0% |
| momentum | monthly | 0.98 (0.30 to 1.68) | 0.92 (0.24 to 1.62) | +0.25 (-0.07 to +0.59) | +0.14 (-0.24 to +0.49) | +22.6% / +20.9% | 408% | 1.78% | 38.7% |
| reversal | monthly | 0.44 (-0.24 to 1.09) | 0.34 (-0.34 to 0.97) | -0.34 (-0.55 to -0.12) | -0.44 (-0.82 to -0.10) | +9.5% / +5.8% | 826% | 3.68% | 60.3% |
| even blend | monthly | 0.72 (0.05 to 1.40) | 0.63 (-0.03 to 1.31) | -0.04 (-0.35 to +0.24) | -0.15 (-0.51 to +0.15) | +15.7% / +13.3% | 559% | 2.43% | 40.6% |
| equal weight | quarterly | 0.72 (0.06 to 1.38) | 0.71 (0.05 to 1.37) |  | -0.07 (-0.38 to +0.22) | +16.6% / +16.4% | 36% | 0.17% | 46.3% |
| momentum | quarterly | 0.87 (0.23 to 1.55) | 0.85 (0.21 to 1.52) | +0.14 (-0.20 to +0.46) | +0.07 (-0.28 to +0.38) | +19.9% / +19.1% | 176% | 0.76% | 37.1% |
| reversal | quarterly | 0.63 (-0.06 to 1.26) | 0.59 (-0.10 to 1.22) | -0.12 (-0.36 to +0.09) | -0.19 (-0.61 to +0.16) | +16.0% / +14.6% | 291% | 1.43% | 50.3% |
| even blend | quarterly | 0.86 (0.15 to 1.56) | 0.82 (0.13 to 1.53) | +0.11 (-0.15 to +0.38) | +0.04 (-0.29 to +0.36) | +20.9% / +19.9% | 230% | 1.02% | 45.9% |

## Cost sensitivity: net Sharpe at other cost levels

| Strategy | Rebalance | Gross | 0.5x costs | 1x costs | 2x costs |
|---|---|---:|---:|---:|---:|
| equal weight | weekly | 0.69 | 0.68 | 0.68 | 0.66 |
| equal weight | monthly | 0.68 | 0.68 | 0.67 | 0.66 |
| equal weight | quarterly | 0.72 | 0.71 | 0.71 | 0.70 |
| momentum | weekly | 0.84 | 0.75 | 0.66 | 0.47 |
| momentum | monthly | 0.98 | 0.95 | 0.92 | 0.86 |
| momentum | quarterly | 0.87 | 0.86 | 0.85 | 0.82 |
| reversal | weekly | 0.50 | 0.32 | 0.14 | -0.23 |
| reversal | monthly | 0.44 | 0.39 | 0.34 | 0.23 |
| reversal | quarterly | 0.63 | 0.61 | 0.59 | 0.55 |
| even blend | weekly | 0.73 | 0.58 | 0.42 | 0.11 |
| even blend | monthly | 0.72 | 0.67 | 0.63 | 0.54 |
| even blend | quarterly | 0.86 | 0.84 | 0.82 | 0.79 |

## Walk-forward: choosing the strategy without hindsight

The tables above compare nine strategies (three scores at three rebalance frequencies) over the same days they report on, so their best row is picked with hindsight. Here the pick is made the way it would be live. Each quarter (63 trading days) the strategy with the highest net Sharpe over the training days is chosen: every day from the backtest's first trade day up to a buffer before the quarter, with at least 252 trading days of training. The pick is traded through the quarter starting from the book the previous quarter ended with, so switching pays its turnover at each stock's cost tier, and each quarter opens with a rebalance to the pick. The quarters are back to back, so the stitched series is one account's out-of-sample record. The hindsight pick is the strategy with the best net Sharpe over the whole backtest, shown on the same days; so are equal weight and SPY. Intervals and costs as above.

### 3-month buffer (63 trading days)

Out-of-sample days: 2019-03-13 to 2026-12-02 (1943 trading days, 31 quarters). Picks: momentum monthly 23 of 31, even blend quarterly 6 of 31, reversal quarterly 2 of 31. Strategy changes: 4.

| Strategy | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Volatility | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---:|---:|---:|---:|---:|
| walk-forward pick | 0.82 (0.04 to 1.64) | +0.15 (-0.19 to +0.48) | +0.01 (-0.41 to +0.38) | +19.2% | 25.2% | 502% | 2.26% | 43.8% |
| hindsight pick (momentum monthly) | 0.93 (0.18 to 1.73) | +0.26 (-0.12 to +0.62) | +0.11 (-0.31 to +0.49) | +21.3% | 23.9% | 393% | 1.70% | 38.7% |
| equal weight monthly | 0.67 (-0.07 to 1.43) |  | -0.15 (-0.48 to +0.16) | +15.7% | 27.5% | 51% | 0.25% | 48.0% |
| SPY buy and hold | 0.82 (0.14 to 1.56) |  |  | +15.0% | 19.4% |  |  | 33.7% |

### 6-month buffer (126 trading days)

Out-of-sample days: 2019-06-12 to 2026-12-02 (1880 trading days, 30 quarters). Picks: momentum monthly 22 of 30, even blend quarterly 6 of 30, reversal quarterly 2 of 30. Strategy changes: 4.

| Strategy | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Volatility | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---:|---:|---:|---:|---:|
| walk-forward pick | 0.80 (-0.03 to 1.60) | +0.10 (-0.24 to +0.42) | -0.02 (-0.46 to +0.36) | +18.5% | 25.4% | 489% | 2.18% | 43.8% |
| hindsight pick (momentum monthly) | 0.96 (0.18 to 1.78) | +0.25 (-0.12 to +0.63) | +0.14 (-0.31 to +0.54) | +22.2% | 24.1% | 397% | 1.73% | 38.7% |
| equal weight monthly | 0.70 (-0.07 to 1.47) |  | -0.11 (-0.46 to +0.20) | +16.9% | 27.7% | 52% | 0.25% | 48.0% |
| SPY buy and hold | 0.82 (0.12 to 1.57) |  |  | +15.1% | 19.6% |  |  | 33.7% |

## By cap segment (monthly rebalancing, costs at 1x)

Segments are the fixed lists in data/universe.json, classified on 2026-12-02 by market cap (large at or above $10 billion, mid $2 to 10 billion, small $300 million to $2 billion). The liquidity tier, and so the cost, is still ranked within the whole universe.

| Segment | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus segment equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| large | equal weight | 18 | 1.13 (0.50 to 1.81) |  | +0.35 (+0.18 to +0.53) | +24.6% | 43% | 0.07% | 32.3% |
| large | momentum | 6 | 0.95 (0.34 to 1.61) | -0.18 (-0.57 to +0.16) | +0.17 (-0.22 to +0.51) | +22.4% | 543% | 0.82% | 32.6% |
| large | reversal | 6 | 0.75 (0.12 to 1.41) | -0.38 (-0.74 to -0.04) | -0.03 (-0.41 to +0.32) | +17.7% | 808% | 1.16% | 43.4% |
| large | even blend | 6 | 0.91 (0.29 to 1.54) | -0.22 (-0.61 to +0.10) | +0.13 (-0.27 to +0.46) | +21.0% | 638% | 0.91% | 36.0% |
| mid | equal weight | 15 | 0.62 (-0.06 to 1.29) |  | -0.16 (-0.62 to +0.26) | +16.7% | 63% | 0.34% | 67.7% |
| mid | momentum | 5 | 0.67 (-0.03 to 1.34) | +0.05 (-0.30 to +0.40) | -0.11 (-0.67 to +0.40) | +19.7% | 397% | 2.28% | 70.8% |
| mid | reversal | 5 | 0.43 (-0.24 to 1.07) | -0.19 (-0.52 to +0.10) | -0.35 (-0.86 to +0.11) | +9.5% | 839% | 4.25% | 63.8% |
| mid | even blend | 5 | 0.51 (-0.15 to 1.17) | -0.11 (-0.43 to +0.23) | -0.27 (-0.78 to +0.21) | +13.0% | 572% | 3.06% | 68.9% |
| small | equal weight | 15 | 0.19 (-0.48 to 0.83) |  | -0.59 (-1.04 to -0.21) | +0.8% | 53% | 0.35% | 58.8% |
| small | momentum | 5 | -0.25 (-0.94 to 0.41) | -0.43 (-0.73 to -0.12) | -1.03 (-1.52 to -0.60) | -12.9% | 364% | 2.12% | 79.8% |
| small | reversal | 5 | -0.01 (-0.67 to 0.62) | -0.19 (-0.45 to +0.07) | -0.79 (-1.32 to -0.34) | -7.2% | 808% | 5.06% | 73.0% |
| small | even blend | 5 | -0.19 (-0.85 to 0.45) | -0.38 (-0.68 to -0.09) | -0.97 (-1.47 to -0.53) | -10.9% | 543% | 3.30% | 70.9% |

## By liquidity tier (monthly rebalancing, costs at 1x)

Membership is point-in-time: on each rebalance day a stock belongs to the tier of its 63-day average dollar volume percentile within the whole universe that day (high: top third, mid: middle third, low: bottom third), the same tiers that set its trading cost, so every stock in a tier pays that tier's cost. A stock can move between tiers over the years; it is ranked within its tier only.

| Liquidity | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus liquidity equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| high | equal weight | 16 | 1.11 (0.48 to 1.78) |  | +0.33 (+0.12 to +0.54) | +25.3% | 58% | 0.09% | 33.9% |
| high | momentum | 5 | 1.04 (0.42 to 1.67) | -0.07 (-0.48 to +0.29) | +0.26 (-0.14 to +0.61) | +26.9% | 573% | 0.74% | 34.4% |
| high | reversal | 5 | 0.72 (0.07 to 1.43) | -0.39 (-0.74 to -0.04) | -0.06 (-0.43 to +0.30) | +17.5% | 831% | 1.00% | 47.8% |
| high | even blend | 5 | 0.87 (0.27 to 1.50) | -0.24 (-0.63 to +0.10) | +0.09 (-0.32 to +0.44) | +20.8% | 679% | 0.84% | 34.4% |
| mid | equal weight | 16 | 0.28 (-0.38 to 0.92) |  | -0.50 (-0.90 to -0.16) | +3.8% | 114% | 0.45% | 64.1% |
| mid | momentum | 5 | 0.36 (-0.31 to 1.04) | +0.08 (-0.30 to +0.45) | -0.42 (-0.96 to +0.07) | +6.7% | 474% | 1.57% | 51.7% |
| mid | reversal | 5 | 0.27 (-0.36 to 0.89) | -0.01 (-0.30 to +0.28) | -0.51 (-0.95 to -0.10) | +2.9% | 874% | 2.85% | 69.4% |
| mid | even blend | 5 | 0.43 (-0.24 to 1.07) | +0.15 (-0.20 to +0.50) | -0.35 (-0.84 to +0.07) | +9.2% | 597% | 2.02% | 53.3% |
| low | equal weight | 16 | 0.58 (-0.11 to 1.24) |  | -0.20 (-0.69 to +0.24) | +14.4% | 98% | 0.76% | 58.8% |
| low | momentum | 5 | 0.61 (-0.08 to 1.31) | +0.03 (-0.32 to +0.40) | -0.17 (-0.73 to +0.38) | +15.9% | 420% | 3.73% | 67.0% |
| low | reversal | 5 | -0.03 (-0.76 to 0.63) | -0.61 (-0.96 to -0.29) | -0.81 (-1.41 to -0.32) | -8.4% | 824% | 6.19% | 72.2% |
| low | even blend | 5 | 0.10 (-0.58 to 0.78) | -0.47 (-0.80 to -0.17) | -0.68 (-1.21 to -0.14) | -2.5% | 553% | 4.31% | 71.4% |

## Reading the tables

Net Sharpe above the equal-weight stocks of the same set, with the whole 95% interval of the difference above zero: none. Reliably below it: reversal (whole universe, weekly), reversal (whole universe, monthly), reversal (large, monthly), momentum (small, monthly), even blend (small, monthly), reversal (high liquidity, monthly), reversal (low liquidity, monthly), even blend (low liquidity, monthly). Reliably above SPY: none. An interval that spans zero means the backtest cannot tell the strategy from the benchmark over these years.

## Caveats

- Survivorship and look-ahead in the universe: every stock was picked in 2026 from today's market cap and trading volume, and the large caps are well-known names. Stocks that were delisted, acquired or went bankrupt over the ten years are missing, which flatters every long-only result here, and segment labels use today's cap (fallen stocks sit in small, winners in large).
- Momentum on today's winners: a ranking that buys what went up is helped most by a list built from what ended up large; the large-cap momentum result is the one most exposed to this.
- Many comparisons (three scores, three frequencies, four cost levels, four sets): a single interval that clears zero by a little is what chance alone would produce somewhere in a table this size.
- The walk-forward test removes hindsight from the choice among the nine strategies, not from the list of nine itself, nor from the universe: both were set after the team had seen the market of these years.
- Costs are assumptions (common/costs.py), not measured fills; there is no market impact beyond the tier cost, no borrowing (long only) and no taxes. The trade is at the next day's close after the signal.
- Sharpe ratios have no risk-free rate subtracted, which flatters every row, the benchmarks included, by about the average T-bill yield over volatility (roughly 0.1 here).
- Prices are dividend- and split-adjusted closes, so returns include dividends; dollar volume uses the close as traded.
