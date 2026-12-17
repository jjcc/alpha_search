# AS base verification 01 | Independent verification report

**Run:** `base_verify_01_v1_20261217` · **Window:** 2021-01-04 to 2026-12-14 · **Config:** `config/base_verify_01_v1.json` · **Run dir:** `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217`

**Decision:** A and B verification complete; A1 reconciles SPY, AS19 and AS17 persistent top-three 63-day at 10 bp to the cent and rebuilds open fills and daily NAV independently from raw prices/distributions with zero cash interest. AS19 reported timing counts are corrected (978 → 979 prior-close invested days; switches 9 and longest cash stretch 333 confirmed). AS17 persistent top-three is labelled a post-selection review control and is not promoted. AS20 revised portfolios preserve **DATA_LIMITED** because both ending and mean unresolved exposures exceed 1%; the previous AS20 implementation had a critical selection defect: it selected 0/7,200 finite valid-score names because NaN passed the null filter and sorted ahead of finite scores. The pre-2020 separate common-period replay is **NOT_RUN** because local ETF histories begin 2020-01-02. No parameter optimization, new signals, higher-order filters, endpoint extension or live change was performed.

**Checks:** 41 passed, 2 failed, 1 not run. A skipped replay is never counted as passed. **Wall time:** 89.49 s; **peak RSS:** 2499.0 MB; **tests:** 13 passed.

## Checks summary (passed / failed / not run)

