# AS15 | Momentum acceleration and deceleration

Monthly stocks · Economic prior Medium–high · Higher-order prior Very high

**Question.** Does improving trend speed identify different opportunities from recent strength alone?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS15 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Score = log(P[t]/P[t−21]) minus log(P[t−21]/P[t−42]). Rank the entire eligible cross-section from highest to lowest. Do not require positive returns. Preserve the signs of the two returns for attribution. Negative acceleration exits through the ordinary monthly ranking only.

## Controls and interpretation

Compare with R(21) top 100. Report the contribution of transitions from negative to positive and of continuing positive trends, and the bottom 100 as a long-only descriptive cohort. No short positions.

## Required extra fixture

Equal compounded growth rates in the two adjacent intervals give zero acceleration. The boundary price is shared but daily returns never overlap.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS15_REPORT.md` and `AS15_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as15/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
