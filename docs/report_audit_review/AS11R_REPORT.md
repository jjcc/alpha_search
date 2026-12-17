# AS11R | Does the uptrend filter change which pullbacks get funded?

**Run:** `as11r_v1_20261217` · **Window:** 2021-01-04 to 2026-12-14 · **Config:** `config/as11r_v1.json` · **Run dir:** `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217`

## Single conclusion

**Conclusion: `TIMING_OF_GAINS_AND_CAPACITY` — timing of gains and capacity/slot availability, not a reliable signal-selection edge.** The repaired opportunity measurement does not establish a reliable edge for the uptrend-filtered signals versus same-period SPY or versus other qualifying declines on matched dates. The funded account is instead dominated by scarce-slot timing and capacity: almost all signals are skipped for capacity, funded and capacity-skipped events have systematically different outcomes, a one-session funded delay changes slot availability for many signals and substantially worsens the account, and return contributions are spread across the first session and the remainder of the scheduled holding window. The chance-matched placebo comparison shows only a modest difference with slightly *less* average capital deployed by the actual schedule. **Inherited 1% unresolved-exposure tolerances fail for AS11 primary/control (and AS13); all inference is DATA_LIMITED and no strategy is promoted. AS13 stops after the opportunity-screen repair.**

**Checks:** 23 passed, 0 failed, 0 not run. **Tests:** 5 passed. **Wall time:** 107.31 s; **peak RSS:** 1441.6 MB.

### Checks

| Group | Check | Status | Details |
|---|---|---|---|
| 1_reproduction | AS11_primary_10bp_ending_nav_reconcile | PASSED | fresh $99,558.11 vs frozen target $99,558.11; abs diff 0.000266 |
| 1_reproduction | AS11_primary_10bp_daily_identity | PASSED | dates_match=True, max nav diff=0.0, max stress diff=0.0 |
| 1_reproduction | AS11_primary_10bp_fills_rebuild | PASSED | original=10499 fresh=10499 missing=0 max_diff={'quantity': 0.0, 'price': 0.0, 'fee': 0.0, 'notional': 0.0} |
| 1_reproduction | AS11_primary_signal_status_counts | PASSED | saved={'skipped_missing_open': 1, 'skipped_insufficient_cash': 12, 'skipped_exit_past_end': 364, 'filled': 5251, 'skipped_held': 879, 'skipped_full': 41796} fresh={'skipped_insufficient_cash': 12, 'skipped_exit_past_end': 364, 'skipped_full': 41796, 'skipped_missing_open': 1, 'filled': 5251, 'skipped_held': 879} |
| 1_reproduction | AS11_primary_fills_entry_vs_buy_sell_identity | PASSED | filled_entries=5251, buys=5251, sells=5248, total_fills=10499, signals=48303, skipped_total=43052, sum_signals=48303 |
| 1_reproduction | AS11_primary_skipped_reasons_reconcile | PASSED | skipped={'skipped_full': 41796, 'skipped_held': 879, 'skipped_missing_open': 1, 'skipped_insufficient_cash': 12, 'skipped_exit_past_end': 364}; filled=5251; total=48303; signals=48303 |
| 1_reproduction | AS11_primary_unresolved_positions_reconcile | PASSED | all_cases=3, ending_unresolved_cases=3, case_end_value_sum=13207.23, daily_ending_unresolved_total=13207.23, ending_fraction=13.27%, mean_fraction=8.29% |
| 1_reproduction | AS11_control_10bp_ending_nav_reconcile | PASSED | fresh $74,385.55 vs frozen target $74,385.55; abs diff 0.002618 |
| 1_reproduction | AS11_control_10bp_daily_identity | PASSED | dates_match=True, max nav diff=0.0, max stress diff=0.0 |
| 1_reproduction | AS11_control_10bp_fills_rebuild | PASSED | original=10168 fresh=10168 missing=0 max_diff={'quantity': 0.0, 'price': 0.0, 'fee': 0.0, 'notional': 0.0} |
| 1_reproduction | AS11_control_signal_status_counts | PASSED | saved={'skipped_held': 670, 'skipped_missing_open': 1, 'filled': 5086, 'skipped_full': 117441, 'skipped_insufficient_cash': 5, 'skipped_exit_past_end': 1251} fresh={'filled': 5086, 'skipped_insufficient_cash': 5, 'skipped_full': 117441, 'skipped_held': 670, 'skipped_missing_open': 1, 'skipped_exit_past_end': 1251} |
| 1_reproduction | AS11_control_fills_entry_vs_buy_sell_identity | PASSED | filled_entries=5086, buys=5086, sells=5082, total_fills=10168, signals=124454, skipped_total=119368, sum_signals=124454 |
| 1_reproduction | AS11_control_skipped_reasons_reconcile | PASSED | skipped={'skipped_full': 117441, 'skipped_held': 670, 'skipped_missing_open': 1, 'skipped_insufficient_cash': 5, 'skipped_exit_past_end': 1251}; filled=5086; total=124454; signals=124454 |
| 1_reproduction | AS11_control_unresolved_positions_reconcile | PASSED | all_cases=6, ending_unresolved_cases=4, case_end_value_sum=11237.98, daily_ending_unresolved_total=11237.98, ending_fraction=15.11%, mean_fraction=10.12% |
| 2_opportunity_repair | AS11_original_stage0_reproduction | PASSED | saved-vs-local opportunity counts/means match: {"primary": {"opportunities_match": true, "gross_mean_match": true, "net_mean_match": true, "net_excess_mean_match": true}, "control": {"opportunities_match": true, "gross_mean_match": true, "net_mean_match": true, "net_excess_mean_match": true}} |
| 2_opportunity_repair | AS11_unit_identity_0.001_equals_10bp | PASSED | 0.001 decimal = 0.1% = 10 bp |
| 2_opportunity_repair | AS13_original_stage0_reproduction | PASSED | saved-vs-local opportunity counts/means match: {"primary": {"opportunities_match": true, "gross_mean_match": true, "net_mean_match": true, "net_excess_mean_match": true}, "control": {"opportunities_match": true, "gross_mean_match": true, "net_mean_match": true, "net_excess_mean_match": true}} |
| 2_opportunity_repair | AS13_unit_identity_0.001_equals_10bp | PASSED | 0.001 decimal = 0.1% = 10 bp |
| 3_partition | AS11_primary_subset_of_control | PASSED | primary keys missing in control=0; events=124454, primary=48303 |
| 4_placebo | AS11_placebo_500_deterministic_seeds | PASSED | paths=500, seeds=11001..11500, workers=4 |
| 5_timing | AS11_funded_delay_matches_saved | PASSED | delay ending NAV=63973.89; saved match=True |
| 5_timing | AS11_decomposition_sum_identity | PASSED | first-session + remainder contributions equal total gross normal return |
| tests | AS11R_dedicated_tests | PASSED | 5 passed |

