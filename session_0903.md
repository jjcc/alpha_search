# Alpha Research Factory Session Recovery — 2026-09-03

This file is the durable recovery point if the chat history disappears. The
working repository is `/home/jchen/workspaces/alpha_search`.

## User objective

Build an offline alpha-research factory that distinguishes hypothesis discovery
from proof and signal prediction from portfolio monetisation. Required defenses
include typed canonical formulas, deterministic random search before MCTS, an
append-only ledger recording every attempt including rejections/errors,
cross-sectional IC and decile evaluation, diversity filtering, negative
controls, DSR and CSCV/PBO, economic mechanisms and falsifiers, and explicit
cost/capacity analysis before any forward use. No live trading is authorized.

The linked data folder is `shared/history`. Options data is incomplete and is
excluded. The sister project `/home/jchen/workspaces/aggregation` supplies
point-in-time, exact-session, frozen-plan, next-open, capital-ledger, and report
conventions but is not silently used as an input source.

## Implemented factory foundation

- Typed, immutable canonical formula ASTs and SHA-256 hashes.
- Bounded complexity/lookback and safe arithmetic.
- Deterministic fixed-budget random formula generation.
- Append-only SQLite event ledger with registration followed by exactly one
  completed, rejected, or errored event.
- Causal daily price/volume panel construction with exact global-session lags
  and labels.
- Daily cross-sectional Spearman IC, decile returns/spreads, horizon decay,
  diversity filtering, HAC uncertainty, DSR, and CSCV/PBO.
- Matched within-date label and feature permutations using the same formula
  sequence and budget as the real tournament.
- Strict proof summarizer that validates ledger cardinality and exact
  `(seed, ordinal) -> formula hash` parity.

## AlphaSearch01 — completed discovery tournament

Plan: `docs/alphasearch01_daily_price_volume_plan.md`

Report: `docs/alphasearch01_daily_price_volume_report.md`

Data:

- Adjusted daily OHLCV files for 2021–2025.
- 21,007,054 raw rows, zero duplicate ticker-date keys.
- 4,993,688 exact-session eligible panel rows.
- Development: 2022–2024, 3,713,819 rows and 741 dates.
- 2025 was reserved and not used by the valid tournament.

Tournament:

- 800 registered attempts.
- 387 completed formula evaluations.
- 400 canonical duplicates rejected.
- 13 evaluation errors retained.
- Best five-session development IC approximately 0.03308, primarily a
  low-volatility effect.

The result was discovery evidence only. Similar transformations repeatedly
expressed the same effect.

## AlphaSearch02 — completed proof stage

Frozen plan: `docs/alphasearch02_proof_plan.md`

Final report: `docs/alphasearch02_proof_report.md`

Machine decision: `artifacts/alphasearch02/proof_summary.json`

Both clean controls exactly replayed the 800 real formula attempts. Every real
and control ledger contains 800 registrations, 387 completed trials, 400
duplicate rejections, and 13 errors. Formula-sequence differences were zero.

Results:

- Diversity screen: 89 eligible formulas reduced to four representatives.
- Real best IC: 0.033078.
- Label-permutation best IC: 0.001099.
- Feature-permutation best IC: 0.001480.
- Real positive-IC/positive-spread count: 89.
- Label-permutation positive count: 120.
- Feature-permutation positive count: 156.
- Best representative DSR probability: 0.08115 versus required 0.95.
- Eight-block, 70-split CSCV PBO: 0.24286 versus maximum 0.20.

Decision: **`stop_holdout_sealed`**. AlphaSearch02 failed its negative-control,
DSR, and PBO gates. No formula advanced to forward testing, cost/capacity
analysis, a scanner, or trading.

An invalid concurrent label-control run is preserved under
`artifacts/alphasearch02/label_permutation/invalid_concurrent_run/` and is
excluded from all findings.

All 11 tests passed after AlphaSearch02, and all modules compiled. SQLite
connection handling was corrected so the suite also passes with
`ResourceWarning` promoted to an error.

## Why this does not reject trend following generally

AlphaSearch01 searched shallow cross-sectional daily stock formulas. It did not
faithfully implement canonical 12-minus-1-month stock momentum, monthly
next-open portfolio formation, long/cash moving-average strategies,
volatility-scaled multi-horizon trend, or diversified futures trend following.
The failure rejects that particular random formula search, not every trend
strategy.

External evidence reviewed in the chat:

- Long-run diversified time-series trend evidence is strongest across futures,
  currencies, bonds, commodities, and equity indices.
