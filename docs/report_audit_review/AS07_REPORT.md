# AlphaSearch07: Which Stock Rankings Merit a Funded Replay?

Verdict: **DATA_SENSITIVE**

Run `as07_v1_20261217` · Generated 2026-12-17T02:12:11.857966+00:00 · Economic screen on the frozen AS05 panel · 2021-01-04 to 2026-12-14

## Decision first

The screen returned **DATA_SENSITIVE**: one or more signals had an apparent advantage that changed sign under the missing-exit zero-value stress, and no rule qualified under both exit valuations. Flagged rules: M6.

**No live use is authorized.** This is an opportunity screen of independent one-month cohorts, not realized multi-year portfolio CAGR or a self-financing strategy.

## All rules: complete-month economics (monthly excess in bp)

| Rule | Status | Mean net 10bp base | Mean net 10bp stress | Mean excess SPY base 10bp | Median excess SPY base | Mean excess SPY stress | Median excess SPY stress | Mean excess M12 base | Median excess M12 base | Mean excess M12 stress | Mean excess pop. base | Median excess pop. base | Mean excess SPY 25bp base | Mean excess SPY 0bp base |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| M12 | FAIL | 106.2 | -5.8 | -4.2 | -0.3 | -116.2 | -100.3 | 0.0 | 0.0 | 0.0 | 43.9 | 14.6 | -34.1 | 15.7 |
| M6 | DATA_SENSITIVE | 121.8 | -79.6 | 11.4 | 95.6 | -190.1 | -132.2 | 15.6 | 9.9 | -73.9 | 59.5 | 26.6 | -18.3 | 31.3 |
| REV | FAIL | 2.0 | -16.2 | -108.5 | -158.6 | -126.6 | -160.1 | -104.2 | -110.6 | -10.4 | -60.3 | -126.2 | -138.2 | -88.6 |
| LOWVOL | FAIL | 42.8 | -211.3 | -67.6 | -70.0 | -321.8 | -340.5 | -63.4 | -68.8 | -205.5 | -19.5 | -0.1 | -96.9 | -48.0 |
| PULLBACK | FAIL | 93.0 | 63.5 | -17.4 | -1.8 | -46.9 | -50.8 | -13.2 | -2.6 | 69.3 | 30.7 | 68.1 | -47.3 | 2.6 |
| LIQUID | FAIL | 72.1 | 55.7 | -38.3 | -36.8 | -54.7 | -38.4 | -34.1 | -84.2 | 61.5 | 9.8 | 8.2 | -68.2 | -18.3 |
| POPULATION | reference | 62.3 | 5.2 | -48.1 | -57.7 | -105.2 | — | — | — | — | — | — | — | — |

**Biggest caveat:** the six comparisons share names and dates, use the historical AS05 identity/action panel without a settlement repair, and an apparent positive base advantage can change sign when missing exits are stressed to zero. The panel manifest also has a non-material checksum mismatch for the diagnostic sidecar `validation.json` (all material scoring inputs match their manifest hashes).

**Reusable discovery:** the continuous single-purchase 10 bp SPY account reconstructed from raw cached SPY bars and ex-date distributions ended at $195,733.18 versus the reported $195,733.18 (difference $0.0043); CAGR 11.96%, max drawdown -24.12%.

## Missing exits, stress sensitivity and case file

Case file rows: 494 rule-level rows (59 missing-entry, 435 missing-exit; 369 unique asset-period issues). Cases are in `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS07_CASES.csv`; counts, dollars and stress contribution to mean monthly return:

