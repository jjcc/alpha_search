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

## Gate-controlled next work

1. AlphaSearch02 is closed as a failed shadow-only proof; its frozen numerical
   decision is `stop_holdout_sealed`.
2. AlphaSearch03 is closed as `stop_before_contextual_2025`: prediction,
   profitability, benchmark return, and matched controls passed, while maximum
   drawdown and missing-price coverage failed. The 2025 source remained sealed.
3. AlphaSearch04 is frozen as a prospective 15%-volatility-scaled trend study.
   It must not treat exposed 2024–2026 outcomes as proof and cannot start its
   evidence clock until the point-in-time security and delisting-data
   prerequisites are satisfied. Current machine decision:
   `blocked_data_prerequisites`.
4. Only a proof-passing signal may enter a separately frozen monetisation study
   covering turnover, realistic costs, liquidity, capacity, and the actual
   capital ledger.
5. MCTS and live execution remain out of scope.
6. Acquire authoritative permanent-security and corporate-action sources;
   reconcile them against the staged aggregation episode endings and CIK
   observations, then rerun AlphaSearch04 readiness. Provisional mappings must
   never be relabelled to satisfy the gate.