- The canonical academic stock momentum construction ranks roughly months
  2–12, deliberately skipping the latest month.
- Trend strategies can experience large and prolonged drawdowns and are not
  continuously profitable.

## Related aggregation evidence reviewed before AlphaSearch03

`aggregation/new_approach/doc/newsub01_trending_filter_value_report.md` already
evaluated 2025–2026 trend-filter outcomes. It found no replacement screen that
passed all frozen gates, but found that performance conditions carried the
incumbent screen's convexity while its moving-average conditions added little
as a filter.

Because those 2025–2026 outcomes are already known in the sister project, 2025
cannot honestly be treated as a pristine independent proof period for a newly
designed trend study. It can only be a contextual out-of-sample check.

## AlphaSearch03 — completed

Frozen plan: `docs/alphasearch03_canonical_trend_plan.md`

Configuration: `config/alphasearch03_canonical_trend.json`

Implementation started in:

- `src/alpha_research/canonical_trend.py`
- `tests/test_canonical_trend.py`

Decision question: can a fixed canonical trend rule produce a profitable,
benchmark-competitive long-only portfolio after approximate costs?

Primary arm, frozen before results:

- `mom_12_1`: rank `close[t-21] / close[t-252] - 1`, select top 100.

Diagnostic arms that cannot replace the primary after seeing results:

- 6-minus-1 momentum.
- 12-minus-1 momentum restricted to close above SMA200.
- Fixed multi-horizon rank ensemble.
- 126-session breakout rank.

Portfolio contract:

- Month-end signal, following-session-open rebalance.
- Up to 100 equal-weight liquid tickers.
- Close >= $5, 20-session average dollar volume >= $10M, volume > 300k,
  and 252 exact prior global sessions.
- $100,000 starting capital.
- 5 bps per traded side; doubled-cost sensitivity.
- Daily marked capital and drawdown.
- SPY buy-and-hold benchmark over identical dates.
- 200 matched fixed-seed random-rank controls.
- Monthly cross-sectional 21-session next-open IC with 2,000 whole-date
  bootstrap draws.

Periods:

- Development/sanity: 2022-07-22 through 2023-12-29.
- Frozen validation: calendar 2024.
- Conditional contextual test: calendar 2025, read only if every 2024 gate
  passes.
- 2026 excluded.

Every 2024 gate had to pass before reading 2025:

1. Data quality and coverage pass; at least 500 eligible tickers on average,
   at least ten IC dates, and <=1% missing entries/exits.
2. Mean monthly IC and its bootstrap 95% lower bound are positive.
3. Net portfolio return is positive.
4. Net return beats SPY and marked drawdown is no worse than SPY.
5. Primary return exceeds the 95th percentile of 200 matched random controls.

Final 2024 result:

- Primary net return: +35.48% versus +23.24% for SPY.
- Primary maximum drawdown: -19.09% versus -8.41% for SPY.
- Primary annualized volatility: 32.25% versus 12.59% for SPY.
- Primary zero-rate Sharpe: 1.10 versus 1.72 for SPY.
- Mean monthly 21-session IC: 0.07463 across ten evaluable dates.
- Whole-date bootstrap 95% IC interval: [0.00600, 0.14485].
- Primary return exceeded all 200 matched random controls; control p95 was
  +13.21%.
- 13 execution exceptions across 1,200 validation slots (1.083%), just above
  the 1% ceiling.

Decision: **`stop_before_contextual_2025`**. The prediction, net-return,
benchmark-return, and matched-control gates passed. The maximum-drawdown and
execution-coverage gates failed. Because the contract required every gate, the
study did not read 2025 and did not authorize trading.

Final artifacts:

- `docs/alphasearch03_canonical_trend_report.md`
- `artifacts/alphasearch03/stage_one/stage_one_summary.json`
- `artifacts/alphasearch03/stage_one/experiments.sqlite`
- `artifacts/alphasearch03/report/report.html`
- `artifacts/alphasearch03/report/artifact.json`

The final ledger has 205 registered and 205 completed terminal events: five
fixed arms plus 200 controls. All four source-file hashes and the implementation
hash are persisted. Two invalidated audit replays are preserved under
`artifacts/alphasearch03/stage_one_invalid_*`; neither contributes to the final
result. The full repository test suite passes (15 tests).

## AlphaSearch04 — next prospective protocol

Frozen plan: `docs/alphasearch04_prospective_risk_managed_trend_plan.md`

