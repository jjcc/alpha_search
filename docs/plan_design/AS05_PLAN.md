# AS05 | Does monthly momentum earn its extra risk?

16 December 2026 · Proposed assignment for machine 104 · No run yet

**Decision** — Can the original top-100 12−1 rule compound capital faster than SPY buy-and-hold over multiple years after actual turnover costs, with adequate compensation for drawdown? Return one decision and preserve any useful failure finding.

This is a new offline historical study. The numerical thresholds below are proposed research judgments. Freeze them with the inputs before the first portfolio run. Preserve AS01–04, their gates, databases, source snapshots and prospective ledgers. No live changes, GPU training, smoothness filters, optimization or automatic follow-up.

## 1. Assignment and cost control

Use one inexpensive coding agent on 104 to implement a separate `experiments/as05/` runner, versioned config and tests in alpha_search. Read this document first. Consult [the review](../report_audit_review/AS_REVIEW_01.md) for hazards and [legacy config](../../config/alphasearch03_canonical_trend.json) for comparison only. Do not depend on the Windows checkout path.

Provide one offline command that checks inputs, freezes a manifest, tests, runs the stages below and writes the summary. Document the exact command in the report. Use the existing project environment. Resolve paths through configuration. Cache immutable monthly panels by data and config hash. Use deterministic Python for every repeated calculation. No model calls inside loops. Resume only identical completed stages. Log failed attempts and changed fingerprints. Never overwrite a run.

## 2. Establish the data boundary before evaluating returns

1. Inventory the available Eroya daily bars, dated identities including inactive stocks, exchange sessions, action records and SPY. Check sibling stockcore, EMA 03V and Momentum Burst preparation on 104 first. Stockcore reads raw bars. It does not by itself establish identity or adjustment correctness. Never assume the old shared link resolves.
2. Target first regular open of 2021 through 2026-12-14 close. Require a prior month-end signal with 252 prior sessions and market-wide source coverage. If warmup is short, start both portfolios on the first supported monthly entry. If the end is unavailable, use the last jointly complete session before the cutoff. Fix dates from source availability before looking at performance. Require at least four full calendar years for a positive decision. Flag partial years.
3. Validate unique security/session keys, regular-session calendar, raw price and volume semantics, split examples, dated listings, action completeness and full SPY coverage. Report exclusions and identity coverage by date. No present-day constituents, ticker stitching across reuse, future-bar requirements or retrospectively backfilled membership. If essential inputs are unavailable or ambiguous, return DATA_BLOCKED with the exact missing evidence. Never silently change the universe.
4. Record revision, dirty diff hash, dependency versions, source paths and digests, date limits, seed 20263903, all rules and gate values before scoring. Use a new run ID under `artifacts/as05/`. All dates here are New York exchange dates.

## 3. Lock the primary portfolio

| Item | Rule |
|---|---|
| Universe | Dated US primary NYSE/Nasdaq common shares. Exclude funds, ADRs, preferreds, units, warrants and when-issued lines. Keep one eligible share class per issuer by highest trailing dollar volume, then stable ID. Log unknown classifications. |
| Liquidity | Raw close ≥ $5, mean of daily raw close × volume over 20 sessions ≥ $10M, current raw volume > 300,000. Include the signal session. |
| Rank | At each completed calendar month-end close t, require 253 consecutive scheduled closes through t. Use split-consistent prices known then. Score = close[t−21] / close[t−252] − 1. Descending score, then ascending stable ID. No dividend adjustment to the signal. |
| Allocation | $100,000, long only, fractional shares, no leverage. Target 1% per name, top 100. Leave empty slots in cash. Rebalance retained names too. |
| Execution | Next regular open. Freeze selections and desired dollar weights at t. Model a simultaneous fractional target-weight rebalance at opening marks with sale proceeds usable at that open. This is an idealized auction assumption. No reranking or replacement using opening information. |
| Costs | 10 bp all-in per side on actual dollar buys and sells, including entry and liquidation. Repeat at 25 bp. Run zero cost for attribution. Use the same logic for SPY. |
| Benchmark | Buy SPY once at the first portfolio open with the same capital net of costs. Hold through final close, including distributions. No monthly reset. Uninvested cash earns zero in both accounts. |

**Funding algorithm.** Apply effective actions before orders. Lock unsellable positions at last valid marks and reserve their slots. Keep a locked target only once. If locked non-targets reduce capacity, retain the highest-ranked available targets within remaining slots. Size each tradable target to 1% of pre-trade marked NAV, capped in aggregate by available equity. Sell excess first. Scale intended purchases proportionally to cash remaining after all costs. Missing entry opens leave their allocation idle until the next rebalance. Retry unfilled mandatory exits at each subsequent valid open until sold or selected again. No later close can fund an earlier order. Record every partial and skipped fill.

**Actions and valuation.** Adjust shares for splits once. Accrue cash dividends to prior holders on ex-date and release spendable cash on pay date. Track unpaid receivables in NAV. Apply verified merger or delisting proceeds on documented terms. Never sell at a stale mark. Carry unresolved value separately with age and affected capital. Recalculate with zero recovery from confirmed loss of tradability, including unresolved end positions. Mark every session, liquidate tradable positions at final close and distinguish remaining claims from cash. No use of future actions to determine prior eligibility.

## 4. Verify before interpreting