| Group | Check | Status | Details |
|---|---|---|---|
| original_manifests | AS19_artifacts_manifest | PASSED | verified 13 artifacts; missing=0; hash_mismatches=0 |
| original_manifests | AS17_artifacts_manifest | PASSED | verified 19 artifacts; missing=0; hash_mismatches=0 |
| original_manifests | AS20_artifacts_manifest | PASSED | verified 36 artifacts; missing=0; hash_mismatches=0 |
| original_manifests | AS05R_SPY_history_artifacts_manifest | PASSED | verified 83 artifacts; missing=0; hash_mismatches=0 |
| A1_reconciliation | SPY_10bp_ending_nav_target | PASSED | independent $195,733.18 vs target $195,733.18; diff 0.004274 |
| A1_reconciliation | SPY_10bp_open_fills_rebuild | PASSED | 2 original vs 2 independent fills |
| A1_reconciliation | SPY_10bp_daily_nav_rebuild | PASSED | max abs daily diff 0.0 |
| A1_reconciliation | SPY_10bp_independent_ledger_replay | PASSED | days=1494 max_diff=0.0 |
| A1_reconciliation | AS19_channel_signal_rebuild | PASSED | independent 126/63 close state matches saved states: True |
| A1_reconciliation | AS19_10bp_ending_nav_target | PASSED | independent $186,415.75 vs target $186,415.75; diff 0.003078 |
| A1_reconciliation | AS19_10bp_open_fills_rebuild | PASSED | 10 original vs 10 independent fills |
| A1_reconciliation | AS19_10bp_daily_nav_rebuild | PASSED | max abs daily diff 0.0 |
| A1_reconciliation | AS19_10bp_independent_ledger_replay | PASSED | days=1494 max_diff=5.820766091346741e-11 |
| A1_reconciliation | AS17_signal_ranking_rebuild | PASSED | independent month-end 63-session rankings/top3/entrants match saved metadata: True |
| A1_reconciliation | AS17_persistent_63d_10bp_ending_nav_target | PASSED | independent $204,359.03 vs target $204,359.03; diff 0.004952 |
| A1_reconciliation | AS17_persistent_63d_10bp_open_fills_rebuild | PASSED | 304 original vs 304 independent fills |
| A1_reconciliation | AS17_persistent_63d_10bp_daily_nav_rebuild | PASSED | max abs daily diff 0.0 |
| A1_reconciliation | AS17_persistent_63d_10bp_independent_ledger_replay | PASSED | days=1494 max_diff=4.656612873077393e-10 |
| A2_timing | AS19_prior_close_state_vs_actual_holdings | PASSED | prior-close opening target matches actual holdings after open on 1494/1494 days; mismatches=0 |
| A2_timing | AS19_cash_spell_durations_sum | PASSED | sum spell cash sessions 515 vs cash days 515 |
| A2_timing | AS19_reported_invested_day_count | FAILED | corrected opening target invested days 979 (65.53%) vs report 978 (65.46%) |
| A2_timing | AS19_reported_switches | PASSED | corrected 9 vs report 9 |
| A2_timing | AS19_reported_longest_cash_stretch | PASSED | corrected 333 vs report 333 |
| A2_timing | AS19_reported_average_utilization | PASSED | recomputed 65.06% vs report 65.06% |
| B_AS17 | B_reconcile_AS17_persistent_top3_63d | PASSED | independent $204,359.03 vs original $204,359.03 |
| B_AS17 | B_reconcile_AS17_entrants_only | PASSED | independent $133,897.62 vs original $133,897.62 |
| B_AS17 | B_reconcile_AS17_rotation_126 | PASSED | independent $156,370.40 vs original $156,370.40 |
| B_AS17 | B_reconcile_AS17_equal_sectors | PASSED | independent $193,507.96 vs original $193,507.96 |
| B_AS17 | B_reconcile_SPY_single_purchase | PASSED | independent $195,733.18 vs original $195,733.18 |
| B_AS17 | B_reconcile_SPY_dividend_reinvested | PASSED | independent $199,904.59 vs original $199,904.59 |
| B_AS17 | B_persistent_contribution_reconciliation | PASSED | net attribution $104,359.03 vs actual P&L $104,359.03; diff -0.000000 |
| Handoff | pre_2020_common_period_availability | NOT_RUN | No pre-2020 local ETF daily bar partitions exist in the frozen source. Earliest local ETF session is 2020-01-02; full warmup for frozen AS19 126/63 and AS17/AS06 63/126 rules cannot be constructed before the 2020 warmup already used. No new sources or endpoint extension authorized. |
| C_AS20 | AS20_facts_panel_original_counts | PASSED | scanned=639319, filtered=290068, ciks=3946, direct=96637, q4=17616 |
| C_AS20 | AS20_original_signal_replica_matches_previous | PASSED | original-replica top100 ranks match saved decision_context on 72/72 signal dates; mismatches=[] |
| C_AS20 | AS20_previous_implementation_selected_finite_scores | FAILED | previous implementation top100 slots with finite valid score: 0/7200; months with zero valid-score selections: 72/72. Cause: Polars descending sort places NaN passed through is_not_null before finite scores, selecting invalid names first. |
| C_AS20 | AS20_snapshot_completeness_through_cutoff | PASSED | Snapshot manifest cutoff 2026-12-04 and loaded acceptance max extend beyond the final prior-session cutoff 2026-11-27; all fact files match manifest hashes. Complete through cutoff; no truncation. |
| C_AS20 | AS20_original_primary_replica_daily_nav | PASSED | days=1494 max_diff=0.0 |
| C_AS20 | AS20_original_primary_replica_fills | PASSED | old=7073 new=7073 changed={'added': 0, 'removed': 0, 'quantity_or_value_changed': 0, 'same_key_same_value': 7073} |
| C_AS20 | AS20_original_equal_coverage_replica_daily_nav | PASSED | days=1494 max_diff=0.0 |
| C_AS20 | AS20_original_equal_coverage_replica_fills | PASSED | old=126954 new=126954 changed={'added': 0, 'removed': 0, 'quantity_or_value_changed': 0, 'same_key_same_value': 126954} |
| C_AS20 | AS20_changed_funded_trades_exported | PASSED | primary changed/added/removed={'added': 7928, 'removed': 7067, 'quantity_or_value_changed': 6, 'same_key_same_value': 0}; equal-coverage changed/added/removed={'added': 7183, 'removed': 30353, 'quantity_or_value_changed': 96601, 'same_key_same_value': 0} |
| C_AS20 | AS20_accounts_and_SPY_identical_dates | PASSED | all account runs and SPY share dates 2021-01-04..2026-12-14 with 1494 observations: True |
| C_AS20 | AS20_original_primary_ending_nav_target | PASSED | replica $179,405.26 vs reported $179,405.26; diff=0.002185 |
| C_AS20 | AS20_original_equal_coverage_ending_nav_target | PASSED | replica $146,062.91 vs reported $146,062.91; diff=0.004891 |

