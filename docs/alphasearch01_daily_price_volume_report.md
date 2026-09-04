# AlphaSearch01: Daily Price/Volume Formula Tournament Report

## Decision

The development-only random-search tournament is complete, but **no candidate
is advanced and the 2025 holdout remains unopened**. The search exposed a
strong low-volatility/short-term-risk family, repeatedly expressed through
different formula ASTs. That is discovery evidence, not a novel alpha claim:
the formulas are highly redundant, the full-tournament statistical defenses and
matched negative controls have not yet run, and no implementation/cost study
exists.

## Frozen study and data quality

The plan was written before outcomes in
`docs/alphasearch01_daily_price_volume_plan.md`. The quality gate passed on a
2021-2025 adjusted daily OHLCV source: 21,007,054 raw rows, zero duplicate
ticker-dates, 1,117 global sessions, and 4,993,688 exact-session eligible panel
rows. Development is 2022-2024 (3,713,819 rows); 2025 (1,279,869 rows) is the
sealed holdout. Options data was not used.

## Tournament accounting

| Event | Count |
|---|---:|
| Registered attempts | 800 |
| Completed evaluations | 387 |
| Canonical duplicates rejected | 400 |
| Evaluation errors retained | 13 |
| Distinct canonical formulae | 400 |
| Metric records | 1,164 |
| Daily-IC records | 858,078 |

Every record is preserved in `artifacts/alphasearch01/experiments.sqlite`.
Thirteen errors were not silently resampled; they were formulas whose safe
arithmetic yielded no usable cross-section. A prior partial ledger that touched
holdout before the runner was corrected is quarantined in
`experiments_protocol_invalid.sqlite`; it was not reviewed or used.

## Development-only 5-session screen

| Direction | Completed | Mean formula IC | Best IC | Best top-minus-bottom return |
|---|---:|---:|---:|---:|
| Medium-horizon momentum | 105 | -0.0070 | 0.0331 | 0.00593 |
| Short-horizon reversal | 101 | -0.0155 | 0.0331 | 0.00553 |
| Price-volume participation | 96 | -0.0033 | 0.0191 | 0.00367 |
| Volatility/range state | 84 | not meaningful (non-finite arithmetic included) | 0.0331 | 0.00551 |

The highest-IC formulae are not independent discoveries. The leading examples
are `-price.volatility_20d`, `-cs_rank(price.volatility_20d)`, and
`-cs_zscore(price.volatility_20d)`; each has mean 5-session IC 0.03308 over
741 development dates, median IC 0.04624, positive IC on 56.14% of dates, and
top-minus-bottom return 0.00553. Other near-ties combine one-day return or
range with the same volatility feature.

## Interpretation

The result is consistent with a low-volatility / lower short-term-risk effect,
not evidence that the factory found several new alphas. The random grammar's
canonical-hash deduplication removed exact AST duplicates, but it cannot remove
monotonic or economically equivalent transformations. This is precisely why
signal/IC/return/AST diversity filtering must precede holdout inspection.

The available evidence does **not** establish a causal mechanism. Candidate
mechanisms to test, not assume, are compensation for bearing distress/lottery
risk and cross-sectional differences in risk appetite. Falsifiers include a
disappearing effect after volatility/sector controls, concentration in a small
set of volatile names, or a null-control tournament producing comparable best
IC.

## Required next steps before holdout

1. Implement four-axis diversity filtering (signal, daily IC, decile-return,
   and AST similarity) using only development data; retain predeclared
   representatives.
2. Run matched negative controls through the same directions and 800-trial
   budget; compare the discovery yield with the real-data tournament.
3. Calculate dependence-aware uncertainty, DSR, and CSCV/PBO on the complete
   ledgered tournament—not just finalists.
4. Only then evaluate the locked representatives once on 2025, followed by a
   separate turnover, costs, liquidity, and capacity study.

No live-trading, scanner, or capital-allocation behavior changed.