| Rule | Missing entries | Missing exits | Missing-exit base value | Missing-exit stress value | Difference | Dividends cash | Stress contribution to mean monthly return (bp) |
|---|---:|---:|---:|---:|---:|---:|---:|
| M12 | 12 | 81 | $79,512.79 | $0.00 | $79,512.79 | $0.00 | 112.0 |
| M6 | 12 | 121 | $143,060.10 | $10.74 | $143,049.36 | $10.74 | 201.5 |
| REV | 3 | 15 | $12,885.63 | $0.00 | $12,885.63 | $0.00 | 18.1 |
| LOWVOL | 27 | 184 | $183,536.21 | $72.19 | $183,464.02 | $72.19 | 254.2 |
| PULLBACK | 5 | 21 | $20,947.64 | $32.98 | $20,914.66 | $32.98 | 29.5 |
| LIQUID | 0 | 13 | $11,641.07 | $1.87 | $11,639.20 | $1.87 | 16.4 |

Base retains the last valid split-consistent close strictly before the intended opening exit (no fill fee); stress values the remaining equity claim at zero while preserving known cash flows. Missing entries leave cash uninvested.

## Uncertainty, utilization, costs and subperiods

| Rule | Pos. month base | Pos. month stress | 5th pct base (bp) | Worst interval base (bp) | 2021-23 base (bp) | 2021-23 stress (bp) | 2024-26 base (bp) | 2024-26 stress (bp) | Ex-best-year base (bp) | Ex-best-year stress (bp) | Filled exposure | Unresolved exposure base | Mean cost 10bp ($) | Avg daily utilization | Worst cohort DD | Bootstrap 95% base (bp) | Bootstrap 95% stress (bp) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| M12 | 49.30% | 43.66% | -969.6 | -2185.7 | -36.5 | -167.9 | 29.0 | -63.0 | -33.9 (excl 2022) | -140.3 (excl 2025) | 99.85% | 1.11% | $199.57 | 99.81% | -26.05% | [-139.0, 138.1] | [-250.6, 20.2] |
| M6 | 52.11% | 42.25% | -1017.3 | -2706.6 | 3.9 | -176.1 | 19.2 | -204.4 | -38.6 (excl 2025) | -219.3 (excl 2025) | 99.83% | 1.92% | $198.82 | 99.82% | -32.12% | [-165.0, 210.1] | [-340.7, -22.3] |
| REV | 36.62% | 36.62% | -878.1 | -1496.5 | -65.7 | -91.6 | -152.4 | -162.6 | -133.7 (excl 2021) | -150.0 (excl 2021) | 99.96% | 0.18% | $199.68 | 99.93% | -30.59% | [-248.7, 21.8] | [-266.1, 1.4] |
| LOWVOL | 35.21% | 21.13% | -576.2 | -695.3 | -52.5 | -332.4 | -83.1 | -310.8 | -103.6 (excl 2022) | -342.7 (excl 2022) | 99.65% | 2.53% | $196.94 | 99.53% | -8.90% | [-128.3, -4.1] | [-390.2, -250.3] |
| PULLBACK | 49.30% | 45.07% | -478.0 | -618.9 | -2.5 | -34.7 | -32.7 | -59.4 | -40.0 (excl 2022) | -64.2 (excl 2022) | 99.93% | 0.29% | $200.32 | 99.86% | -14.09% | [-68.8, 36.6] | [-97.0, 5.6] |
| LIQUID | 42.25% | 42.25% | -446.7 | -753.6 | -68.0 | -86.1 | -7.8 | -22.5 | -50.3 (excl 2025) | -66.6 (excl 2025) | 100.00% | 0.17% | $200.44 | 99.94% | -15.03% | [-95.2, 20.8] | [-111.5, 5.5] |

Complete-month results cover 71 intervals; the partial final interval is excluded from ranking and reported separately below.

### Yearly mean monthly excess vs continuous SPY (bp; complete months, base / stress)