The next study keeps the 12-minus-1 stock rank and tests a fixed 15% realized-
volatility exposure cap against the unscaled portfolio, SPY, and 200 matched
controls. It is prospective because 2024–2026 outcomes are already exposed.
The earliest possible signal is 2026-09-30, and the evidence clock cannot start
until point-in-time security type, listing status, delisting/cash-merger returns,
adjustment semantics, and source-arrival timestamps are available.

Implemented readiness and shadow-account components:

- `config/alphasearch04_prospective_risk_managed_trend.json`
- `config/alphasearch04_data_readiness.json`
- `src/alpha_research/prospective_trend.py`
- `tests/test_prospective_trend.py`
- `artifacts/alphasearch04/readiness.json`
- `scripts/audit_alphasearch04_data.py`
- `artifacts/alphasearch04/data_readiness_audit.json`
- `artifacts/alphasearch04/prospective_events.sqlite`
- `docs/alphasearch04_data_readiness_and_implementation_report.md`
- `docs/alphaml01_gpu_methodology_review.md`

Current machine decision: **`blocked_data_prerequisites`**. The guard confirms
that only the exact global-session calendar is presently documented; five data
requirements remain missing. The 18,634,885-row source audit found zero
duplicate ticker-date keys and 212 invalid OHLCV rows, but no historical
security master, listing intervals, delisting/cash-merger return fields,
adjustment specification, or source-arrival timestamps. The newest market row
is 2026-07-22, so the frozen earliest 2026-09-30 signal cannot be formed from the
current snapshot.

The code now constructs the strict 63-return selected-basket volatility series,
keeps incomplete estimates or unavailable new entries in cash, reserves costs
without leverage, and refuses implicit stale exit marks. The prospective event
store is append-only, hash chained, and uniqueness-constrained; the real ledger
exists and intentionally contains zero observations while readiness is false.
The full repository suite passes 29 tests after the reference-data contract
checks were added.

GPU/ML direction: use no supervised ML on the current exposed snapshot. After
the data gate and a substantially longer or independent history are available,
the preferred AlphaML01 candidate is GPU histogram-boosted cross-sectional
ranking over point-in-time fundamental change, residual/sector-relative
momentum, and fixed risk/liquidity controls, with full-tournament controls, DSR,
CSCV/PBO, date-block validation, and a separate capital ledger. The current
Codex environment has CPU LightGBM 4.7.0 but does not expose the user's GPU.

## Hypothesis index

Authoritative registry: `docs/HYPOTHESIS_INDEX.md`

Machine-readable registry: `artifacts/hypothesis_index/hypothesis_index.json`

Portable report: `artifacts/hypothesis_index/report.html`

The current index contains 16 named hypotheses:

- 1 signal with evidence worth continuing: canonical 12-minus-1 momentum.
- 1 priority next protocol with no outcome yet: 15% volatility-scaled momentum.
- 3 research-only watchlist items: low volatility, low-range/weak-winner, and
  multi-horizon momentum.
- 6 implementations rejected as tested: generic momentum grammar, short
  reversal, relative-volume participation, stock-level SMA200 eligibility,
  six-minus-1 momentum, and 126-session breakout as a return alpha.
- 5 untested or blocked directions: market-index SMA timing, RSI, emergence/
  sector relative strength, diversified futures trend, and options/GEX.

“Rejected as tested” means no decision-grade edge or no solution to the stated
problem under the frozen implementation. It does not claim the true population
effect is exactly zero. Reopening requires a materially new mechanism, target,
point-in-time dataset, or genuinely unexposed evidence period.

## Current continuation instructions

1. Preserve AlphaSearch03 as a failed all-gates decision; do not open its 2025
   contextual stage or retune it on 2024.
2. Satisfy AlphaSearch04's data prerequisites before starting its prospective
   evidence clock.
3. Implement the risk-scaled shadow ledger and synthetic/as-of tests without
   using exposed dates to choose thresholds.
4. Begin prospective observation only on a complete future month-end; require
   at least 18 rebalances and the frozen regime/gate conditions.

No live trading, broker integration, or production behavior is authorized.

## Aggregation reference-data audit — completed later on 2026-09-03

The aggregation main project and its `ml`, `new_approach`, and
`third_approach` branches were traced to their physical sources. They ultimately
reuse the same ticker-keyed Eroya adjusted OHLCV history. The ML replay adds
filing-date-as-of shares and observed price-gap episodes; `new_approach` adds a
current yfinance/SEC sector bridge; `third_approach` adds exact-session path
labels but no new identity or corporate-action data.

