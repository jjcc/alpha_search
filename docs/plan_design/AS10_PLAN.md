# AS10 | 52-week high proximity

Monthly stocks · Economic prior High · Higher-order prior High

**Question.** Does proximity to the past year's high matter beyond endpoint appreciation?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS10 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Score = P[t] / max(P[t−251..t]) using 252 split-consistent closes. Include t. This ranks proximity, without requiring a fresh breakout. Record age of the most recent peak and tied scores.

## Controls and interpretation

Compare against R(252) top 100 using identical dates. Report overlap, turnover and contribution of names that differ. Earlier AS03 used a 126-session breakout diagnostic on a different panel.

## Required extra fixture

A two-for-one split on an otherwise flat series must preserve score 1. Check the oldest high rolling out.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS10_REPORT.md` and `AS10_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as10/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