| Rule | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (11 complete months) |
|---|---:|---:|---:|---:|---:|---:|
| M12 | -157.5 / -256.1 | 141.7 / -10.8 | -93.6 / -236.8 | 32.8 / -70.8 | 66.6 / 2.2 | -16.3 / -125.8 |
| M6 | 42.0 / -112.9 | 3.2 / -197.7 | -33.6 / -217.7 | -68.9 / -230.9 | 257.4 / -46.2 | -144.6 / -348.0 |
| REV | 15.4 / -11.8 | -147.3 / -178.1 | -65.4 / -84.9 | -207.3 / -216.0 | -91.5 / -105.0 | -158.9 / -167.2 |
| LOWVOL | -92.3 / -325.4 | 109.3 / -218.8 | -174.4 / -452.9 | -101.9 / -295.1 | -112.3 / -321.8 | -30.8 / -316.0 |
| PULLBACK | -19.3 / -51.9 | 93.4 / 38.2 | -81.8 / -90.5 | -96.0 / -96.0 | -42.0 / -85.3 | 46.5 / 8.9 |
| LIQUID | -114.8 / -118.2 | -91.6 / -123.8 | 2.5 / -16.2 | -42.3 / -50.7 | 20.4 / 4.0 | -0.9 / -20.4 |

### Partial final interval only (2026-11-30 signal to final close; excluded from decision)

| Rule | Base return 10bp (bp) | Stress return 10bp (bp) | Continuous SPY return 10bp (bp) | Base excess (bp) | Stress excess (bp) |
|---|---:|---:|---:|---:|---:|
| M12 | -436.8 | -436.8 | -501.0 | 64.3 | 64.3 |
| M6 | -196.1 | -196.1 | -501.0 | 304.9 | 304.9 |
| REV | -956.2 | -956.2 | -501.0 | -455.2 | -455.2 |
| LOWVOL | -467.5 | -767.6 | -501.0 | 33.5 | -266.5 |
| PULLBACK | -476.8 | -476.8 | -501.0 | 24.3 | 24.3 |
| LIQUID | -551.9 | -551.9 | -501.0 | -50.9 | -50.9 |

Bootstrap: 2000 paired 6-month circular block resamples, seed 20263903, identical date draws across all rules and policies; intervals are descriptive and selection uncertainty remains.

## Decision detail and exact failures

- **M12** — FAIL: mean_excess_spy_ge_20bp_10bp_base; mean_excess_spy_ge_20bp_10bp_stress; positive_excess_2021_23_base; positive_excess_2021_23_stress; positive_excess_2024_26_stress; positive_excess_25bp_base; positive_excess_25bp_stress; positive_best_year_excluded_base; positive_best_year_excluded_stress
- **M6** — DATA_SENSITIVE: DATA_SENSITIVE: mean excess vs SPY changes sign under missing-exit stress (11.4 bp base vs -190.1 bp stress); mean_excess_spy_ge_20bp_10bp_base; mean_excess_spy_ge_20bp_10bp_stress; positive_excess_2021_23_stress; positive_excess_2024_26_stress; positive_excess_25bp_base; positive_excess_25bp_stress; positive_mean_vs_m12_10bp_stress; positive_best_year_excluded_base; positive_best_year_excluded_stress
- **REV** — FAIL: mean_excess_spy_ge_20bp_10bp_base; mean_excess_spy_ge_20bp_10bp_stress; positive_excess_2021_23_base; positive_excess_2021_23_stress; positive_excess_2024_26_base; positive_excess_2024_26_stress; positive_excess_25bp_base; positive_excess_25bp_stress; positive_mean_vs_m12_10bp_base; positive_mean_vs_m12_10bp_stress; positive_best_year_excluded_base; positive_best_year_excluded_stress
- **LOWVOL** — FAIL: mean_excess_spy_ge_20bp_10bp_base; mean_excess_spy_ge_20bp_10bp_stress; positive_excess_2021_23_base; positive_excess_2021_23_stress; positive_excess_2024_26_base; positive_excess_2024_26_stress; positive_excess_25bp_base; positive_excess_25bp_stress; positive_mean_vs_m12_10bp_base; positive_mean_vs_m12_10bp_stress; positive_best_year_excluded_base; positive_best_year_excluded_stress
- **PULLBACK** — FAIL: mean_excess_spy_ge_20bp_10bp_base; mean_excess_spy_ge_20bp_10bp_stress; positive_excess_2021_23_base; positive_excess_2021_23_stress; positive_excess_2024_26_base; positive_excess_2024_26_stress; positive_excess_25bp_base; positive_excess_25bp_stress; positive_mean_vs_m12_10bp_base; positive_best_year_excluded_base; positive_best_year_excluded_stress
- **LIQUID** — FAIL: mean_excess_spy_ge_20bp_10bp_base; mean_excess_spy_ge_20bp_10bp_stress; positive_excess_2021_23_base; positive_excess_2021_23_stress; positive_excess_2024_26_base; positive_excess_2024_26_stress; positive_excess_25bp_base; positive_excess_25bp_stress; positive_mean_vs_m12_10bp_base; positive_best_year_excluded_base; positive_best_year_excluded_stress

