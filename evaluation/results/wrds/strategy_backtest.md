# Strategy backtest: momentum and mean reversion against SPY and the equal-weight universe

Tickers (48): large: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, AMD, NFLX, DIS, BA, CAT; mid: AAL, RIG, ETSY, CLF, PBF, VIAV, ANF, MOS, AA, VFC, CROX, M, CAKE, GAP, DK; small: WHR, RH, JBLU, CPRI, CBRL, UAA, GT, KMT, BJRI, PZZA, ANDE, SBH, BLMN, GBX, SAH. Benchmark: SPY. Prices: WRDS extract via datalayer.wrds_extract.get_wrds_prices, 2016-12-01 to 2026-11-30, fetched 2026-12-03. Backtest days: 2017-12-05 to 2026-11-30 (2258 trading days); the first year of prices is used up by the 12-1 month return.

Method: on each rebalance day (last trading day of the week, month or quarter) rank the stocks that have a year of history and a full 63-day liquidity window by the score, using closes up to that day only; hold the top third in equal weight, bought at the next day's close; let weights drift until the next rebalance. Scores are the live analyst's: momentum = its momentum sub-analyst, reversal = its 3-day, 5-day and 1-month reversal sub-analyst, even blend = half each. Costs: each unit of turnover pays the stock's one-way cost for its liquidity tier that day (high 5 bps, mid 15 bps, low 40 bps; tier = 63-day average dollar volume percentile within the universe), times the cost multiplier. Sharpe ratios are annualised from daily returns with no risk-free rate subtracted; intervals are 95% circular block bootstrap (21-day blocks, 2000 draws). Max drawdown is on net returns, shown as the size of the fall from the running peak. Turnover is the share of the portfolio replaced per year (one-way). Share of eligible stock-days in each cost tier: 5 bps 33%, 15 bps 33%, 40 bps 33%.

Benchmark over the same days: SPY buy-and-hold Sharpe 0.78 (0.17 to 1.45), annual return +13.9%, max drawdown 33.7%.

## Whole universe, by rebalance frequency (costs at 1x the shared model)

| Strategy | Rebalance | Gross Sharpe (95% interval) | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return gross / net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---|---|---|---:|---:|---:|
| equal weight | weekly | 0.70 (0.02 to 1.39) | 0.68 (0.01 to 1.37) |  | -0.10 (-0.40 to +0.18) | +16.2% / +15.7% | 106% | 0.51% | 49.0% |
| momentum | weekly | 0.85 (0.20 to 1.54) | 0.67 (0.02 to 1.35) | -0.01 (-0.37 to +0.34) | -0.11 (-0.53 to +0.25) | +18.8% / +13.8% | 1174% | 4.96% | 34.3% |
| reversal | weekly | 0.50 (-0.17 to 1.23) | 0.14 (-0.52 to 0.83) | -0.54 (-0.83 to -0.28) | -0.64 (-1.05 to -0.27) | +11.8% / -0.8% | 2905% | 12.55% | 68.0% |
| even blend | weekly | 0.74 (0.08 to 1.45) | 0.43 (-0.21 to 1.11) | -0.25 (-0.57 to +0.05) | -0.35 (-0.73 to -0.01) | +17.0% / +8.0% | 2135% | 8.98% | 48.3% |
| equal weight | monthly | 0.68 (0.01 to 1.37) | 0.68 (0.00 to 1.36) |  | -0.10 (-0.41 to +0.18) | +15.7% / +15.5% | 55% | 0.26% | 48.0% |
| momentum | monthly | 1.00 (0.30 to 1.74) | 0.93 (0.25 to 1.68) | +0.26 (-0.07 to +0.60) | +0.16 (-0.21 to +0.50) | +22.9% / +21.2% | 406% | 1.78% | 38.7% |
| reversal | monthly | 0.44 (-0.23 to 1.12) | 0.33 (-0.33 to 1.00) | -0.34 (-0.57 to -0.12) | -0.44 (-0.84 to -0.10) | +9.3% / +5.7% | 819% | 3.64% | 60.2% |
| even blend | monthly | 0.72 (0.06 to 1.41) | 0.63 (-0.02 to 1.31) | -0.04 (-0.33 to +0.23) | -0.15 (-0.49 to +0.15) | +15.7% / +13.3% | 553% | 2.40% | 40.6% |
| equal weight | quarterly | 0.72 (0.05 to 1.40) | 0.72 (0.04 to 1.39) |  | -0.06 (-0.37 to +0.22) | +16.7% / +16.6% | 36% | 0.17% | 46.3% |
| momentum | quarterly | 0.88 (0.25 to 1.57) | 0.85 (0.22 to 1.54) | +0.14 (-0.19 to +0.46) | +0.08 (-0.27 to +0.39) | +20.1% / +19.3% | 175% | 0.76% | 37.1% |
| reversal | quarterly | 0.63 (-0.04 to 1.27) | 0.59 (-0.08 to 1.23) | -0.12 (-0.37 to +0.09) | -0.19 (-0.61 to +0.17) | +16.1% / +14.7% | 292% | 1.42% | 50.3% |
| even blend | quarterly | 0.87 (0.19 to 1.56) | 0.84 (0.16 to 1.53) | +0.12 (-0.14 to +0.39) | +0.06 (-0.30 to +0.37) | +21.2% / +20.2% | 230% | 1.02% | 45.9% |