## 1. Frozen AS11 reproduction and accounting reconciliation

| Account | Fresh ending NAV | Frozen target | Abs diff ($) | CAGR | Max DD | Signals logged | Filled entries | Buys | Sells | Total buy+sell fills | Unresolved end | Mean unresolved | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AS11 primary 10 bp | $99,558.11 | $99,558.11 | 0.000266 | -0.07% | -41.97% | 48303 | 5251 | 5251 | 5248 | 10499 | 13.27% | 8.29% | DATA_LIMITED |
| AS11 unfiltered control 10 bp | $74,385.55 | $74,385.55 | 0.002618 | -4.86% | -47.34% | 124454 | 5086 | 5086 | 5082 | 10168 | 15.11% | 10.12% | DATA_LIMITED |

Distinguishing filled entries from total fills: primary has **5251 filled entries** (= buys) but **10499 total fills** (buys 5251 + sells 5248); buys minus sells equals the 3 positions still locked at the end. Control has **5086 filled entries** and **10168 total fills** (buys 5086 + sells 5082). Fresh daily NAV, stress NAV and every fill matched the frozen account histories exactly (max absolute differences 0.0).

| Skipped reason | Primary | Control |
|---|---|---|
| skipped_full | 41796 | 117441 |
| skipped_held | 879 | 670 |
| skipped_missing_open | 1 | 1 |
| skipped_insufficient_cash | 12 | 5 |
| skipped_exit_past_end | 364 | 1251 |
| filled entries | 5251 | 5086 |
| filled + skipped = signals | 48303 / 48303 | 124454 / 124454 |

**Unresolved positions at the end (locked last marks; values and locked dollar-days):**

