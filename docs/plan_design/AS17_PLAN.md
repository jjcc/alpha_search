# AS17 | Sector leadership transition

Sector ETFs · Economic prior Medium–high · Higher-order prior High

**Question.** Can newly arriving leaders outperform AS06's established leaders?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS17 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

At month-end rank eleven ETFs by trailing 63-session total return. Select only sectors entering the top three from outside the top three at the previous month-end. Hold one third of NAV per entrant until the next rebalance, leaving vacant thirds in cash. Rebuild from scratch at each signal. Ties by ticker.

## Controls and interpretation

Compare with persistent ownership of the current 63-day top three and a control buying the strongest current names with the same count as entrants. Include AS06's 126-day rotation and equal sectors as historical references on matching dates. Report months with zero entrants and cash drag.

## Required extra fixture

If the same three leaders swap ranks, there are zero entrants and the account becomes cash. Membership changes, not rank changes inside the group, trigger trades.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS17_REPORT.md` and `AS17_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as17/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