## A1. Independent reconciliation and rebuild

| Account | Independent ending NAV | Target | Abs diff ($) | Target <=$0.01 | Open fills | Daily NAV | Ledger replay | CAGR / Max DD |
|---|---|---|---|---|---|---|---|---|
| SPY single purchase | $195,733.18 | $195,733.18 | 0.004274 | PASSED | PASSED | PASSED | PASSED | 11.96% / -24.12% |
| AS19 SPY channel | $186,415.75 | $186,415.75 | 0.003078 | PASSED | PASSED | PASSED | PASSED | 11.05% / -8.85% |
| AS17 persistent 63d top3 | $204,359.03 | $204,359.03 | 0.004952 | PASSED | PASSED | PASSED | PASSED | 12.78% / -18.89% |

Independent reconstruction used raw daily bars, raw splits and cash distributions loaded directly (no AS06/base08_20 accounting engine called) with the frozen next-open execution, signal-close locked target shares, sells-before-buys pro-rata scaling, dividend receivables, split adjustment and final-close liquidation rules. The original manifests and account history hashes were verified unchanged. The minimum-requirement reconciliation window is 2021-01-04 to 2026-12-14 and zero cash interest is preserved.

## A2. AS19 strict 126/63 timing and trade ledger

| Metric | Corrected (prior-close opening target) | Original report | Comparison |
|---|---|---|---|
| Invested days / total credited days | 979 / 1494 (65.53%) | 978 / 1494 (65.46%) | FAILED (report used same-day closes; corrected +1 day) |
| Actual holdings after open days | 979 / 1494 | not reported separately | Corrected; 0 mismatches vs prior-close target |
| Switches | 9 | 9 | PASSED |
| Longest cash stretch (sessions) | 333 | 333 | PASSED |
| Average dollar utilization (equity/NAV) | 65.06% | 65.06% | PASSED |
| Cash days / initial carry / forced liquidation | 515 / 1 / False | initial carry not broken out | Forced liquidation not triggered (final state cash) |

Trade-by-trade export (one row per entry and exit; initial carry separated; no forced liquidation in primary because final state is cash). Full machine-readable table: `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/as19_trades.csv`.

| Event | Reason | Spell | Decision close (date / SPY close) | Execution open (date / SPY open) | Side | Quantity | Fee | Cash duration (sessions) | SPY return while out |
|---|---|---|---|---|---|---|---|---|---|
| entry | initial_carry |  | 2020-12-31 / 373.88 | 2021-01-04 / 375.31 | buy | 266.180224 | 99.90 | 0 | n/a |
| exit | signal_exit | 1 | 2022-01-20 / 446.75 | 2022-01-21 / 445.56 | sell | 266.180224 | 118.60 | 333 | -4.27% |
| entry | signal_entry | 1 | 2023-05-18 / 419.23 | 2023-05-19 / 420.17 | buy | 285.319878 | 119.88 | 333 | -4.27% |
| exit | signal_exit | 2 | 2023-09-21 / 431.39 | 2023-09-22 / 432.45 | sell | 285.319878 | 123.39 | 50 | 6.42% |
| entry | signal_entry | 2 | 2023-12-01 / 459.10 | 2023-12-04 / 455.60 | buy | 270.490880 | 123.24 | 50 | 6.42% |
| exit | signal_exit | 3 | 2025-03-04 / 576.86 | 2025-03-05 / 576.69 | sell | 270.490880 | 155.99 | 80 | 7.23% |
| entry | signal_entry | 3 | 2025-06-27 / 614.91 | 2025-06-30 / 617.38 | buy | 257.417730 | 158.92 | 80 | 7.23% |
| exit | signal_exit | 4 | 2026-03-12 / 666.06 | 2026-03-13 / 669.27 | sell | 257.417730 | 172.28 | 23 | 5.38% |
| entry | signal_entry | 4 | 2026-04-15 / 699.94 | 2026-04-16 / 701.06 | buy | 246.656849 | 172.92 | 23 | 5.38% |
| exit | signal_exit | 5 | 2026-11-02 / 752.10 | 2026-11-03 / 752.73 | sell | 246.656849 | 185.67 | 29 | -7.27% |