| Ticker | Start | End | End value ($) | Locked dollar-days | Missing open days | Missing close days | Stale days |
|---|---|---|---|---|---|---|---|
| STR | 2022-12-30 | 2026-12-14 | 4,468.47 | 4,432,717.80 | 992 | 992 | 992 |
| FRO | 2023-01-03 | 2026-12-14 | 4,597.74 | 4,556,358.04 | 991 | 991 | 991 |
| PNT | 2023-12-27 | 2026-12-14 | 4,141.03 | 3,080,925.88 | 744 | 744 | 744 |

Primary ending unresolved value $13,207.23 = 13.27% of NAV; mean unresolved exposure 8.29%; control ending 15.11% / mean 10.12%. Both exceed the inherited 1% tolerance, so evidence remains **DATA_LIMITED** (0-bp primary ending NAV $153,713.60 and gross CAGR +7.50% versus 10-bp $99,558.11 and −0.07% are shown in the frozen summary; costs are not the only risk flag).

## 2. Repaired opportunity measurement (AS11 and AS13; AS13 stops here)

Original opportunity screen bugs verified locally: (a) returns were computed on split-consistent **close** matrix from entry-session close to exit-session close instead of next-open to scheduled exit-open; (b) no dividend cash flows; (c) SPY used the same split-only close convention; (d) round-trip cost was fixed `(1-cr)^2` rather than actual entry/exit charges; (e) missing exit was flat gross (0) but total loss net (−1). The report also displayed raw decimal excess times 100 while labelling it bp. The corrected stage-0 local reproduction matches the frozen `opportunity_screen.json` means to 1e-12 and opportunity counts exactly for AS11/AS13 primary and control.

**Unit verification:** raw decimal **0.001** = **0.1%** = **10 bp** (`0.001 × 100 = 0.1`, `0.001 × 10,000 = 10.0`). The original reported −0.2 'bp' for primary net excess corresponds to decimal −0.001987 = −0.1987% = **−19.87 bp**.

| Study | Group | Original saved metric | Raw decimal | Percentage | Basis points |
|---|---|---|---|---|---|
| AS11 | primary | gross_mean | 0.005460 | 0.5460% | 54.60 bp |
| AS11 | primary | net_mean | 0.002659 | 0.2659% | 26.59 bp |
| AS11 | primary | net_excess_vs_spy_mean | -0.001987 | -0.1987% | -19.87 bp |
| AS11 | control | gross_mean | 0.005078 | 0.5078% | 50.78 bp |
| AS11 | control | net_mean | 0.002486 | 0.2486% | 24.86 bp |
| AS11 | control | net_excess_vs_spy_mean | -0.001792 | -0.1792% | -17.92 bp |
| AS13 | primary | gross_mean | 0.002507 | 0.2507% | 25.07 bp |
| AS13 | primary | net_mean | -0.009342 | -0.9342% | -93.42 bp |
| AS13 | primary | net_excess_vs_spy_mean | -0.014409 | -1.4409% | -144.09 bp |
| AS13 | control | gross_mean | 0.002241 | 0.2241% | 22.41 bp |
| AS13 | control | net_mean | -0.004433 | -0.4433% | -44.33 bp |
| AS13 | control | net_excess_vs_spy_mean | -0.008352 | -0.8352% | -83.52 bp |

| Study | Group | Missing-exit scenario | Opps | Missing entry | Missing exit | Gross mean | Net mean | Net median | Net p5 | Net worst | Net excess mean bp | Net excess median bp | Tail loss worst 5% | Same-period SPY mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AS11 | primary | carry missing exit | 47939 | 0.02% | 0.10% | 0.67% | 0.47% | 0.31% | -12.02% | -87.02% | -2.65 | -21.86 | -18.25% | 0.50% |
| AS11 | primary | fixed-order zero missing exit | 47939 | 0.02% | 0.10% | 0.59% | 0.39% | 0.31% | -12.11% | -100.00% | -10.37 | -22.17 | -19.63% | 0.50% |
| AS11 | control | carry missing exit | 123203 | 0.02% | 0.07% | 0.57% | 0.37% | 0.20% | -11.91% | -95.44% | -4.91 | -22.46 | -17.86% | 0.42% |
| AS11 | control | fixed-order zero missing exit | 123203 | 0.02% | 0.07% | 0.52% | 0.32% | 0.20% | -11.97% | -100.00% | -10.57 | -22.79 | -18.86% | 0.42% |
| AS13 | primary | carry missing exit | 15504 | 0.20% | 1.18% | 0.41% | 0.21% | -0.05% | -12.69% | -91.77% | -37.58 | -67.86 | -19.96% | 0.59% |
| AS13 | primary | fixed-order zero missing exit | 15504 | 0.20% | 1.18% | -0.57% | -0.77% | -0.08% | -13.88% | -100.00% | -135.77 | -72.77 | -36.99% | 0.59% |
| AS13 | control | carry missing exit | 52970 | 0.09% | 0.55% | 0.36% | 0.16% | 0.00% | -13.64% | -91.77% | -28.43 | -53.12 | -21.21% | 0.45% |
| AS13 | control | fixed-order zero missing exit | 52970 | 0.09% | 0.55% | -0.10% | -0.30% | -0.02% | -14.25% | -100.00% | -74.70 | -55.82 | -29.18% | 0.45% |