## Cost sensitivity: net Sharpe at other cost levels

| Strategy | Rebalance | Gross | 0.5x costs | 1x costs | 2x costs |
|---|---|---:|---:|---:|---:|
| equal weight | weekly | 0.70 | 0.69 | 0.68 | 0.66 |
| equal weight | monthly | 0.68 | 0.68 | 0.68 | 0.67 |
| equal weight | quarterly | 0.72 | 0.72 | 0.72 | 0.71 |
| momentum | weekly | 0.85 | 0.76 | 0.67 | 0.49 |
| momentum | monthly | 1.00 | 0.96 | 0.93 | 0.87 |
| momentum | quarterly | 0.88 | 0.87 | 0.85 | 0.83 |
| reversal | weekly | 0.50 | 0.32 | 0.14 | -0.22 |
| reversal | monthly | 0.44 | 0.39 | 0.33 | 0.23 |
| reversal | quarterly | 0.63 | 0.61 | 0.59 | 0.55 |
| even blend | weekly | 0.74 | 0.59 | 0.43 | 0.12 |
| even blend | monthly | 0.72 | 0.68 | 0.63 | 0.55 |
| even blend | quarterly | 0.87 | 0.85 | 0.84 | 0.80 |

## Walk-forward: choosing the strategy without hindsight

The tables above compare nine strategies (three scores at three rebalance frequencies) over the same days they report on, so their best row is picked with hindsight. Here the pick is made the way it would be live. Each quarter (63 trading days) the strategy with the highest net Sharpe over the training days is chosen: every day from the backtest's first trade day up to a buffer before the quarter, with at least 252 trading days of training. The pick is traded through the quarter starting from the book the previous quarter ended with, so switching pays its turnover at each stock's cost tier, and each quarter opens with a rebalance to the pick. The quarters are back to back, so the stitched series is one account's out-of-sample record. The hindsight pick is the strategy with the best net Sharpe over the whole backtest, shown on the same days; so are equal weight and SPY. Intervals and costs as above.

### 3-month buffer (63 trading days)

Out-of-sample days: 2019-03-11 to 2026-11-30 (1943 trading days, 31 quarters). Picks: momentum monthly 21 of 31, even blend quarterly 9 of 31, reversal quarterly 1 of 31. Strategy changes: 8.

| Strategy | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Volatility | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---:|---:|---:|---:|---:|
| walk-forward pick | 0.86 (0.06 to 1.66) | +0.17 (-0.19 to +0.55) | +0.04 (-0.40 to +0.46) | +20.0% | 25.0% | 462% | 2.07% | 42.7% |
| hindsight pick (momentum monthly) | 0.95 (0.20 to 1.73) | +0.26 (-0.12 to +0.63) | +0.13 (-0.28 to +0.51) | +21.8% | 23.9% | 390% | 1.70% | 38.7% |
| equal weight monthly | 0.68 (-0.08 to 1.45) |  | -0.14 (-0.46 to +0.18) | +16.1% | 27.5% | 51% | 0.24% | 48.0% |
| SPY buy and hold | 0.82 (0.14 to 1.57) |  |  | +15.1% | 19.4% |  |  | 33.7% |

