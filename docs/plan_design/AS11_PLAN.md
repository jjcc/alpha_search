# AS11 | Short-term mean reversion within long-term uptrends

Daily events · Economic prior High · Higher-order prior Very high

**Question.** Do sharp short pullbacks in established uptrends recover before the next monthly rebalance?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS11 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

At close t require P[t] > SMA(200) and SMA(50) > SMA(200). Trigger only when R(5) crosses from above −5% to ≤ −5%. Rank most negative R(5) first. H = 5 sessions. Require the crossing on the trigger day. This is a dated event, distinct from AS07's monthly percentile blend.

## Controls and interpretation

Use the identical crossing without the trend conditions. Also report the unconditional five-session return of same-day liquid uptrend stocks by date. Compare accepted and skipped drawdowns, gap losses and turnover. Retain one unfiltered event per crossing even when the account is full.

## Required extra fixture

A decline lasting four consecutive qualifying closes creates only one event. A new event requires the threshold to reset.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS11_REPORT.md` and `AS11_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as11/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