Useful audited assets now staged in AlphaSearch04:

- 98,260 ticker-gap episodes across 40,231 ticker strings. These are generated
  as `ticker:sequence` after gaps longer than 45 calendar days and are not
  permanent security IDs or official listing intervals.
- 14,478 statement-observed ticker/CIK pairs. The mapping is many-to-many: 368
  ticker strings link to multiple CIKs and 3,111 CIKs link to multiple tickers.
- 157 TradingView prefilter snapshots containing 62,090 dated candidate rows
  and exchange/type fields from June 19 through September 3, 2026. These are
  filtered candidates, not a full-universe security master.
- 78 dated earnings snapshots with 143,221 observations. These are valid for
  prospective earnings context but do not cover terminal corporate actions.

No inspected branch contains authoritative delisting returns, merger or
liquidation consideration, ticker-successor links, or action availability
timestamps. The normalization manifest says `split_adjusted`, but no inspected
provider specification defines the complete transformation semantics.

New durable files:

- `docs/alphasearch04_aggregation_reference_data_audit.md`
- `artifacts/alphasearch04/aggregation_reference_audit/audit.json`
- `artifacts/alphasearch04/aggregation_reference_audit/observed_security_episodes.parquet`
- `artifacts/alphasearch04/aggregation_reference_audit/ticker_cik_observations.parquet`
- `schemas/security-master.schema.json`
- `schemas/corporate-actions.schema.json`
- `src/alpha_research/reference_data.py`
- `tests/test_reference_data.py`

The staging tables deliberately contain false permanent-ID, authoritative-
interval, and AlphaSearch04-gate-eligibility flags. Runtime validators require
documented authoritative semantics in addition to matching column names, so a
provisional table cannot pass by being renamed. The machine readiness decision
remains `blocked_data_prerequisites`, the real prospective ledger remains empty,
and the full suite now passes 29 tests.

## Eroya existing-source unblocking — completed 2026-09-04

The credential blocker was resolved with a rotated key. The secret remains only
in ignored `.env`; request receipts redact credentials and use authorization
headers. The provider trial was used to checkpoint immutable source evidence,
while all recurring collectors now default to the free-plan ceiling of five
requests per minute.

Captured evidence:

- 13,154 active directory rows, including 5,318 US common stocks and 4,182
  common stocks with share-class FIGI (78.64%).
- 23,469 inactive ticker records retained as lineage, without inventing
  effective historical intervals.
- 31 complete all-market daily files from July 23 through September 3, totaling
  385,861 valid rows with matched byte counts, publication/retrieval times, and
  hashes. BCPC and TPC are excluded because each ticker maps to simultaneous
  security types, leaving 385,799 unambiguous rows.
- 7,441 unique split events and 1,092,562 unique dividend events since 2021;
  no duplicate provider event IDs or blank tickers. The normalized historical
  identity links are staging-only. Future announced events are retained but may
  be used only when available at the observation time.
- A split audit found 105 of 106 joined examples unadjusted-like, zero
  adjusted-like, and one ambiguous. Eroya flat-file OHLC is therefore handled
  as raw: split ratios are applied only on the execution date; confirmed cash
  dividends enter cash on pay date.
- A strict prospective security snapshot admits 4,180 active common stocks with
  unique share-class FIGI/ticker and exchange, while explicitly making no
  historical-interval claim.

Before observing any AlphaSearch04 outcome, the source policy was amended to
permit a conservative terminal-event rule: an unresolved held security is
marked at zero, cannot be reselected, and blocks promotion until confirmed cash
or successor shares settle. Eroya still does not provide complete merger or
liquidation consideration or a vendor delisting return.

Current machine decision: **`ready_wait_for_future_signal`**. All six amended
prospective infrastructure prerequisites pass, the immutable real ledger still
contains zero events, and the earliest possible observation remains September
30, 2026. That signal is admitted only after a fresh complete same-date
price/reference/action capture; a failure records a missed month and is never
backfilled. This is infrastructure readiness, not evidence of profitable alpha,
and no live trading is authorized.

Durable handoff files:

- `docs/alphasearch04_data_readiness_and_implementation_report.md`
- `docs/alphasearch04_source_runbook.md`
- `artifacts/alphasearch04/eroya_existing_source_readiness.json`
- `artifacts/alphasearch04/readiness.json`
- `artifacts/alphasearch04/source_captures/eroya_actions/20260904T123752.769500Z/normalized_v1/quality_profile.json`