**Staged reconciliation (event means; each change added sequentially; carry/zero scenarios apply identical missing-exit assumption to gross and net within each scenario):**

| Study | Group | Stage | Gross mean | Net mean | Net excess vs SPY mean | Net worst | Missing exit |
|---|---|---|---|---|---|---|---|
| AS11 | primary | 0_original_saved_implementation | 0.55% | 0.27% | -0.20% | -100.00% | 0.10% |
| AS11 | primary | 1_open_to_open_split_adjusted_price_only | 0.65% | 0.37% | -0.09% | -100.00% | 0.10% |
| AS11 | primary | 2_add_splits_dividends_fixed_charges | 0.67% | 0.39% | -0.07% | -100.00% | 0.10% |
| AS11 | primary | 3_same_period_spy_open_total_return | 0.67% | 0.39% | -0.10% | -100.00% | 0.10% |
| AS11 | primary | 4_actual_charges_carry_missing_exit | 0.67% | 0.47% | -0.03% | -87.02% | 0.10% |
| AS11 | primary | 5_actual_charges_fixed_zero_missing_exit | 0.59% | 0.39% | -0.10% | -100.00% | 0.10% |
| AS11 | control | 0_original_saved_implementation | 0.51% | 0.25% | -0.18% | -100.00% | 0.07% |
| AS11 | control | 1_open_to_open_split_adjusted_price_only | 0.55% | 0.29% | -0.14% | -100.00% | 0.07% |
| AS11 | control | 2_add_splits_dividends_fixed_charges | 0.58% | 0.32% | -0.11% | -100.00% | 0.07% |
| AS11 | control | 3_same_period_spy_open_total_return | 0.58% | 0.32% | -0.11% | -100.00% | 0.07% |
| AS11 | control | 4_actual_charges_carry_missing_exit | 0.57% | 0.37% | -0.05% | -95.44% | 0.07% |
| AS11 | control | 5_actual_charges_fixed_zero_missing_exit | 0.52% | 0.32% | -0.11% | -100.00% | 0.07% |
| AS13 | primary | 0_original_saved_implementation | 0.25% | -0.93% | -1.44% | -100.00% | 1.18% |
| AS13 | primary | 1_open_to_open_split_adjusted_price_only | 0.35% | -0.84% | -1.34% | -100.00% | 1.18% |
| AS13 | primary | 2_add_splits_dividends_fixed_charges | 0.41% | -0.77% | -1.28% | -100.00% | 1.18% |
| AS13 | primary | 3_same_period_spy_open_total_return | 0.41% | -0.77% | -1.36% | -100.00% | 1.18% |
| AS13 | primary | 4_actual_charges_carry_missing_exit | 0.41% | 0.21% | -0.38% | -91.77% | 1.18% |
| AS13 | primary | 5_actual_charges_fixed_zero_missing_exit | -0.57% | -0.77% | -1.36% | -100.00% | 1.18% |
| AS13 | control | 0_original_saved_implementation | 0.22% | -0.44% | -0.84% | -100.00% | 0.55% |
| AS13 | control | 1_open_to_open_split_adjusted_price_only | 0.30% | -0.37% | -0.76% | -100.00% | 0.55% |
| AS13 | control | 2_add_splits_dividends_fixed_charges | 0.37% | -0.30% | -0.69% | -100.00% | 0.55% |
| AS13 | control | 3_same_period_spy_open_total_return | 0.37% | -0.30% | -0.75% | -100.00% | 0.55% |
| AS13 | control | 4_actual_charges_carry_missing_exit | 0.36% | 0.16% | -0.28% | -91.77% | 0.55% |
| AS13 | control | 5_actual_charges_fixed_zero_missing_exit | -0.10% | -0.30% | -0.75% | -100.00% | 0.55% |

