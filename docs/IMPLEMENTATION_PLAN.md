# Implementation Plan

## Completed foundation and studies

- [x] Canonical typed AST with safe arithmetic and bounded complexity/lookback.
- [x] Deterministic random-search baseline with explicit seed and budget.
- [x] Immutable SQLite event ledger that captures every attempted trial and outcome.
- [x] Dependency-free daily cross-sectional Spearman IC, equal-weight decile-spread, and coverage primitives.
- [x] Frozen protocol separating discovery, proof, and monetisation.
- [x] Point-in-time adjusted daily-price adapter with exact-session forward
  labels, source-quality artifact, and a sealed 2025 holdout.
- [x] AlphaSearch01 800-attempt development tournament across four predeclared
  price/volume directions, with 1/5/20-session IC and decile-spread decay.
- [x] AlphaSearch02 signal/IC/spread/AST diversity filter.
- [x] Full-tournament daily return matrix, lag-4 HAC intervals, DSR, and
  eight-block/70-split CSCV/PBO.
- [x] Matched within-date label- and feature-permutation panels and immutable
  800-attempt control ledgers.
- [x] Proof summarizer that requires complete ledgers and exact formula-sequence
  parity before comparing discovery yield.
- [x] AlphaSearch03 fixed canonical-trend study with exact-session 12-minus-1
  momentum, next-open monthly capital paths, SPY comparison, 200 matched
  random-selection controls, monthly IC bootstrap, immutable 205-trial ledger,
  and a frozen 2024 all-gates decision.
- [x] AlphaSearch03 source and implementation hashing, validation-only execution
  exception accounting, full-path control comparability, Markdown report, and
  portable visual report.
- [x] AlphaSearch04 frozen prospective protocol, executable data-readiness
  guard, earliest-signal-date guard, and synthetic volatility-scaling tests.
- [x] Read-only lineage and quality audit across aggregation main, `ml`,
  `new_approach`, and `third_approach`, with non-authoritative ticker-episode and
  ticker/CIK staging tables, strict security-master/corporate-action contracts,
  and validators that require documented semantics as well as columns.
- [x] Evidence-backed hypothesis index separating continuation value,
  research-only observations, rejected implementations, and untested/data-
  blocked directions, with a machine-readable registry and portable report.
- [x] Eroya prospective source adapter with redacted immutable receipts,
  provider-cursor gateway routing, active/inactive security-directory captures,
  dated split/dividend/ticker-event capability evidence, and current daily-file
  publication receipts.
- [x] Raw daily-file normalization, deterministic exclusion of two ambiguous
  ticker keys, empirical split-semantics audit, and split-aware volatility and
  holdings accounting.
- [x] AlphaStrategy01 frozen retrospective diagnostic for the exact 15%
  volatility-scaled top-100 momentum rule, including 10/25-bps costs, 200
  matched controls, concentration, regime, exception, and capital-path checks.
  Decision: `diagnostic_failure`; sealed 2025 remained unread.
- [x] AlphaStrategy02 frozen standalone monthly SPY/SMA200 diagnostic with
  next-open timing, 10/25-bps costs, 200 state-permutation controls, yearly
  decomposition, and capital-path checks. Decision: `diagnostic_failure`.
- [x] Combined strategy-extraction report and hypothesis-registry update that
  distinguish the positive 12-minus-1 signal evidence from failed portfolio
  implementations.

## Gate-controlled next work

1. AlphaSearch02 is closed as a failed shadow-only proof; its frozen numerical
   decision is `stop_holdout_sealed`.
2. AlphaSearch03 is closed as `stop_before_contextual_2025`: prediction,
   profitability, benchmark return, and matched controls passed, while maximum
   drawdown and missing-price coverage failed. The 2025 source remained sealed.
3. AlphaStrategy01 rejected the exact 15%/63-session/top-100 risk overlay on
   exposed history. Do not tune its target, lookback, or portfolio size on the
   same dates. Keep AlphaSearch04 dormant unless genuinely new evidence makes
   its 18-month prospective observation cost worthwhile.
4. AlphaStrategy02 rejected the exact monthly SPY/SMA200 timing rule. Do not
   tune the moving-average threshold on the same dates.
5. The next equity direction must add a genuinely point-in-time feature layer
   before executing the already frozen AlphaML01 linear-versus-GPU-ranker
   comparison. Momentum may enter only as a feature, not a strategy label.
6. A conceptually separate diversified futures/FX time-series-trend study is
   allowed only after a continuous, roll-aware, collateral-aware source exists.
7. Only a proof-passing signal may enter a separately frozen monetisation study
   covering turnover, realistic costs, liquidity, capacity, and the actual
   capital ledger.
8. MCTS and live execution remain out of scope.
9. At each future month-end, capture Eroya prices, active/inactive directories,
   and same-day corporate actions with receipts. Exclude missing FIGIs and
   ambiguous ticker rows; keep unresolved terminal holdings at zero pending
   confirmed settlement. Provisional mappings must never satisfy the gate.
