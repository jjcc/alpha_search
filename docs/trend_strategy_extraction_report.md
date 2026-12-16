# Trend Strategy Extraction Report

Updated: 2026-09-04  
Decision: **no complete strategy passes; preserve 12-minus-1 momentum only as a signal**

## Technical summary

Two consecutive, frozen risk implementations were completed without opening
AlphaSearch03's sealed 2025 stage. Both reduced drawdown and remained
profitable, but neither converted the positive 12-minus-1 momentum evidence
into a strategy that passed return, risk-efficiency, data-quality, and matched-
control gates.

AlphaStrategy01 applied the exact 15% volatility target to the monthly top-100
momentum basket. In calendar 2024 it returned 16.4% at 10 bps per side and
15.5% at 25 bps, versus 34.7% for the same unscaled implementation and 23.2%
for SPY. It cut maximum drawdown from -19.1% to -10.8% and volatility from 32.3%
to 15.7%, but retained only 47.3% of unscaled return, slightly reduced Sharpe
from 1.09 to 1.05, and remained worse than SPY's -8.4% drawdown. The underlying
source also retained a 1.083% missing-entry/exit rate above the 0.5% gate.

AlphaStrategy02 tested standalone monthly SPY/SMA200 timing from June 2022
through December 2024. It returned 24.3% with -10.8% drawdown, versus 40.9% and
-17.0% for SPY buy-and-hold. The timing rule retained 59.5% of return, had lower
Sharpe (0.81 versus 0.90), and ranked at only the 50th percentile of 200 matched
state-permutation controls. It therefore reduced exposure rather than
demonstrating useful timing skill.

The clear conclusion is not that trend never works. The fixed stock momentum
rank had positive IC and beat all matched stock-selection controls in 2024.
The conclusion is narrower: the always-invested portfolio, the 15% volatility
overlay, and monthly SPY/SMA200 timing are not a completed strategy under the
predeclared standards.

## The volatility overlay reduced risk but discarded too much return

The 15% target behaved mechanically as intended. Across 30 signals its exposure
ranged from 34.4% to 76.9%, averaging 53.2%; average 2024 exposure was 47.5%.
That approximately halved both risk and return. Drawdown reduction was 43.4%,
comfortably above the 20% objective, and the primary beat all 200 volatility-
scaled random controls. Concentration was also acceptable: MSTR was the largest
positive contributor at only 3.73% of total positive gross contribution.

Four gates nevertheless failed: 70% return retention, Sharpe improvement,
drawdown no worse than SPY, and the 0.5% missing-price ceiling. Because the
target and lookback were chosen after related 2024 evidence existed, changing
15%, 63 sessions, or the portfolio size now would be outcome-driven tuning.

## Standalone market timing behaved like generic de-risking

The monthly SMA200 rule produced 23 long signals and eight cash signals. It
substantially reduced the 2022 drawdown but also missed much of the 2023
recovery. In 2024 all 12 signals were long, making the strategy identical to
buy-and-hold that year and providing no new defensive-state evidence.

Across the full 650-session window, the rule passed profitability, cost stress,
drawdown reduction, and state-coverage gates. It failed return retention,
Sharpe improvement, and matched controls. Half of the permuted state sequences
performed better, so the observed timing was not special within its own fixed
exposure budget.

## Scope, data, and definitions

- AlphaStrategy01 reuses saved AlphaSearch03 stock selections, controls, exact
  session prices, and source hashes through December 31, 2024.
- AlphaStrategy02 uses the exact-session SPY series from the same source and
  begins only after 200 observations exist, on June 1, 2022.
- All trades occur at the next session open after a month-end signal.
- Return is the change in the daily marked capital ledger after stated costs.
- Maximum drawdown is the worst daily decline from a prior equity peak.
- Return retention divides the risk-managed return by its positive unscaled or
  buy-and-hold comparator return.
- Control percentile is the fraction of 200 matched controls whose return did
  not exceed the tested strategy.

The studies are retrospective diagnostics on exposed history, not independent
proof. Their value is eliminating two plausible strategy implementations before
more research budget is spent.

## Methodology and integrity

AlphaStrategy01 calculates 63 exact equal-weight basket returns ending at each
signal close, annualizes their sample volatility, and fixes next-month exposure
at `min(1, 0.15 / volatility)`. Capital remains in cash otherwise. Transaction
costs are charged to actual changes in risky target notional. Every selected
stock's daily value, missing entry/exit, monthly exposure, and gross contribution
is saved.

AlphaStrategy02 calculates SPY's 200-session average at each month-end using no
future values. The next month is long only when the current close is above that
average. Its 200 controls permute the observed long/cash states across the same
dates, preserving the number of invested months, trade schedule, and costs.

Both corrected runs now have append-only SQLite experiment ledgers. Strategy01
contains 204 registered/completed trials (three fixed implementations, SPY, and
200 controls); Strategy02 contains 203 (two fixed implementations, SPY, and 200
controls). No attempted trial is represented only by a final summary row.

The first AlphaStrategy01 result was invalidated and preserved because its
reporting layer counted the same unavailable exit open twice. The corrected run
matches AlphaSearch03's 2024 total of one missing entry and 12 missing exits.
No substantive return, risk, exposure, or control result changed.

## Limitations and uncertainty

- The 2022-2024 dates were already exposed across related studies. These results
  can reject unattractive implementations but cannot establish fresh proof.
- Historical stock data lack authoritative point-in-time security type and
  complete terminal consideration. The 1.083% exception rate remains material.
- AlphaStrategy01's 2024 sample contains only the SPY-above-SMA200 state.
- AlphaStrategy02 spans only 31 monthly signals and one major bear-market phase.
- Cash earns zero in both studies, and taxes are excluded.
- Control tests defend the stated stock-selection and timing claims; they do not
  prove performance across unseen macro regimes.

## Recommended next steps

1. Stop tuning the 15% volatility target and 200-session timing threshold on
   the exposed dates.
2. Preserve 12-minus-1 momentum as a predictive feature, not a finished
   portfolio strategy.
3. Keep the AlphaSearch04 prospective engine dormant unless genuinely new
   evidence makes its 18-month observation cost worthwhile.
4. For the next equity study, build a genuinely point-in-time multivariate
   feature layer before fitting the frozen linear/rank baseline and GPU boosted
   ranker described in AlphaML01.
5. If the goal stays pure trend rather than stock selection, acquire a separate
   continuous futures/FX panel and test diversified time-series trend. That is
   conceptually different from retuning the rejected US-equity rules.

## Further questions

- Can filing accessions and vendor revision timestamps make the proposed
  fundamental-change features genuinely point-in-time?
- Is a continuous futures/FX source available with rolls, collateral returns,
  and execution fields?
- When a new evidence period exists, does momentum IC persist after neutralizing
  sector, beta, volatility, liquidity, and size?
