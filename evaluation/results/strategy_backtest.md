# Strategy backtest: momentum and mean reversion against SPY and the equal-weight universe

Tickers (48): large: AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, JPM, XOM, JNJ, PG, KO, WMT, AMD, NFLX, DIS, BA, CAT; mid: AAL, RIG, ETSY, CLF, PBF, VIAV, ANF, MOS, AA, VFC, CROX, M, CAKE, GAP, DK; small: WHR, RH, JBLU, CPRI, CBRL, UAA, GT, KMT, BJRI, PZZA, ANDE, SBH, BLMN, GBX, SAH. Benchmark: SPY. Prices: Yahoo Finance via datalayer.prices.get_prices, 2016-12-02 to 2026-12-02, fetched 2026-12-02. Backtest days: 2017-12-06 to 2026-12-02 (2259 trading days); the first year of prices is used up by the 12-1 month return.

Method: on each rebalance day (last trading day of the week, month or quarter) rank the stocks that have a year of history and a full 63-day liquidity window by the score, using closes up to that day only; hold the top third in equal weight, bought at the next day's close; let weights drift until the next rebalance. Scores are the live analyst's: momentum = its momentum sub-analyst, reversal = its 3-day, 5-day and 1-month reversal sub-analyst, even blend = half each. Costs: each unit of turnover pays the stock's one-way cost for its liquidity tier that day (high 5 bps, mid 15 bps, low 40 bps; tier = 63-day average dollar volume percentile within the universe), times the cost multiplier. Sharpe ratios are annualised from daily returns with no risk-free rate subtracted; intervals are 95% circular block bootstrap (21-day blocks, 2000 draws). Max drawdown is on net returns, shown as the size of the fall from the running peak. Turnover is the share of the portfolio replaced per year (one-way). Share of eligible stock-days in each cost tier: 5 bps 33%, 15 bps 33%, 40 bps 33%.

Benchmark over the same days: SPY buy-and-hold Sharpe 0.78 (0.16 to 1.43), annual return +14.0%, max drawdown 33.7%.

## Whole universe, by rebalance frequency (costs at 1x the shared model)

| Strategy | Rebalance | Gross Sharpe (95% interval) | Net Sharpe (95% interval) | Net minus equal weight (95% interval) | Net minus SPY (95% interval) | Annual return gross / net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---|---|---|---|---|---:|---:|---:|
| equal weight | weekly | 0.70 (0.02 to 1.39) | 0.68 (0.00 to 1.37) |  | -0.10 (-0.40 to +0.19) | +16.2% / +15.7% | 106% | 0.51% | 49.1% |
| momentum | weekly | 0.84 (0.17 to 1.52) | 0.66 (0.01 to 1.32) | -0.02 (-0.39 to +0.33) | -0.13 (-0.55 to +0.26) | +18.4% / +13.5% | 1174% | 4.95% | 34.3% |
| reversal | weekly | 0.51 (-0.19 to 1.20) | 0.14 (-0.54 to 0.80) | -0.54 (-0.83 to -0.28) | -0.64 (-1.05 to -0.26) | +11.8% / -0.7% | 2901% | 12.54% | 68.2% |
| even blend | weekly | 0.74 (0.07 to 1.43) | 0.42 (-0.23 to 1.11) | -0.25 (-0.57 to +0.04) | -0.36 (-0.73 to -0.01) | +16.8% / +7.9% | 2135% | 8.97% | 48.4% |
| equal weight | monthly | 0.69 (0.00 to 1.36) | 0.68 (-0.00 to 1.36) |  | -0.11 (-0.41 to +0.19) | +15.7% / +15.5% | 55% | 0.26% | 48.0% |
| momentum | monthly | 0.98 (0.30 to 1.69) | 0.92 (0.24 to 1.62) | +0.24 (-0.08 to +0.58) | +0.14 (-0.24 to +0.48) | +22.5% / +20.7% | 408% | 1.78% | 38.7% |
| reversal | monthly | 0.45 (-0.23 to 1.10) | 0.34 (-0.33 to 0.98) | -0.34 (-0.55 to -0.13) | -0.44 (-0.82 to -0.10) | +9.6% / +5.9% | 827% | 3.67% | 60.3% |
| even blend | monthly | 0.72 (0.06 to 1.39) | 0.63 (-0.02 to 1.30) | -0.04 (-0.34 to +0.23) | -0.15 (-0.50 to +0.14) | +15.7% / +13.3% | 560% | 2.42% | 40.6% |
| equal weight | quarterly | 0.72 (0.04 to 1.39) | 0.71 (0.04 to 1.39) |  | -0.07 (-0.38 to +0.23) | +16.7% / +16.5% | 36% | 0.17% | 46.3% |
| momentum | quarterly | 0.87 (0.23 to 1.53) | 0.84 (0.20 to 1.50) | +0.13 (-0.20 to +0.45) | +0.06 (-0.29 to +0.38) | +19.8% / +19.0% | 175% | 0.76% | 37.1% |
| reversal | quarterly | 0.63 (-0.05 to 1.27) | 0.59 (-0.09 to 1.23) | -0.12 (-0.36 to +0.09) | -0.19 (-0.61 to +0.17) | +16.1% / +14.7% | 292% | 1.42% | 50.3% |
| even blend | quarterly | 0.86 (0.16 to 1.56) | 0.83 (0.13 to 1.52) | +0.11 (-0.15 to +0.38) | +0.04 (-0.30 to +0.36) | +20.9% / +19.9% | 231% | 1.02% | 45.9% |

## Cost sensitivity: net Sharpe at other cost levels

