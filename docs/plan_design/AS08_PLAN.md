# AS08 | Sector-relative momentum

Monthly stocks · Economic prior High · Higher-order prior Very high

**Question.** Does a leader within its own sector beat other liquid names once sector movement is removed?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS08 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Score = R(126) minus the matching sector ETF's R(126). Require 127 aligned closes for both, rank globally and hold top 100. Record the sector at every decision and sector concentration.

## Controls and interpretation

Use raw R(126) top 100 on exactly the same mapped universe. Report changed selections and the contribution from sector allocation versus within-sector differences. Previous NewSub11 lacked historical classifications. If blocked, report coverage and run the SIC diagnostic from the protocol only where supported, subtracting the equal-weight mean peer R(126) excluding the stock.

## Required extra fixture

Move a classification change forward one month. Earlier scores and memberships must be unchanged.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS08_REPORT.md` and `AS08_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as08/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
