# AS09 | Residual momentum

Monthly stocks · Economic prior High · Higher-order prior Very high

**Question.** Does stock-specific performance persist after accounting for market and sector exposures?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS09 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

At t fit OLS with intercept on the 126 daily simple return observations ending t−63. Regress each stock on SPY and sector ETF minus SPY. Freeze coefficients and sum the 63 out-of-estimation residuals from t−62 through t. Rank descending. Require all observations, full column rank and finite estimates. Report excluded stocks and coefficient distributions.

## Controls and interpretation

Compare with raw R(63) on the identical support. Separately run market-only regression on all eligible stocks, even if historical sector coverage is unavailable. If using the SIC diagnostic, construct daily leave-one-out peer returns using then-known memberships. Never relabel the market-only variant as the two-factor primary.

## Required extra fixture

A synthetic stock exactly tracking a linear combination of both factors should have zero residual within rounding error. A shock in the scoring window cannot change the fitted betas.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS09_REPORT.md` and `AS09_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as09/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