Corrected methodology: entry at next regular open (signal close + 1 session), scheduled exit at entry open + H sessions (H=5 AS11, H=10 AS13); split-consistent open prices and split-adjusted dividends with ex-dates in (entry, exit]; same-period SPY open-to-open total return with SPY splits/distributions; actual fees $c=10$ bp on entry notional and exit sale proceeds (dividends are cash, not charged an exit fee); entry-missing events have 0 return and are reported; missing-exit events are shown separately under **carry** (last valid split-consistent close) and **fixed-order zero** (exit value marked zero), with gross and net using the same assumption. Full stage rows: `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/opportunity_stage_summary.csv`; units side-by-side: `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/opportunity_units_comparison.csv`.

## 3. AS11 partition, date-weighted/event-weighted outcomes and quintiles

All 124,454 unfiltered trigger signals were partitioned by signal date and frozen primary status (primary subset of control verified: True). Outcome fields are kept separate (gross, net, excess, carry vs fixed-zero missing exit); equally weighted date means and event means are both shown.

| Group | Signals | Outcome-available | Missing entry | Missing exit | Event mean net (carry) | Date-mean net (carry) | Event excess (carry) | Event mean net (zero) | Date-mean net (zero) | Tail loss worst 5% (carry) | Positive net fraction | Positive net sum (missed gain $) | Mean positive net |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| all_unfiltered | 124454 | 123203 | 0.02% | 0.07% | 0.37% | 0.03% | -0.05% | 0.32% | -0.06% | -17.86% | 51.49% | 3739.42 | 5.90% |
| uptrend_qualified | 48303 | 47939 | 0.02% | 0.10% | 0.47% | -0.01% | -0.03% | 0.39% | -0.10% | -18.25% | 52.25% | 1503.28 | 6.00% |
| other_qualifying_decline | 76151 | 75264 | 0.02% | 0.06% | 0.31% | 0.06% | -0.06% | 0.27% | -0.07% | -17.61% | 51.00% | 2236.15 | 5.83% |
| funded | 5251 | 5251 | 0.00% | 0.06% | 0.17% | -0.05% | -0.10% | 0.11% | -0.11% | -23.42% | 48.87% | 196.64 | 7.66% |
| skipped_for_capacity | 41796 | 41796 | 0.02% | 0.10% | 0.52% | 0.06% | -0.01% | 0.44% | -0.03% | -17.32% | 52.77% | 1275.71 | 5.78% |
| already_held | 879 | 879 | 0.00% | 0.00% | -0.25% | -0.24% | -0.45% | -0.25% | -0.24% | -23.49% | 47.90% | 30.73 | 7.30% |
| untradeable | 377 | 13 | 7.69% | 0.00% | -1.69% | 0.03% | 1.12% | -1.69% | 0.03% | -14.38% | 30.77% | 0.20 | 5.06% |

Paired date comparisons (dates with both groups; group A minus group B; carry scenario shown, full metrics in CSV):

| Pair (A vs B) | Metric | Dates both | A event mean | B event mean | Event diff | A date mean | B date mean | Date diff | Fraction dates A>B |
|---|---|---|---|---|---|---|---|---|---|
| funded_vs_skipped_capacity | net_carry | 1119 | 0.17% | 0.52% | -0.36% | -0.06% | 0.02% | -0.08% | 47.45% |
| funded_vs_skipped_capacity | net_excess_carry | 1119 | -0.10% | -0.01% | -0.09% | -0.33% | -0.24% | -0.08% | 47.45% |
| funded_vs_other_qualifying_decline | net_carry | 1310 | 0.17% | 0.31% | -0.15% | -0.06% | -0.02% | -0.04% | 48.55% |
| funded_vs_other_qualifying_decline | net_excess_carry | 1310 | -0.10% | -0.06% | -0.04% | -0.32% | -0.28% | -0.04% | 48.55% |
| uptrend_qualified_vs_other_qualifying_decline | net_carry | 1466 | 0.47% | 0.31% | 0.16% | -0.01% | 0.07% | -0.07% | 51.77% |
| uptrend_qualified_vs_other_qualifying_decline | net_excess_carry | 1466 | -0.03% | -0.06% | 0.04% | -0.29% | -0.21% | -0.07% | 51.77% |
| skipped_capacity_vs_other_qualifying_decline | net_carry | 1266 | 0.52% | 0.31% | 0.21% | 0.06% | 0.04% | 0.03% | 52.53% |
| skipped_capacity_vs_other_qualifying_decline | net_excess_carry | 1266 | -0.01% | -0.06% | 0.05% | -0.23% | -0.26% | 0.03% | 52.53% |