Gross spread (0 bp) is shown in the first table as `Mean excess SPY 0bp base`; a negative gross spread is distinguished from turnover-driven net failure. Rules are shown even when failing.

## Panel validation and audit

- Panel: `/mnt/nas_nfs/dev/s104/alpha_search/output/as05/as05_v1_20261216` cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05/as05_v1_20261216/cache/panel_3688ce5c3604f6e0fdf3`; 1747 sessions, 9771 assets; manifest fingerprint 3688ce5c3604f6e0fdf3d5813539cb83e8f4999642d3190084c770a1957c5a06; material scoring inputs match manifest: True; manifest issues: ['manifest checksum mismatch validation.json'].
- Action/data inputs: splits rows 2599; dividend rows 53676 ({'CD': 52931, 'SC': 745}); confirmed spinoff/corporate-action events 7; no shared cache rebuild was performed.
- Selection audit: 72 signals; 0 M12 top-100 mismatches against `stage_a/primary_selections.parquet` (logged in run directory); LOWVOL missing scores 0; complete periods 71 plus 1 partial final interval.
- Continuous SPY reconciliation: reconstructed 10 bp ending NAV $195,733.18 vs reported $195,733.18; absolute difference $0.0043; within $0.01 True; CAGR 11.96%; max drawdown -24.12%. Mean monthly SPY return over the 72 intervals: matched round-trip 85.7 bp vs continuous single-purchase interval 101.9 bp at 10 bp. Decisions use continuous SPY interval returns; matched round-trip returns are also saved in the run artifacts.
- Tests: `tests/test_as07.py` return code 0; summary 3 passed in 2.47s.
- Data limitations: this panel inherits original AS05 historical identity/action limitations; monthly cohorts reset and do not compound fictional exit proceeds; utilization and worst within-cohort drawdown are descriptive cohort measures, not portfolio CAGR or portfolio drawdown.

## Reproducibility

```bash
.venv/bin/python -m experiments.as07.runner --config config/as07_rank_screen_v1.json --run-id as07_v1_20261217
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/as07/as07_v1_20261217`
- Summary CSV: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS07_SUMMARY.csv`
- Case CSV: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS07_CASES.csv`
- Decisions JSON: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS07_DECISIONS.json`
- Checksums JSON: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS07_CHECKSUMS.json`
- Artifact manifest: `/mnt/nas_nfs/dev/s104/alpha_search/output/as07/as07_v1_20261217/artifacts_manifest.json`
- Panel manifest hash: `b248855bb17b7bc8029763e011e60f73073d8e5cdb48d7be571fd9f31b32ac5c`
- Config hash: `7958708426f91f1cfd4b15603f7ce0049a63a2d2266897ed2999924ba7d0d421`
- Implementation hash: `e6c35f1dce699a1939ae4f98064a5ce17b926d58f9af78a300bb12cc50ce2755`
- Freeze manifest hash: `9e96620513856cd2d8b75201046809a1c61bf65d028b85dccc58db0660440ef1`
- Observed wall time: 5.66 s; peak memory: 527.5 MB

Preserve the frozen manifest, panel verification, detailed return matrix and case files on NAS. Only compact evidence is committed.