## Clear strategy extraction — 2026-09-04

The project target does not require live trading. The clearest fully specified
research strategy is now recorded in `docs/CLEAR_TREND_STRATEGY.md`: monthly
top-100 12-minus-1 momentum among liquid, point-in-time verified US common
stocks, next-session-open execution, and fixed 15% volatility-scaled exposure
using a 63-session basket history. Unused capital remains cash; base costs are
10 bps per risky-notional side with a 25-bps stress case.

The signal has positive 2024 evidence (35.5% net return, mean IC 0.0746, lower
bootstrap IC bound 0.0060, and above all 200 matched controls), but the unscaled
portfolio's -19.1% drawdown and 32.3% volatility prevent calling it a finished
strategy. At this point the risk overlay was the explicit candidate solution,
not a proven result; the subsequent AlphaStrategy01 section below records its
frozen rejection. The 2025 AlphaSearch03 stage remains sealed rather than being
opened to retrofit a favorable conclusion.

## Two consecutive trend-strategy diagnostics — completed 2026-09-04

The user asked to continue through the next and next-next steps without live
trading. Two fixed studies were frozen before execution and completed without
reading the sealed 2025 AlphaSearch03 stage.

### AlphaStrategy01 — exact 15% volatility-scaled stock momentum

The documented top-100 12-minus-1 momentum rule was evaluated with exact
63-session basket volatility, a 15% annualized target, maximum 100% exposure,
next-open monthly trades, 10-bps base costs, 25-bps stress costs, and the 200
already saved random-selection controls.

Calendar-2024 results at 10 bps were 16.44% return, 15.73% annualized
volatility, -10.83% maximum drawdown, and 1.05 zero-rate Sharpe. The unscaled
comparator returned 34.73% with 32.27% volatility, -19.13% drawdown, and 1.09
Sharpe; SPY returned 23.18% with -8.41% drawdown. The overlay cut drawdown by
43.4% and beat all 200 matched controls, but retained only 47.3% of unscaled
return. It also failed the Sharpe-improvement, SPY-drawdown, and 0.5% missing-
price gates. The 25-bps result remained positive at 15.55%.

Decision: `diagnostic_failure`. Do not tune the 15% target, 63-session
lookback, or top-100 size on these exposed dates. The first output is preserved
under `artifacts/alphastrategy01/diagnostic_invalid_double_count_20260904T171442Z`
because an exception counter duplicated unavailable exits; the corrected
capital results did not change.

The corrected output has an append-only 204-trial, 408-event experiment ledger
covering every fixed implementation, benchmark, and matched control.

### AlphaStrategy02 — standalone monthly SPY/SMA200 timing

The fixed rule held SPY for the next month only when the month-end close was
above its trailing 200-session average; otherwise it held cash. From June 2022
through December 2024, the base-cost rule returned 24.34%, with 11.25%
volatility, -10.84% drawdown, and 0.81 Sharpe. Buy-and-hold returned 40.88%,
with 16.23% volatility, -17.02% drawdown, and 0.90 Sharpe. The rule retained
59.5% of return and ranked at only the 50th percentile of 200 matched
long/cash-state permutations. It softened the 2022 decline, missed much of the
2023 recovery, and was continuously long in 2024.

Decision: `diagnostic_failure`. The exact monthly 200-session timing rule is
rejected as tested and must not be threshold-tuned on the same dates.

Its corrected output has an append-only 203-trial, 406-event experiment ledger.

### Current conclusion and next allowed work

No tested implementation is a finished strategy. Canonical 12-minus-1 momentum
still has positive 2024 predictive and matched-control evidence, so it remains
valuable as a signal or future feature. The always-invested portfolio, exact
15% volatility overlay, and monthly SPY/SMA200 timing are rejected as complete
strategies.

The next equity direction is a genuinely point-in-time multivariate feature
layer followed by the already frozen AlphaML01 linear-versus-GPU-ranker
comparison. A conceptually separate pure-trend direction is a diversified,
continuous futures/FX panel with explicit roll and collateral semantics. No
live trading is authorized, and 2025 remains sealed.

Durable handoff:

- `docs/trend_strategy_extraction_report.md`
- `docs/alphastrategy01_retrospective_diagnostic_plan.md`
- `docs/alphastrategy02_spy_sma200_plan.md`
- `artifacts/alphastrategy01/diagnostic/summary.json`
- `artifacts/alphastrategy02/diagnostic/summary.json`