* Hand-check exact 21/252 offsets, a holiday month-end, next-open execution, a missing session, symbol reuse, rename, split, dividend, delisting and first-day loss. Alter future prices/actions and confirm prior orders are identical.
* In a $100,000 two-stock fixture, moving 60/40 to 50/50 before fees implies $20,000 gross intended turnover and $20 nominal fees at 10 bp. Account for the small cash constraint on purchases. Unchanged membership must incur cost. An unchanged-weight portfolio incurs none.
* Verify missing opening prices cannot use that day's close or free locked cash. Check negative cash, duplicate holdings, stale marks, initial capital peak, forced exits and action double counting. Reconcile daily cash plus holdings plus receivables to NAV within $0.01 using unrounded values.
* Independently reconstruct SPY from raw shares and cash flows and the strategy from exported fills and actions without importing portfolio simulation functions. Compare every daily NAV within $0.01. Recompute ranks independently on the first, middle and last signal dates. Any unexplained mismatch stops interpretation.
* Report the 2024 slice alongside the old 35.5% versus 23.2% at 5 bp using a separate 5 bp bridge run. Use the continuous account's prior closing NAV. Label changes in instruments, fees, dividends, starting positions and coverage. If archived inputs and selections exist, compare membership and exceptions on common dates. Never tune to reproduce a headline. Missing legacy artifacts only limit attribution.

## 5. Spend compute in decision order

**Stage A — economics.** Run the primary and SPY continuously at 0, 10 and 25 bp plus the 5 bp bridge. Never restart capital at year boundaries. Define G as primary net CAGR minus SPY net CAGR in percentage points at 10 bp. Define D as absolute strategy maximum drawdown minus absolute SPY maximum drawdown in points. Report both signed drawdowns. Apply rules in order.

| Result | Action |
|---|---|
| Essential inputs or verification fail | DATA_BLOCKED or AUDIT_FAILED. Report the cause. No economic conclusion. |
| Unresolved valuations change the economic classification, or fewer than four full years | INCONCLUSIVE. Quantify the uncertainty. |
| Net CAGR ≤ 0, G < −2, or G ≤ 0 with D ≥ 0 | ARCHIVE_EARLY. Stop after the compact attribution and evidence export. |
| Otherwise | Run Stage B once. |

**Stage B — robustness.** Use deterministic batch calculations. Keep every result including failures.

1. Report calendar years, rolling 12-month returns sampled monthly, and compounded excess performance after dropping the single best calendar year by strategy minus SPY return. Exclude the same dates from both return streams, keep the original positions, and label this a contribution diagnostic. Show 2024 separately.
2. Run 200 uniform random portfolios without replacement from each same-date eligible set, one reproducible seed per path, same slots, funding and costs. Show median, 95th percentile and primary percentile. Report turnover differences. Random redraws can cost more. Compare gross as well as net results.
3. Run four one-change diagnostics at 10 bp. Use top 50 and top 150 with weights 1/N, then 6−1 momentum using t−126 and t−21, then the original multi-horizon mean percentile rank of 21-, 63-, 126-session returns and 12−1. Keep identical eligibility. Report all. No diagnostic can replace the primary.
4. Check execution dependence with quantities fixed from prior closes, adjusted for known splits. Execute sells at the next open and buys one session later at the open, proportionally capped by settled available cash including fees. Keep all other rules. Report utilization and implementation drag. Measure beta from paired daily returns and show issuer concentration and top five contributors.
5. Run 2,000 paired circular block resamples of monthly returns in six-month blocks, truncated to the original number of complete months. Show the 95% percentile interval of annualized compounded return difference. Treat this as descriptive uncertainty given limited regimes and overlapping history.

**Decision after B.** Nominate for independent review only if all of the following hold under both unresolved-value assumptions.

* G ≥ 2 points and G ≥ 0.5 × max(D, 0). This requires an extra five points of CAGR for ten points of additional drawdown. It is a proposed economic preference, not a statistical law.
* The primary beats SPY at 25 bp, under delayed purchases, and after dropping the best relative year. Each comparison uses its corresponding benchmark.
* The primary exceeds the 95th percentile of net random portfolios and at least one neighboring portfolio size beats SPY at 10 bp.

Otherwise record NO_ADVANCE with every failed condition and any useful secondary observation. If the zero-recovery scenario changes the decision, record INCONCLUSIVE. A wide interval, unusually high beta or concentrated gains must be visible to the reviewer. A nomination is historical evidence only. Stop here.

## 6. Return a small decision package

Write `docs/report_audit_review/AS05_REPORT.md` after execution. Limit the first screen to the verdict, period, one paired performance table, failed gates, the largest uncertainty and one reusable discovery. Mark skipped stages explicitly. Do not invent missing metrics.

Report ending NAV, cumulative return, CAGR using actual elapsed days / 365.25, maximum daily drawdown from initial capital, mean daily invested value / NAV, locked exposure separately, annual gross traded notional / mean NAV, costs in dollars, dividends, total fills, beta, worst year, missing trades and unresolved dollars. Show gross and net, SPY and gaps. Summarize annual and stress outcomes below the first screen.

Keep manifest, validation results, gate decisions, daily equity, ranks, orders, fills, cash flows, actions, exceptions, annual slices, controls and diagnostics in the run directory. Include relative artifact paths, checksums, wall time and peak memory. Export a compact summary JSON for later comparison. A reviewer should need the short report and exceptions only. Do not launch another study.
