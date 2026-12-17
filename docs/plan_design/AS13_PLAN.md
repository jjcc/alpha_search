# AS13 | Volatility contraction and expansion

Daily events · Economic prior Medium–high · Higher-order prior Very high

**Question.** Does an upside breakout after unusually quiet trading have profitable follow-through?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS13 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Compute sample standard deviation of daily split-consistent simple returns over 10 and 60 sessions ending t−1. Require a positive 60-day value and ratio ≤0.60. Trigger at t when the close exceeds all previous 20 closes and the daily return exceeds twice the prior 10-day standard deviation. Rank by daily return divided by prior 60-day volatility. H = 10. Require a new 20-day closing high. No volume, MACD or discretionary chart rules.

## Controls and interpretation

Use the same high, expansion and priority rules without the contraction ratio test. Show signal count lost, tail losses avoided and winners missed. This differs from the archived weekly FW-01 and intraday Momentum Burst rules.

## Required extra fixture

An extreme move on t must leave both prior volatility measures unchanged. A tied prior high is not a breakout.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS13_REPORT.md` and `AS13_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as13/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