SPY return while out is the split/distribution total-return index change from the exit decision close to the paired re-entry decision close (or final close for the open-ended spell); open-to-open price return is also in the trade CSV.

## A3. All nonzero circular timing shifts and fixed-exposure reference

**AS19** — all 1,493 nonzero circular shifts of the 1,494 funded opening target states only; 252 earlier warmup states excluded from rotation. Each target uses the prior session close to size next-open orders with identical initial/final treatment.

| Shifted metric | Min | 5th pct | Median | 95th pct | Max |
|---|---|---|---|---|---|
| Mean target exposure | 65.53% | 65.53% | 65.53% | 65.53% | 65.53% |
| Mean dollar utilization | 64.30% | 64.82% | 65.06% | 65.15% | 65.22% |
| Target switches | 9.00 | 10.00 | 10.00 | 10.00 | 10.00 |
| CAGR | 1.42% | 3.63% | 7.35% | 13.00% | 18.45% |
| Max drawdown magnitude | 8.31% | 12.18% | 22.06% | 28.21% | 35.01% |

AS19 primary CAGR 11.05% is at the 88.1th percentile of the 1,493 shifted CAGRs; its drawdown magnitude 8.85% is lower than 98.7% of shifts. Distinct target paths: 1493; distinct NAV paths: 1493 of 1,493. These are descriptive timing controls, not sampling confidence intervals.

**AS18** — all 71 nonzero monthly lags of the 72 frozen monthly states, state-change-only execution.

| Shifted metric | Min | 5th pct | Median | 95th pct | Max |
|---|---|---|---|---|---|
| Invested months | 51.00 | 51.00 | 51.00 | 51.00 | 51.00 |
| Mean dollar utilization | 69.67% | 69.86% | 70.24% | 71.05% | 71.26% |
| Monthly state switches | 17.00 | 17.00 | 18.00 | 18.00 | 18.00 |
| CAGR | 2.35% | 3.83% | 7.96% | 13.43% | 19.42% |
| Max drawdown magnitude | 8.33% | 16.57% | 22.55% | 29.93% | 31.55% |

AS18 primary CAGR 7.06% is at the 36.6th percentile of 71 lags; distinct target paths 71 and NAV paths 71.

| Reference (retrospective label) | Target SPY weight | Ending NAV | CAGR | Max DD | Mean utilization |
|---|---|---|---|---|---|
| RETROSPECTIVE_REFERENCE_FIXED_SPY_CASH_MATCHED_AS19_MEAN_EQUITY_EXPOSURE | 65.06% | $159,448.61 | 8.17% | 16.36% | 65.12% |

**Retrospective reference warning:** the fixed SPY/cash allocation targets AS19's full-sample measured mean dollar equity exposure 65.06% and rebalances monthly at the same 10 bp costs. It is labelled retrospective and is not a tradeable ex-ante allocation.

## A4. AS19 cash-spell removal counterfactuals

| Spell | Exit open | Paired re-entry open | Cash sessions | SPY return while out | Base CAGR | Modified CAGR | Δ CAGR | Base max DD | Modified max DD | Δ DD magnitude | Largest influence |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2022-01-21 | 2023-05-19 | 333 | -4.27% | 11.05% | 10.32% | -0.72 pp | 8.85% | 24.12% | +15.27 pp | DD |
| 2 | 2023-09-22 | 2023-12-04 | 50 | 6.42% | 11.05% | 12.05% | +1.01 pp | 8.85% | 9.91% | +1.06 pp |  |
| 3 | 2025-03-05 | 2025-06-30 | 80 | 7.23% | 11.05% | 12.41% | +1.36 pp | 8.85% | 18.36% | +9.51 pp |  |
| 4 | 2026-03-13 | 2026-04-16 | 23 | 5.38% | 11.05% | 11.99% | +0.94 pp | 8.85% | 8.85% | +0.00 pp |  |
| 5 | 2026-11-03 | OPEN_ENDED | 29 | -7.27% | 11.05% | 9.64% | -1.41 pp | 8.85% | 11.40% | +2.55 pp | CAGR |