Within-date quintiles of triggering five-day decline (quintile 1 = deepest decline / most negative R5; fixed before future prices across all unfiltered triggers that date):

| Q | Mean R5 (uptrend) | N uptrend | Uptrend net | N other | Other net | Diff bp | N funded | Funded net | N capacity | Capacity-skipped net | Uptrend missing entry | Uptrend missing exit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | -11.47% | 9236 | 0.72% | 16262 | 0.36% | 35.54 | 3442 | 0.40% | 5460 | 1.00% | 0.02% | 0.12% |
| 2 | -7.88% | 9486 | 0.53% | 15406 | 0.33% | 19.65 | 909 | -0.71% | 8315 | 0.68% | 0.03% | 0.05% |
| 3 | -6.66% | 9667 | 0.47% | 15199 | 0.24% | 22.56 | 458 | 0.33% | 8986 | 0.47% | 0.03% | 0.11% |
| 4 | -5.87% | 9992 | 0.38% | 14900 | 0.29% | 8.99 | 281 | -0.18% | 9477 | 0.41% | 0.02% | 0.12% |
| 5 | -5.27% | 9922 | 0.28% | 14384 | 0.33% | -5.26 | 161 | 0.32% | 9558 | 0.29% | 0.00% | 0.07% |

Per-date partition counts and event-level evidence are saved in `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/as11_date_partitions.csv` and `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/as11_partition_events.parquet`.

## 4. Deterministic opportunity-count-matched placebo paths (500 seeds 11001–11500)

Each placebo draws, before prices, the same number of signals per date as the uptrend rule uniformly without replacement from the unfiltered trigger set, preserves original decline ranking (ordering by R5), and uses identical 20-slot/cash/holding/order and stress rules. These are deterministic reregistered paths, not independent historical episodes.

| Metric | Actual | Placebo mean | Placebo median | P5 | P95 | Actual percentile | Actual − mean |
|---|---|---|---|---|---|---|---|
| ending_nav | 99558.10973 | 88386.86801 | 85157.63154 | 60577.30658 | 123323.10454 | 73.4 | 11171.24172 |
| cagr | -0.00074 | -0.02379 | -0.02667 | -0.08087 | 0.03590 | 73.4 | 0.02304 |
| max_drawdown_abs | 0.41973 | 0.44931 | 0.44512 | 0.33222 | 0.57722 | 36.8 | -0.02958 |
| ending_nav_stress_zero | 86350.87712 | 74268.73571 | 71732.64373 | 46260.77306 | 108182.28376 | 75.0 | 12082.14141 |
| cagr_stress_zero | -0.02439 | -0.05353 | -0.05436 | -0.12163 | 0.01332 | 75.0 | 0.02914 |
| max_drawdown_abs_stress_zero | 0.52770 | 0.54106 | 0.54675 | 0.40622 | 0.68297 | 43.0 | -0.01336 |
| filled_entries | 5251.00000 | 5123.21200 | 5149.50000 | 4634.95000 | 5522.00000 | 64.0 | 127.78800 |
| fills | 10499.00000 | 10242.82800 | 10296.00000 | 9263.95000 | 11043.00000 | 64.0 | 256.17200 |
| mean_utilization | 0.77664 | 0.78709 | 0.78600 | 0.77261 | 0.80514 | 14.6 | -0.01045 |
| mean_cash_fraction | 0.22311 | 0.21262 | 0.21370 | 0.19465 | 0.22707 | 85.4 | 0.01049 |
| mean_positions | 19.39625 | 19.52171 | 19.51941 | 19.43902 | 19.62664 | 1.0 | -0.12545 |
| annualized_traded_notional_over_mean_nav | 69.79775 | 68.41273 | 68.87425 | 62.44498 | 73.23436 | 62.2 | 1.38503 |

