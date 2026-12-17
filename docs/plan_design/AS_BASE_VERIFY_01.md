# Base verification 01 | Assignment for 104

Read [the audit](../report_audit_review/AS08_AS20_AUDIT.md). Implement and run this bounded offline verification in alpha_search. Keep d327e1d and the original batch outputs intact. Use experiments/base_verify_01, dedicated tests and config, and output/base_verify_01/<unique_run_id>. Freeze code, input fingerprints and settings before scoring. No new signals, optimization, higher-order filters or live changes.

## A. Reconcile and correct timing diagnostics

1. Read the original manifests and account histories. Reconcile SPY, AS19 and AS17 persistent 63-day top three at 10 bp to $195,733.18, $186,415.75 and $204,359.03 respectively to a cent. Rebuild open fills and daily NAV independently from signals, raw prices and distributions. Use the original 2021-01-04 to 2026-12-14 window and preserve zero cash interest. For every check distinguish passed, failed and not run. A skipped ledger replay cannot count as passed.
2. AS19 stays strictly 126/63. Export one row per entry and exit with date, decision close, execution open, quantity, fee, cash duration and SPY return while out. Separate initial carry and forced liquidation. Recompute tradable state from the prior close, actual holdings after open and average dollar utilization. Compare daily state counts, switches and longest cash stretch to the report.
3. Enumerate all 1,493 nonzero circular shifts of the 1,494 funded opening target states only. Exclude warmup from rotation. Use each target with the prior session's close to size next-open orders and the same initial/final treatment. Report exposure, switch counts, CAGR, drawdown, percentiles and number of distinct paths. Repeat AS18 for all 71 nonzero monthly lags. These are descriptive timing checks. Compare AS19 with a fixed SPY/cash allocation targeting AS19's measured mean equity exposure, rebalanced monthly at the same costs. Label this reference retrospective.
4. For each AS19 cash spell independently remove that exit and its paired re-entry, replaying continuous wealth with the remaining signals unchanged. Include any open-ended final cash spell. Report range and largest influence on CAGR and drawdown. No retrospective spell selection for trading.

## B. Verify AS17's pre-existing control

Hold all three leading sectors by 63-session total return at each month-end, equal thirds, next open. Preserve the AS17 universe, ledger and costs. Compare side by side with entrants only, 126-session rotation, equal sectors, SPY and dividend-reinvested SPY. Show 0/10/25 bp, all annual returns, one-session delay, turnover and actual utilization. Measure cumulative relative return after dropping each full year from both return streams without resetting capital. Separate contributions from continuing leaders and new entrants. Do not sweep lookbacks. Label this a post-selection review.

## C. Reconcile AS20 independently

Rebuild as-filed availability using acceptance strictly before the previous exchange session's actual regular close. Test half days, time zones, amendments and future mutations. Enforce original 180-day, coverage and compatible fiscal-quarter rules. Verify snapshot completeness through the cutoff, or truncate both accounts before the first unsupported signal and report dates. Export changed accession counts, ranks and funded trades against the previous implementation. Reconcile original and revised portfolios, same-coverage controls and SPY on identical dates. List unresolved claims per run with values and locked dollar-days. Preserve DATA_LIMITED if either 1% exposure tolerance fails. Do not infer settlements. Complete A and B even if C is blocked.

## Handoff

Provide one resumable offline command, independent tests and logs. Return docs/report_audit_review/AS_BASE_VERIFY_01_REPORT.md, AS_BASE_VERIFY_01_SUMMARY.csv and AS_BASE_VERIFY_01_SPELLS.csv. Include decision, confidence limits, checksums, exceptions, wall time and evidence paths. Where pre-2020 local ETF histories support a separate common period, replay frozen AS19 and both sector controls using only earlier data with full warmup and matched SPY. Report availability and prior exposure honestly. Do not obtain new sources, tune rules or extend endpoints to improve results. Stop after verification.