CAGR delta range across the 5 spells: **-1.41 to +1.36 pp**. Max-drawdown-magnitude delta range: **+0.00 to +15.27 pp**. Largest CAGR influence is spell 5 (exit 2026-11-03); largest drawdown influence is spell 1 (exit 2022-01-21, re-entry 2023-05-19). No retrospective spell selection is authorized for trading. Full file: `docs/report_audit_review/AS_BASE_VERIFY_01_SPELLS.csv`.

## B. AS17 pre-existing persistent top-three control (post-selection review)

| Strategy | Role | Ending NAV | CAGR | Max DD | Turnover | Actual util | 1-session delay CAGR | Fees | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 partial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AS17_persistent_top3_63d | post_selection_review_control | $204,359.03 | 12.78% | -18.89% | 9.941 | 99.83% | 10.56% | $9,232.35 | 23.90% | -0.64% | 26.59% | 15.59% | 6.27% | 6.76% |
| AS17_entrants_only | AS17_primary_reference | $133,897.62 | 5.03% | -16.32% | 9.661 | 40.04% | 2.20% | $6,401.61 | 2.68% | -2.44% | 9.45% | 9.99% | 0.12% | 10.90% |
| AS17_rotation_126 | control_reference | $156,370.40 | 7.81% | -20.74% | 7.543 | 99.82% | 8.02% | $6,187.53 | 18.46% | 3.22% | 12.30% | 14.03% | 3.55% | -3.57% |
| AS17_equal_sectors | control_reference | $193,507.96 | 11.75% | -19.24% | 0.689 | 99.87% | 12.17% | $589.68 | 29.03% | -10.70% | 16.90% | 16.32% | 13.28% | 9.02% |
| SPY_single_purchase | benchmark | $195,733.18 | 11.96% | -24.12% | 0.333 | 96.83% | n/a | $285.54 | 27.95% | -17.93% | 25.23% | 23.85% | 16.85% | 2.85% |
| SPY_dividend_reinvested | benchmark_sensitivity | $199,904.59 | 12.36% | -24.47% | 0.359 | 99.79% | n/a | $310.69 | 28.05% | -18.17% | 26.14% | 24.87% | 17.68% | 2.94% |

Cost grid (0 / 10 / 25 bp per side) full rows and annual returns are in `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/as17_side_by_side.csv`.

| Strategy | 0 bp ending NAV | 0 bp CAGR | 10 bp ending NAV | 10 bp CAGR | 25 bp ending NAV | 25 bp CAGR |
|---|---|---|---|---|---|---|
| AS17_entrants_only | $141,769.04 | 6.05% | $133,897.62 | 5.03% | $122,877.05 | 3.53% |
| AS17_equal_sectors | $194,286.15 | 11.82% | $193,507.96 | 11.75% | $192,347.58 | 11.63% |
| AS17_persistent_top3_63d | $216,837.22 | 13.91% | $204,359.03 | 12.78% | $186,978.69 | 11.10% |
| AS17_rotation_126 | $163,599.72 | 8.63% | $156,370.40 | 7.81% | $146,122.25 | 6.59% |
| SPY_dividend_reinvested | $200,319.80 | 12.40% | $199,904.59 | 12.36% | $199,283.44 | 12.30% |
| SPY_single_purchase | $196,114.74 | 12.00% | $195,733.18 | 11.96% | $195,162.26 | 11.91% |

**Year-drop cumulative relative return** (drop each full calendar year from both daily return streams and compound the remaining returns without resetting capital; pp difference vs benchmark; 2026 is partial and not a full-year drop).

*Benchmark: SPY_dividend_reinvested_10bp*

| Strategy | Drop 2021 | Drop 2022 | Drop 2023 | Drop 2024 | Drop 2025 |
|---|---|---|---|---|---|
| AS17_entrants_only | -25.72 | -107.06 | -36.15 | -38.36 | -36.14 |
| AS17_equal_sectors | -6.15 | -27.62 | +7.06 | +6.26 | +0.94 |
| AS17_persistent_top3_63d | +8.82 | -38.63 | +2.96 | +16.71 | +22.43 |
| AS17_rotation_126 | -24.12 | -92.82 | -19.24 | -22.97 | -18.87 |