### 6-month buffer (126 trading days)

Out-of-sample days: 2019-06-10 to 2026-11-30 (1880 trading days, 30 quarters). Picks: momentum monthly 20 of 30, even blend quarterly 9 of 30, reversal quarterly 1 of 30. Strategy changes: 8.

| Strategy | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Volatility | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---:|---:|---:|---:|---:|
| walk-forward pick | 0.86 (0.06 to 1.67) | +0.15 (-0.22 to +0.50) | +0.05 (-0.43 to +0.46) | +20.5% | 25.6% | 473% | 2.19% | 42.7% |
| hindsight pick (momentum monthly) | 0.97 (0.22 to 1.77) | +0.26 (-0.12 to +0.65) | +0.16 (-0.29 to +0.55) | +22.7% | 24.1% | 395% | 1.74% | 38.7% |
| equal weight monthly | 0.71 (-0.05 to 1.47) |  | -0.10 (-0.45 to +0.22) | +17.2% | 27.7% | 51% | 0.25% | 48.0% |
| SPY buy and hold | 0.81 (0.14 to 1.55) |  |  | +15.0% | 19.6% |  |  | 33.7% |

## By cap segment (monthly rebalancing, costs at 1x)

Segment membership is point-in-time from the daily caps in the source (large at or above $10 billion, mid $2 to 10 billion, small $300 million to $2 billion).

| Segment | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus segment equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| large | equal weight | 20 | 0.88 (0.26 to 1.56) |  | +0.10 (-0.10 to +0.27) | +18.2% | 69% | 0.15% | 33.8% |
| large | momentum | 7 | 0.65 (0.03 to 1.30) | -0.22 (-0.59 to +0.12) | -0.12 (-0.54 to +0.23) | +14.1% | 558% | 0.97% | 34.1% |
| large | reversal | 7 | 0.55 (-0.06 to 1.24) | -0.32 (-0.62 to -0.03) | -0.23 (-0.57 to +0.09) | +11.9% | 800% | 1.31% | 47.7% |
| large | even blend | 7 | 0.77 (0.12 to 1.41) | -0.11 (-0.46 to +0.18) | -0.01 (-0.42 to +0.32) | +17.0% | 635% | 1.06% | 32.7% |
| mid | equal weight | 17 | 0.35 (-0.33 to 1.05) |  | -0.43 (-0.83 to -0.05) | +6.3% | 152% | 0.84% | 69.2% |
| mid | momentum | 6 | 0.63 (-0.07 to 1.34) | +0.28 (-0.04 to +0.62) | -0.15 (-0.64 to +0.35) | +17.1% | 437% | 2.67% | 65.7% |
| mid | reversal | 6 | 0.16 (-0.49 to 0.81) | -0.19 (-0.50 to +0.12) | -0.62 (-1.06 to -0.20) | -1.4% | 864% | 4.24% | 74.9% |
| mid | even blend | 6 | 0.27 (-0.39 to 0.95) | -0.08 (-0.37 to +0.23) | -0.51 (-0.95 to -0.04) | +3.2% | 632% | 3.31% | 71.5% |
| small | equal weight | 11 | 0.68 (0.02 to 1.32) |  | -0.09 (-0.66 to +0.37) | +19.8% | 189% | 1.70% | 56.4% |
| small | momentum | 4 | 0.52 (-0.10 to 1.17) | -0.16 (-0.50 to +0.21) | -0.25 (-0.82 to +0.26) | +13.6% | 469% | 4.26% | 67.3% |
| small | reversal | 4 | 0.35 (-0.34 to 0.98) | -0.33 (-0.70 to +0.00) | -0.43 (-1.08 to +0.11) | +6.1% | 859% | 7.17% | 58.3% |
| small | even blend | 4 | 0.27 (-0.38 to 0.91) | -0.41 (-0.73 to -0.09) | -0.51 (-1.13 to +0.04) | +2.9% | 672% | 5.45% | 66.1% |

## By liquidity tier (monthly rebalancing, costs at 1x)

Membership is point-in-time: on each rebalance day a stock belongs to the tier of its 63-day average dollar volume percentile within the whole universe that day (high: top third, mid: middle third, low: bottom third), the same tiers that set its trading cost, so every stock in a tier pays that tier's cost. A stock can move between tiers over the years; it is ranked within its tier only.

