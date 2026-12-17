# AS18 | Market breadth and participation

Market timing · Economic prior Medium · Higher-order prior High

**Question.** Can broad participation support a profitable standalone SPY-or-cash rule?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS18 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

At each completed month-end compute the fraction of eligible common stocks with P[t] > SMA(200). Buy or retain SPY at the next open if the fraction is strictly above 50%, otherwise hold cash. Trade only on state changes. Require ≥500 eligible issuers and valid histories for ≥95% of the eligible denominator. Missing coverage is not a bearish signal. Flag inadequate periods before scoring.

## Controls and interpretation

Compare with SPY above its 200-session SMA evaluated on the same monthly dates. Show constituents entering or leaving the denominator, breadth on common constituents and agreement between policies. Use 500 circular shifts sampled with replacement from nonzero monthly state shifts as descriptive timing controls, report unique shift count. They are not independent paths.

## Required extra fixture

Exactly 50% implies cash. A missing directory must trigger a coverage exception. Tomorrow's membership cannot change today's breadth.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS18_REPORT.md` and `AS18_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as18/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