*Benchmark: SPY_single_purchase_10bp*

| Strategy | Drop 2021 | Drop 2022 | Drop 2023 | Drop 2024 | Drop 2025 |
|---|---|---|---|---|---|
| AS17_entrants_only | -22.58 | -101.26 | -33.97 | -36.30 | -33.76 |
| AS17_equal_sectors | -3.01 | -21.82 | +9.24 | +8.32 | +3.32 |
| AS17_persistent_top3_63d | +11.96 | -32.83 | +5.13 | +18.77 | +24.81 |
| AS17_rotation_126 | -20.98 | -87.02 | -17.06 | -20.91 | -16.50 |

**Continuing leaders versus new entrants contribution (AS17 persistent top3 63d, 10 bp)**

| Category | Months with holdings | Avg names/month | Gross P&L | Fees | Net P&L | Share of total net P&L | Contribution to total return |
|---|---|---|---|---|---|---|---|
| continuing_leader | 71 | 1.81 | $55,420.35 | $2,965.76 | $52,454.59 | 50.26% | +52.45 pp |
| new_entrant | 60 | 1.19 | $58,171.03 | $6,266.59 | $51,904.45 | 49.74% | +51.90 pp |

Attribution reconciliation: gross $113,591.38 − fees $9,232.35 = net $104,359.03 versus actual account P&L $104,359.03 (difference -4.37e-10, PASSED). No lookback sweep was performed; only the frozen 63-session persistent/entrant controls and 126-session reference are shown.

**Pre-2020 common-period replay:** NOT_RUN — No pre-2020 local ETF daily bar partitions exist in the frozen source. Earliest local ETF session is 2020-01-02; full warmup for frozen AS19 126/63 and AS17/AS06 63/126 rules cannot be constructed before the 2020 warmup already used. No new sources or endpoint extension authorized. (available bar years: [2020, 2021, 2022, 2023, 2024, 2025, 2026]).

## C. AS20 independent reconciliation

**Snapshot completeness:** PASSED — Snapshot manifest cutoff 2026-12-04 and loaded acceptance max extend beyond the final prior-session cutoff 2026-11-27; all fact files match manifest hashes. Complete through cutoff; no truncation. Supported signals 72/72; last signal 2026-11-30; last cutoff 2026-11-27T18:00:00+00:00; manifest cutoff 2026-12-04; max loaded acceptance 2026-12-04T22:04:54+00:00. Truncation applied: False; account dates remain 2021-01-04 to 2026-12-14.

**Critical previous-implementation finding:** the frozen AS20 implementation passed a NumPy NaN score array into a Polars series, filtered with `is_not_null()` (NaN is not null) and sorted descending (Polars places NaN before finite values). The previous top-100 therefore contained **0/7200 finite valid-score name-slots** (72/72 months selected zero valid-score names). Its equal-weight 'same-coverage' control also weighted all eligible names (because `d_valid.height` counted all eligible rows) rather than only names with valid scores. The original primary account replica matches the saved artifacts ($179,405.26) and ranks, confirming the defect was in the previous implementation, not the replica.

**Changed availability, ranks and funded trades against previous implementation:**

- Valid name-observations: original 99361 → revised 99300; changed accession name-observations 2911; score-changed 2904; validity gained 67, lost 128; changed-accession rows exported 3106 (`/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/as20_changed_accessions.csv`).
- Top-100 ranks: signal dates with changed top-100 72/72; removed 7193, added 7193, retained-rank-changed 7; rank/membership changes across all valid names 99424; rows exported 14393 (`/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/as20_changed_ranks.csv`).
- Funded trades primary: old/new fills; added 7928, removed 7067, quantity/value changed 6, same key/value 0 (`/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/as20_changed_funded_trades.csv`). Same-coverage control: added 7183, removed 30353, changed 96601 (equal-coverage changed CSV in run dir).

**Portfolios and same-coverage controls vs SPY on identical dates (10 bp; 0/25 bp revised grid available in run dir):**

