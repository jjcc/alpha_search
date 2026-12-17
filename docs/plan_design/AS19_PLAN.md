# AS19 | Trend-based exposure management

Market timing · Economic prior High · Higher-order prior Very high

**Question.** Does a fixed trend rule generate a useful standalone stream of SPY entry and exit decisions?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS19 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Use a daily 126-session price channel on split-consistent SPY. Start in cash, reconstruct state from the first eligible 2020 close onward. Enter when the close strictly exceeds the highest prior 126 closes. Exit when it strictly falls below the lowest prior 63 closes. Otherwise retain the current state. Carry the last warmup state to the first funded open. No trailing stops or overlays.

## Controls and interpretation

Compare with the previous monthly SPY/SMA200 rule on matched dates. Report drawdown avoided, rallies missed, switch count, longest time in cash and time to re-enter after each exit. Use 500 seeded nonzero circular shifts of the daily decision states as descriptive timing controls. Defer any model deciding when to trust this rule.

## Required extra fixture

Equality at either boundary leaves state unchanged. Excluding t from both reference windows is essential. Check that the state never flips before the determining close.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS19_REPORT.md` and `AS19_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as19/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
