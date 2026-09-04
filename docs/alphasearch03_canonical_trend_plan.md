# AlphaSearch03: Canonical Trend Portfolio Plan

## Decision question

Can a small, fixed set of canonical trend rules produce a profitable,
benchmark-competitive long-only portfolio after approximate trading costs on
the available adjusted daily ticker history?

This is a new study, not a retry of AlphaSearch01. AlphaSearch01 searched
shallow cross-sectional formulas and failed proof. AlphaSearch03 tests explicit
trend hypotheses and an actual capital path. It remains research-only and
cannot change a scanner, portfolio, or live-trading behavior.

## Plain-language definitions

- **12-minus-1 momentum:** rank tickers by their return from approximately 12
  months ago to one month ago. Skipping the latest month avoids mixing the
  slower trend hypothesis with short-term reversal.
- **Next-open execution:** a signal calculated after a month-end close may
  first trade at the following global session's open.
- **Marked drawdown:** loss from a previous portfolio high measured on daily
  marked values, including still-open positions.
- **Contextual test:** a later period evaluated once, but not treated as clean
  proof because related results from that period were already seen elsewhere.

## Frozen source, population, and timing

- Source files are the linked adjusted daily OHLCV files for 2021–2025 under
  `shared/history`. Options, GEX, and financial statements are excluded.
- Grain is one `(ticker, trade_date)` row. A global session calendar determines
  every lag, entry, exit, and forward horizon; missing ticker sessions are not
  compressed into fake adjacent sessions.
- The source begins on 2021-07-22. A candidate needs 252 exact prior global
  sessions, so the usable strategy history begins during 2022.
- At each signal close, require close >= $5, trailing 20-session average dollar
  volume >= $10 million, current volume > 300,000 shares, and finite features.
  Exclude SPY, QQQ, and IWM from stock selection; SPY is the benchmark.
- Security type and exchange are absent. The population is therefore honestly
  described as liquid US-listed tickers and may include ETFs or other listed
  instruments, not a verified common-stock-only universe.
- Development/sanity period: 2022-07-22 through 2023-12-29.
- Frozen validation gate: 2024-01-02 through 2024-12-31.
- Conditional contextual test: 2025-01-02 through 2025-12-31.
- 2026 is excluded.

Related aggregation research has already exposed 2025–2026 trend-filter
outcomes. Consequently, 2025 is not labeled an independent holdout here. It may
be read once only if every 2024 gate passes, and even a pass remains
shadow-only pending genuinely prospective dates.

## Fixed signals and arms

The primary arm is fixed before results:

1. `mom_12_1`: rank `close[t-21] / close[t-252] - 1`; hold the top 100.

Four non-selecting diagnostic arms test whether the result depends on a nearby
canonical expression:

2. `mom_6_1`: rank `close[t-21] / close[t-126] - 1`.
3. `mom_12_1_above_sma200`: primary rank, restricted to close above its
   200-session simple moving average.
4. `multi_horizon`: average same-date percentile ranks of 21-, 63-, 126-, and
   12-minus-1-session returns.
5. `breakout_126`: rank close relative to the prior 126-session high.

These arms are reported, not searched. No arm may replace the primary based on
2024 or 2025 performance. There is no MCTS, parameter sweep, or Sharpe
optimization.

## Portfolio and cost contract

- Signal at each global month-end close; rebalance at the next global session
  open.
- Hold up to 100 names at equal target weight. An unavailable entry remains
  cash and is not replaced using future information.
- Mark positions daily at adjusted close. Carry the last observed mark across a
  missing session; if an exit open is unavailable, use the last observed mark
  and count the exception.
- Start with $100,000. Charge 5 bps per traded side: approximately 10 bps for a
  full portfolio replacement. Also report a doubled 10-bps-per-side
  sensitivity.
- Membership turnover is the replaced fraction of equal-weight target names.
  Reweighting caused by within-month price drift is not traded in this v1
  approximation, so costs are likely understated.
- Compare with SPY buy-and-hold over the identical dates, including 5 bps at
  entry and 5 bps at the measurement-period exit.

Report total/net return, CAGR, daily annualized volatility and Sharpe with zero
risk-free assumption, daily marked maximum drawdown, monthly hit rate,
turnover, holdings, cash caused by missing entries, and per-year results.

## Prediction and negative-control contract

For the primary score, calculate month-end cross-sectional Spearman IC against
the exact 21-session next-open-to-open return. Resample complete signal dates
for 2,000 fixed-seed bootstrap draws.

Run 200 fixed-seed negative controls. Each control permutes the primary rank
within the same month-end eligible population, selects 100 names, follows the
same next-open monthly holding schedule, and pays the same membership-turnover
cost. Every arm and control is registered before evaluation and receives one
completed, rejected, or errored terminal event in an append-only ledger.

## Frozen gate before reading 2025

Every item must pass on the primary arm and 2024 validation period:

1. Data quality: unique ticker-date keys; all required fields valid; at least
   500 eligible names on average; at least ten evaluable signal dates; combined
   missing entry/exit fraction <= 1%.
2. Prediction: mean monthly 21-session IC > 0 and its whole-date bootstrap 95%
   lower bound > 0.
3. Profitability: net total return > 0 after 5-bps-per-side costs.
4. Benchmark: net return exceeds SPY and marked maximum drawdown is no worse
   than SPY.
5. Null defense: primary net return exceeds the 95th percentile of the 200
   matched random-rank controls.

Failure of any gate stops the study before reading 2025. Passing all gates
allows one contextual 2025 evaluation under the unchanged primary definition;
it does not authorize trading.

## Economic mechanism and falsifiers

The mechanism is gradual information diffusion, slow institutional capital
movement, and investor underreaction. The one-month skip separates that claim
from short-term reversal.

The hypothesis is weakened or falsified if positive portfolio returns occur
without positive rank IC, are explained by a few untradeable names, disappear
after costs, fail to beat random-rank controls, reverse across 2023/2024, or
come entirely from general equity-market exposure without improving either SPY
return or drawdown.

## Limitations fixed before results

- Roughly 2.5 usable years before the contextual period cannot establish
  performance across many market regimes.
- Adjusted-price corporate-action and delisting-return semantics are not
  independently certified. Missing-exit counts must be visible.
- No point-in-time security-type, exchange, sector, or market-cap file exists.
- Equal weighting and membership-only costs are approximations. A passing
  result would require a separate execution/capacity study and prospective
  shadow observation.

## Required artifacts

- Source-quality record and monthly candidate panel.
- Fixed-arm selections, daily capital paths, metrics, monthly IC, bootstrap,
  control returns, complete append-only ledger, and gate decision.
- A durable report that names the exact population, dates, execution timing,
  costs, benchmarks, controls, caveats, and next action.