| Run version | Strategy | Ending NAV | CAGR | Max DD | Unresolved end | Mean unresolved | Volatility | Turnover | Utilization | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|
| original | AS20_primary | $179,405.26 | 10.33% | -19.46% | 8.48% | 7.57% | 15.27% | 2.426 | 97.91% | DATA_LIMITED |
| original | AS20_equal_weight_same_coverage | $146,062.91 | 6.58% | -26.82% | 22.70% | 13.58% | 17.51% | 2.180 | 99.67% | DATA_LIMITED |
| revised | AS20_primary | $132,798.48 | 4.89% | -36.16% | 25.10% | 14.76% | 24.15% | 7.024 | 98.25% | DATA_LIMITED |
| revised | AS20_equal_weight_same_coverage | $145,692.65 | 6.54% | -27.55% | 22.40% | 12.89% | 17.95% | 2.374 | 99.75% | DATA_LIMITED |
| benchmark | SPY_single_purchase | $195,733.18 | 11.96% | -24.12% | 0.00% | 0.00% | 16.37% | 0.333 | 96.83% | BENCHMARK |

| Revised strategy (cost grid) | Cost bp | Ending NAV | CAGR | Unresolved end | Mean unresolved | Evidence |
|---|---|---|---|---|---|---|
| AS20_primary | 0 | $138,681.80 | 5.66% | 24.62% | 14.57% | DATA_LIMITED |
| AS20_equal_weight_same_coverage | 0 | $147,816.03 | 6.80% | 22.28% | 12.85% | DATA_LIMITED |
| AS20_primary | 25 | $124,442.95 | 3.75% | 25.85% | 15.05% | DATA_LIMITED |
| AS20_equal_weight_same_coverage | 25 | $142,577.84 | 6.15% | 22.57% | 12.96% | DATA_LIMITED |

Coverage and rules: original valid names min/mean/max [1081, 1380.013888888889, 1717] with coverage 76.51%–83.70%; revised valid names min/mean/max [1084, 1379.1666666666667, 1717] with coverage 76.45%–83.65%; coverage requirement >=500 names and >=50% every month: True. Revised rules enforce acceptance strictly before the previous exchange session's actual regular close (half-day 13:00 ET handled, DST-aware), original 10-Q/10-K only, original 180-day age, compatible fiscal-quarter durations/gaps/contiguity/year-ago span/accounting entity, Q4 derivation only from compatible annual minus three original quarters, positive assets at old quarter end, distinct latest/year-ago accessions, and non-finite scores excluded.

**Unresolved claims per run (values and locked dollar-days; no settlement inferred):**

| Run key | Claims count | Ending value sum | Locked dollar-days |
|---|---|---|---|
| original_saved_primary:AS20_primary | 13 | $15,220.82 | 16,189,891.90 |
| original_saved_equal_coverage:AS20_equal_weight_same_coverage | 573 | $34,406.77 | 25,132,599.90 |
| original_saved_local_control:local_liquid_control | 13 | $10,498.34 | 6,220,288.36 |
| original_saved_R126_control:R126_top100_control | 76 | $87,765.45 | 74,453,289.05 |
| revised_run:AS20_primary | 33 | $34,192.41 | 24,270,464.99 |
| revised_run:AS20_equal_weight_same_coverage | 456 | $33,900.69 | 23,804,293.28 |

Full claim rows: `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/AS20_UNRESOLVED_CLAIMS.csv`. Both original and revised accounts fail the 1% ending/mean unresolved-exposure tolerances; DATA_LIMITED is preserved for original/revised primary and same-coverage controls. No external consideration evidence was used or inferred.

## Confidence limits and timing distributions

