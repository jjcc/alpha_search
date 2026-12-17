# AS14 | Relative strength emergence

Monthly stocks · Economic prior High · Higher-order prior Very high

**Question.** Do newly emerging leaders outperform already-established leaders?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS14 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Compute percentile rank of R(63) minus the same-horizon SPY return at each month-end within the then-eligible population. Select names now at or above the 80th percentile that were below the 60th percentile at the preceding month-end. Require observable prior ranks. Rank by percentile gain. Keep empty slots in cash. Subtracting SPY does not alter same-date ordering. This is a cross-sectional transition test.

## Controls and interpretation

Compare current leaders ranked by current strength on the same two-date support, with a second count-matched control using the same number as the primary. Show new listings and unavailable ranks separately. Earlier aggregation emergence labels do not establish funded profitability.

## Required extra fixture

Adding new securities at t must not rewrite old percentile ranks. Require a complete prior month-end with 63-session price history. If 253-session eligibility is unavailable for that month, shift both starts to the first supported trade.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS14_REPORT.md` and `AS14_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as14/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