**Remaining difference in deployed capital (same opportunity count):** filled_entries: actual 5251.00000 vs placebo mean 5123.21200 (diff +127.78800, pct 64.0); fills: actual 10499.00000 vs placebo mean 10242.82800 (diff +256.17200, pct 64.0); mean_utilization: actual 0.77664 vs placebo mean 0.78709 (diff -0.01045, pct 14.6); mean_cash_fraction: actual 0.22311 vs placebo mean 0.21262 (diff +0.01049, pct 85.4); mean_positions: actual 19.39625 vs placebo mean 19.52171 (diff -0.12545, pct 1.0); annualized_traded_notional_over_mean_nav: actual 69.79775 vs placebo mean 68.41273 (diff +1.38503, pct 62.2); fees: actual 41665.56692 vs placebo mean 37153.58170 (diff +4511.98521, pct 82.6). The actual trend schedule deploys slightly **less** average utilization/positions and holds slightly more cash than placebo paths, while making ~2.5% more filled entries/turnover; the modest CAGR/ending-NAV advantage over the placebo mean (73.4th percentile) is therefore not explained by more deployed capital.

## 5. Identical-opportunity return decomposition, window shift, funded delay and sensitivities

**Decomposition (next-open to following-open contribution and remainder through original scheduled exit; additive contributions sum exactly to total gross):**

| Group | Paired count | First-session contrib mean | Remainder contrib mean | Total gross mean | First share of total | First excess vs SPY | Remainder excess vs SPY | Total excess vs SPY | Sum identity max abs diff |
|---|---|---|---|---|---|---|---|---|---|
| AS11_primary_all_opportunities | 47891 | 0.19% | 0.49% | 0.67% | 27.59% | 0.09% | 0.09% | 0.18% | 4.440892098500626e-16 |
| AS11_primary_funded_opportunities | 5248 | 0.13% | 0.24% | 0.37% | 35.07% | 0.07% | 0.03% | 0.10% | 2.220446049250313e-16 |
| AS11_control_all_opportunities | 123104 | 0.11% | 0.47% | 0.58% | 18.63% | 0.06% | 0.09% | 0.16% | 4.440892098500626e-16 |

**Fixed-signal holding-window shift one session (entry/exit shifted +1 session, paired valid windows only):**

| Group | Paired windows | Unshifted gross | Shifted gross | Gross diff | Frac shifted better | Unshifted net | Shifted net | Net diff | Net-excess diff |
|---|---|---|---|---|---|---|---|---|---|
| AS11_primary_all_opportunities | 47874 | 0.68% | 0.51% | -0.17% | 47.96% | 0.48% | 0.31% | -0.16% | -0.14% |
| AS11_primary_funded_opportunities | 5247 | 0.37% | 0.18% | -0.19% | 48.69% | 0.17% | -0.02% | -0.19% | -0.19% |
| AS11_control_all_opportunities | 123016 | 0.58% | 0.51% | -0.07% | 48.82% | 0.38% | 0.31% | -0.07% | -0.11% |

**Funded one-session delay (same signal set, but slot availability/funding decisions occur at shifted dates):**

| Metric | Normal primary | Funded delay 1 session | Delta |
|---|---|---|---|
| Ending NAV | $99,558.11 | $63,973.89 | $-35,584.22 |
| CAGR | -0.07% | -7.24% | -7.17 pp |
| Max drawdown | -41.97% | -55.54% | -13.56 pp |
| Filled entries | 5251 | 5006 | -245 |
| Total buy+sell fills | 10499 | 10008 | -491 |
| Mean utilization | 77.66% | 78.36% | +0.70 pp |
| Ending unresolved | 13.27% | 19.56% | +6.30 pp |
| Signals changing status | — | 1923 | 1923 of 5251 changed slot outcome |

The funded delay matches the frozen delay account to a cent (PASSED) and changes 1923 signal statuses (for example {'skipped_full->filled': 572, 'filled->skipped_full': 748, 'skipped_full->skipped_held': 310, 'skipped_held->filled': 28, 'skipped_held->skipped_full': 121, 'filled->skipped_held': 88, 'skipped_full->skipped_exit_past_end': 13, 'skipped_insufficient_cash->filled': 12, 'skipped_full->skipped_insufficient_cash': 8, 'filled->skipped_insufficient_cash': 22, 'skipped_missing_open->filled': 1}). This contrasts with the fixed-signal opportunity shift: when the opportunity window alone shifts, no slot competition changes; in the funded account, delayed entries/exits reallocate scarce slots across future dates.