| Series (vs SPY 10bp, except AS19/AS17 where matched) | Mean monthly excess bp | Exploratory 95% interval bp | Complete months | Draws | Seed |
|---|---|---|---|---|---|
| AS19_10bp | -19.08 | [-67.05, 34.87] | 71 | 2000 | 10419 |
| AS17_persistent_63d_10bp | 4.77 | [-61.75, 78.71] | 71 | 2000 | 20417 |
| B_AS17_persistent_top3_63d_10bp | 4.77 | [-61.75, 78.71] | 71 | 2000 | 20417 |
| B_AS17_entrants_only_10bp | -63.59 | [-131.59, 5.02] | 71 | 2000 | 20418 |
| B_AS17_rotation_126_10bp | -33.70 | [-98.22, 37.22] | 71 | 2000 | 20419 |
| B_AS17_equal_sectors_10bp | -3.99 | [-41.88, 34.21] | 71 | 2000 | 20420 |
| C_AS20_original_primary_10bp | -14.04 | [-75.73, 50.09] | 71 | 2000 | 20421 |
| C_AS20_original_equal_coverage_10bp | -42.63 | [-88.73, 9.84] | 71 | 2000 | 20422 |
| C_AS20_revised_primary_10bp | -48.85 | [-128.18, 22.50] | 71 | 2000 | 20423 |
| C_AS20_revised_equal_coverage_10bp | -42.76 | [-91.20, 9.53] | 71 | 2000 | 20424 |

Bootstrap intervals are exploratory six-month circular block intervals, not fresh holdouts or predictive guarantees. Timing-shift percentiles above are descriptive path distributions over all specified shifts/lags, not sampling confidence intervals. Annual returns and full series are in the run CSV files.

## Exceptions and limitations

- Pre-2020 separate common-period replay was not run: local ETF daily bars/reference files cover only 2020-01-02 onward (year partitions 2020–2026), so full warmup for frozen AS19 and sector controls is unavailable without new sources; no source acquisition or endpoint extension was attempted.
- AS19's original report counted 978 invested days from same-day close states; independent prior-close opening-target/holdings reconstruction gives 979 invested days (65.53%) and 0 mismatches versus actual holdings after open. Switches (9), longest cash stretch (333) and average dollar utilization (65.06%) matched the report. Full trade table is in the run dir.
- AS17 persistent top-three is a post-selection control chosen after seeing results; the comparison and year-drop review are retrospective. No lookback sweep was performed, and persistent/entrant contribution attribution is for description only.
- AS20 previous implementation selected zero finite valid-score names in all 72 months due NaN sort/null behavior; its saved artifacts reconcile exactly with an original-code replica. The revised independent portfolio is DATA_LIMITED (ending/mean unresolved exposure exceed 1% for primary and same-coverage controls); claims are listed per run with values and locked dollar-days and no settlement is inferred.
- No live use, promotion, parameter optimization, higher-order filter or new signal was performed. Stop after verification.

## Reproducibility, checksums, wall time and evidence paths

```bash
.venv/bin/python -m experiments.base_verify_01.runner --config config/base_verify_01_v1.json --run-id base_verify_01_v1_20261217
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217`
- Logs: `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/run.log`; tests: `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/pytest.log` (13 passed)
- Freeze manifest (code, input fingerprints, settings): `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/freeze_manifest.json`; config SHA256 `90c55cbb9a85d3255586e596117c17ba49eadd4d16207e00157f870530d368b5`; implementation SHA256 `02706cf059b7e6cf826dd19b736d585334a880f28cfa00901942eee9e4d152ff`
- Required docs: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS_BASE_VERIFY_01_REPORT.md`, `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS_BASE_VERIFY_01_SUMMARY.csv`, `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS_BASE_VERIFY_01_SPELLS.csv`
- Evidence: A1 `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/a1_reconciliation.json`, A2 `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/a2_as19_timing.json`, A3 `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/a3_circular_shifts.json` + parquet shifts, A4 `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/a4_spells.json` + spells CSV, B `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/b_as17_verification.json` + CSVs, C `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/c_as20_verification.json` + CSVs/claims, bootstraps `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/bootstraps.json`, checksums `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/checksums.json`
- Wall time: 89.49 s; peak RSS: 2499.0 MB; tests: `13 passed`.

Checksums are recorded in `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/checksums.json` and `/mnt/nas_nfs/dev/s104/alpha_search/output/base_verify_01/base_verify_01_v1_20261217/artifacts_manifest.json`; document artifacts are hashed there after writing, so the report does not self-reference its own hash.

No live use, automatic promotion, parameter search or higher-order test is authorized. This is bounded offline verification evidence.
