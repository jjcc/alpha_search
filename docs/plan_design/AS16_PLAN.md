# AS16 | Gap continuation and reversal

Daily intraday events · Economic prior Medium–high · Higher-order prior Very high

**Question.** Following a large positive opening gap, is continuation or reversal more useful after executable prices and fees?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS16 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Use previous-close eligibility and action-adjusted prior close. Remove known ex-distribution dates and ambiguous actions. Gap = regular open / comparable prior close − 1. Primary continuation requires gap ≥ 3%. The fixed reversal comparison buys gaps ≤ −3%. Rank each arm by absolute opening gap. Use independent accounts, 20 slots, 5% each. Observe the completed first minute at 09:31 ET, freeze desired shares using its close and prior NAV, enter at 09:32 regular minute open. Exit at scheduled regular closing auction that day. Use session-specific early closes. Adjust if feed uses bar-end stamps. No shorting or overnight exposure by design.

## Controls and interpretation

Stress entry at 09:35. Compare with SPY over the same intraday interval and continuous SPY. Also show each arm's missed fills, halts, intraday invested minutes and overnight exposure caused by failed exits. Missing exit locks shares until first executable subsequent regular open. Resolve the historical minute source from local Momentum Burst inputs before coding. Missing minute data or ambiguous timestamps mean DATA_BLOCKED. Daily open-to-close results are descriptive only.

## Required extra fixture

Changing the last price of the entry minute must not alter selection. Check DST, early close and a halted stock. Never fill at the trigger open.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS16_REPORT.md` and `AS16_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as16/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