**Strongest-year sensitivity (drop full calendar year from both return streams without resetting capital):**

| Selection rule | Year dropped | Strategy year return | SPY year return | Year excess pp | Strategy cumulative after drop | SPY cumulative after drop | Relative cumulative after drop pp |
|---|---|---|---|---|---|---|---|
| strongest_absolute_strategy_full_year | 2023 | 20.92% | 25.23% | -4.30 | -17.67% | 56.30% | -73.97 |
| strongest_relative_excess_vs_spy_full_year | 2022 | -9.55% | -17.93% | +8.39 | 10.06% | 138.51% | -128.45 |

**Largest unresolved name sensitivity:** largest ending unresolved claim is **FRO** (asset 1627, end value $4,597.74, locked dollar-days 4,556,358.04, missing open/close days 991/991). Sole claim zero-mark ending NAV: $94,960.37 vs $99,558.11; full fixed-order stress ending NAV $86,350.88 (CAGR -2.44%). Removing its 19 signals changes ending NAV to $101,553.84 (Δ $+1,995.73), CAGR to 0.26% (Δ +0.33 pp), max drawdown to -39.89% (Δ -2.08 pp).

## Mandatory SPY benchmark and inherited tolerance flag

| Strategy | Cost bp | Ending NAV | CAGR | Max drawdown | Unresolved end |
|---|---|---|---|---|---|
| SPY_single_purchase_0bp | 0.0 | $196,114.74 | 12.00% | -24.12% | 0.00% |
| SPY_single_purchase_10bp | 10.0 | $195,733.18 | 11.96% | -24.12% | 0.00% |
| SPY_single_purchase_25bp | 25.0 | $195,162.26 | 11.91% | -24.12% | 0.00% |
| SPY_dividend_reinvested_10bp | 10.0 | $199,904.59 | 12.36% | -24.47% | 0.00% |

SPY single purchase 10 bp ending NAV **$195,733.18** is mandatory for comparison. AS11 primary ending unresolved 13.27% / mean 8.29% and control 15.11% / 10.12% (and AS13 primary 91.34% / 66.07%) exceed inherited 1% tolerance; the frozen accounts and repaired opportunities remain **DATA_LIMITED**, not VERIFIED evidence. No promotion, parameter optimization, new thresholds/filters, model search or live changes were performed.

## Reproducibility, tests, hashes, wall time and evidence paths

```bash
.venv/bin/python -m experiments.as11r.runner --config config/as11r_v1.json --run-id as11r_v1_20261217
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217`; log: `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/run.log`; test log: `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/pytest.log` (5 passed)
- Required docs: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS11R_REPORT.md`, `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS11R_SUMMARY.csv`; checksums: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS11R_CHECKSUMS.json`
- Freeze manifest: `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/freeze_manifest.json`; implementation SHA256 `bb9b283e0a3045171e70400b7899abe55902479540928f47f3f00905305afec2`; config SHA256 `789a8cfbc20b20ce2cc5e016a649570f3f936aa0bace64a23c5295e8c9efde3a`; input fingerprint `4b7a5d390cec168aedfc8ff5a644180f7866596981b3016f4821072da9ae204a`
- Evidence paths: Step1 `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/step1_reproduction.json`, Step2 `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/step2_opportunity_repair.json`, `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/opportunity_stage_summary.csv`, `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/opportunity_units_comparison.csv`; Step3 `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/step3_partition.json`, `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/as11_partition_events.parquet`; Step4 `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/step4_placebo.json`, `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/as11_placebo_paths.csv`; Step5 `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/step5_timing.json`, `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/as11_funded_delay.json`
- Wall time: 107.31 s; peak RSS: 1441.6 MB; dedicated tests: 5 passed; all original AS11/AS13 artifacts untouched (hashes verified in freeze manifest).

Document artifact hashes are recorded after writing in `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS11R_CHECKSUMS.json` and `/mnt/nas_nfs/dev/s104/alpha_search/output/as11r/as11r_v1_20261217/checksums.json`; the report does not self-reference its own hash. No live use, promotion, parameter search or higher-order test is authorized. This is bounded offline diagnostic evidence.