| Strategy | Rebalance | Gross | 0.5x costs | 1x costs | 2x costs |
|---|---|---:|---:|---:|---:|
| equal weight | weekly | 0.70 | 0.69 | 0.68 | 0.66 |
| equal weight | monthly | 0.69 | 0.68 | 0.68 | 0.67 |
| equal weight | quarterly | 0.72 | 0.72 | 0.71 | 0.71 |
| momentum | weekly | 0.84 | 0.75 | 0.66 | 0.48 |
| momentum | monthly | 0.98 | 0.95 | 0.92 | 0.86 |
| momentum | quarterly | 0.87 | 0.86 | 0.84 | 0.82 |
| reversal | weekly | 0.51 | 0.32 | 0.14 | -0.22 |
| reversal | monthly | 0.45 | 0.39 | 0.34 | 0.23 |
| reversal | quarterly | 0.63 | 0.61 | 0.59 | 0.55 |
| even blend | weekly | 0.74 | 0.58 | 0.42 | 0.11 |
| even blend | monthly | 0.72 | 0.68 | 0.63 | 0.55 |
| even blend | quarterly | 0.86 | 0.84 | 0.83 | 0.79 |

## By cap segment (monthly rebalancing, costs at 1x)

Segments are the fixed lists in data/universe.json, classified on 2026-12-02 by market cap (large at or above $10 billion, mid $2 to 10 billion, small $300 million to $2 billion). The liquidity tier, and so the cost, is still ranked within the whole universe.

| Segment | Strategy | Stocks held | Net Sharpe (95% interval) | Net minus segment equal weight (95% interval) | Net minus SPY (95% interval) | Annual return net | Turnover per year | Cost drag per year | Max drawdown |
|---|---|---:|---|---|---|---:|---:|---:|---:|
| large | equal weight | 18 | 1.13 (0.49 to 1.82) |  | +0.35 (+0.17 to +0.53) | +24.7% | 43% | 0.07% | 32.3% |
| large | momentum | 6 | 0.95 (0.34 to 1.60) | -0.19 (-0.57 to +0.16) | +0.16 (-0.21 to +0.50) | +22.5% | 543% | 0.82% | 32.6% |
| large | reversal | 6 | 0.76 (0.14 to 1.41) | -0.38 (-0.73 to -0.03) | -0.03 (-0.40 to +0.33) | +17.8% | 808% | 1.16% | 43.4% |
| large | even blend | 6 | 0.92 (0.30 to 1.55) | -0.22 (-0.62 to +0.11) | +0.13 (-0.26 to +0.47) | +21.2% | 638% | 0.91% | 36.0% |
| mid | equal weight | 15 | 0.62 (-0.05 to 1.31) |  | -0.16 (-0.60 to +0.25) | +16.9% | 63% | 0.34% | 67.7% |
| mid | momentum | 5 | 0.66 (-0.04 to 1.33) | +0.04 (-0.32 to +0.39) | -0.12 (-0.68 to +0.38) | +19.3% | 397% | 2.27% | 70.8% |
| mid | reversal | 5 | 0.43 (-0.22 to 1.09) | -0.20 (-0.52 to +0.10) | -0.36 (-0.85 to +0.10) | +9.5% | 839% | 4.25% | 63.8% |
| mid | even blend | 5 | 0.51 (-0.15 to 1.18) | -0.11 (-0.41 to +0.21) | -0.27 (-0.76 to +0.21) | +12.9% | 570% | 3.05% | 68.9% |
| small | equal weight | 15 | 0.19 (-0.48 to 0.83) |  | -0.59 (-1.04 to -0.20) | +1.0% | 53% | 0.35% | 58.8% |
| small | momentum | 5 | -0.25 (-0.93 to 0.40) | -0.44 (-0.74 to -0.14) | -1.03 (-1.53 to -0.60) | -13.0% | 363% | 2.12% | 79.8% |
| small | reversal | 5 | 0.01 (-0.66 to 0.64) | -0.18 (-0.43 to +0.08) | -0.77 (-1.28 to -0.34) | -6.5% | 812% | 5.12% | 73.0% |
| small | even blend | 5 | -0.19 (-0.84 to 0.45) | -0.38 (-0.68 to -0.09) | -0.97 (-1.47 to -0.53) | -10.9% | 542% | 3.30% | 70.9% |

## Reading the tables

Net Sharpe above the equal-weight stocks of the same set, with the whole 95% interval of the difference above zero: none. Reliably below it: reversal (whole universe, weekly), reversal (whole universe, monthly), reversal (large, monthly), momentum (small, monthly), even blend (small, monthly). Reliably above SPY: none. An interval that spans zero means the backtest cannot tell the strategy from the benchmark over these years.

## Caveats

- Survivorship and look-ahead in the universe: every stock was picked in 2026 from today's market cap and trading volume, and the large caps are well-known names. Stocks that were delisted, acquired or went bankrupt over the ten years are missing, which flatters every long-only result here, and segment labels use today's cap (fallen stocks sit in small, winners in large).
- Momentum on today's winners: a ranking that buys what went up is helped most by a list built from what ended up large; the large-cap momentum result is the one most exposed to this.
- Many comparisons (three scores, three frequencies, four cost levels, four sets): a single interval that clears zero by a little is what chance alone would produce somewhere in a table this size.
- Costs are assumptions (common/costs.py), not measured fills; there is no market impact beyond the tier cost, no borrowing (long only) and no taxes. The trade is at the next day's close after the signal.
- Sharpe ratios have no risk-free rate subtracted, which flatters every row, the benchmarks included, by about the average T-bill yield over volatility (roughly 0.1 here).
- Prices are dividend- and split-adjusted closes, so returns include dividends; dollar volume uses the close as traded.