| Liquidity | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus liquidity equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| high | equal weight | 16 | 1.11 (0.49 to 1.80) |  | +0.33 (+0.11 to +0.54) | +25.3% | 59% | 0.09% | 33.9% |
| high | momentum | 5 | 1.04 (0.42 to 1.70) | -0.07 (-0.44 to +0.28) | +0.26 (-0.13 to +0.62) | +26.9% | 571% | 0.74% | 34.4% |
| high | reversal | 5 | 0.71 (0.10 to 1.39) | -0.40 (-0.74 to -0.05) | -0.06 (-0.45 to +0.31) | +17.3% | 822% | 0.99% | 47.8% |
| high | even blend | 5 | 0.87 (0.26 to 1.49) | -0.24 (-0.62 to +0.09) | +0.09 (-0.31 to +0.43) | +20.7% | 673% | 0.83% | 34.4% |
| mid | equal weight | 16 | 0.29 (-0.38 to 0.95) |  | -0.49 (-0.88 to -0.15) | +4.2% | 112% | 0.44% | 64.1% |
| mid | momentum | 5 | 0.39 (-0.27 to 1.08) | +0.11 (-0.27 to +0.47) | -0.38 (-0.91 to +0.10) | +7.8% | 466% | 1.54% | 51.6% |
| mid | reversal | 5 | 0.26 (-0.34 to 0.88) | -0.03 (-0.32 to +0.26) | -0.52 (-0.97 to -0.12) | +2.6% | 861% | 2.78% | 69.3% |
| mid | even blend | 5 | 0.45 (-0.19 to 1.11) | +0.16 (-0.19 to +0.50) | -0.33 (-0.83 to +0.09) | +9.9% | 593% | 2.02% | 53.3% |
| low | equal weight | 16 | 0.58 (-0.10 to 1.26) |  | -0.20 (-0.69 to +0.22) | +14.5% | 95% | 0.75% | 58.8% |
| low | momentum | 5 | 0.61 (-0.09 to 1.34) | +0.03 (-0.32 to +0.41) | -0.17 (-0.73 to +0.41) | +16.0% | 413% | 3.69% | 67.0% |
| low | reversal | 5 | 0.00 (-0.71 to 0.67) | -0.58 (-0.94 to -0.25) | -0.78 (-1.37 to -0.28) | -7.2% | 818% | 6.24% | 72.1% |
| low | even blend | 5 | 0.14 (-0.56 to 0.79) | -0.44 (-0.76 to -0.14) | -0.64 (-1.20 to -0.13) | -1.4% | 552% | 4.37% | 70.9% |

## Reading the tables

Net Sharpe above the equal-weight stocks of the same set, with the whole 95% interval of the difference above zero: none. Reliably below it: reversal (whole universe, weekly), reversal (whole universe, monthly), reversal (large, monthly), even blend (small, monthly), reversal (high liquidity, monthly), reversal (low liquidity, monthly), even blend (low liquidity, monthly). Reliably above SPY: none. An interval that spans zero means the backtest cannot tell the strategy from the benchmark over these years.

## Caveats

- Survivorship and look-ahead in the universe: every stock was picked in 2026 from today's market cap and trading volume, and the large caps are well-known names. Stocks that were delisted, acquired or went bankrupt over the ten years are missing, which flatters every long-only result here, and segment labels use today's cap (fallen stocks sit in small, winners in large).
- Momentum on today's winners: a ranking that buys what went up is helped most by a list built from what ended up large; the large-cap momentum result is the one most exposed to this.
- Many comparisons (three scores, three frequencies, four cost levels, four sets): a single interval that clears zero by a little is what chance alone would produce somewhere in a table this size.
- The walk-forward test removes hindsight from the choice among the nine strategies, not from the list of nine itself, nor from the universe: both were set after the team had seen the market of these years.
- Costs are assumptions (common/costs.py), not measured fills; there is no market impact beyond the tier cost, no borrowing (long only) and no taxes. The trade is at the next day's close after the signal.
- Sharpe ratios have no risk-free rate subtracted, which flatters every row, the benchmarks included, by about the average T-bill yield over volatility (roughly 0.1 here).
- Prices are dividend- and split-adjusted closes, so returns include dividends; dollar volume uses the close as traded.
