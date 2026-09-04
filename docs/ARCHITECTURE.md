# Architecture

## Decision boundaries

**Discovery** generates bounded hypotheses under a fixed budget; it may rank candidates but may not use portfolio Sharpe as the search objective. **Proof** evaluates the complete tournament, including losers, duplicates, rejections, and failures. **Monetisation** is a separate cost-and-capacity portfolio study; a predictive signal is not a trade authorization.

## Components

`formula` owns the typed canonical AST and hash. Its registry reserves price,
volume, trend, emergence, relative-strength, options, and GEX namespaces, but
AlphaSearch01 executes only a frozen set of daily price/volume leaves. Reserved
namespaces are not evidence that their data are usable; options and GEX remain
inactive while their history is incomplete. Time-series operators must only
consume information available at the decision timestamp, and cross-sectional
operators must operate on the same timestamp's eligible universe.

`search` is random, deterministic, and seed/budget constrained. It records a registration event before validation or evaluation. MCTS is explicitly deferred until random search has a predeclared baseline and its statistical-defense results are known.

`ledger` is an append-only SQLite event store. An outcome is a second event rather than an updated trial row, so rejected candidates and evaluation errors cannot disappear from the tournament record. A production materialization may write Parquet snapshots, but must retain event IDs and provenance.

The AlphaSearch01 panel adapter reads the linked, adjusted daily-price history,
uses exact global-session offsets, and applies close and rolling-dollar-volume
eligibility filters. The adapter persists its source inventory, duplicate-key
count, date range, row counts, and config hash. Neighboring repositories inform
conventions but are never silently used as an input source.

## Evaluation contract

For each horizon, record daily cross-sectional Spearman IC (then mean, median, t-stat and dependence-aware uncertainty), decile returns and top-minus-bottom spread, IC/return decay, coverage, turnover, and performance by predeclared temporal and market regimes. The current `evaluation` module implements the date-wise IC, equal-weight decile spread, and coverage primitives; its caller owns point-in-time universe eligibility and horizon labels. Signal, IC-series, return-series, and AST similarity form separate diversity axes; selection must use all of them.

Walk-forward folds require purging/embargo appropriate to the maximum label horizon and any overlapping holding periods. The proof stage runs DSR and CSCV/PBO over the **entire logged tournament**, with exact trial set, folds, scoring definition, seeds, exclusions, and data/config/code hashes preserved. AlphaSearch02 uses within-date label and feature permutations with the identical 800-attempt formula sequence. Economic mechanism notes and falsifiers are mandatory before a candidate can enter forward testing.
