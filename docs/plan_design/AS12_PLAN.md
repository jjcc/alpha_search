# AS12 | Multi-horizon trend agreement

Monthly stocks · Economic prior High · Higher-order prior Very high

**Question.** Does strength across multiple horizons improve on a single medium-term rank?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS12 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Revisit the exact AS03 diagnostic on the new funded ledger. Average same-date percentile ranks of R(21), R(63), R(126) and P[t−21]/P[t−252]−1. Require all four ranks. No additional threshold. Record dispersion of component ranks without conditioning selections on it.

## Controls and interpretation

Run 12−1 alone on the same panel with the new execution rules. Compare overlap, turnover and how much return came from changed holdings. Treat the favorable AS03 2024 result as previously seen.

## Required extra fixture

Construct ties in one horizon and disagreement in the others. Compute the arithmetic average of ranks, never the rank of average returns.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS12_REPORT.md` and `AS12_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as12/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
