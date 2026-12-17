# AlphaSearch05R: Settlement and Identity Reconciliation

Verdict: **DATA_LIMITED**  
Generated: 2026-12-17T01:53:16.122151+00:00 · Run `as05r_v1_20261217` · Period 2021-01-04 to 2026-12-14

## Verdict first

Unverified terminal claims remain and unresolved ending mark 44.87% of NAV exceeds 1% audit tolerance; mean unresolved exposure 27.80% exceeds 1% audit tolerance

The corrected engine, causal tests and independent reconciliation passed, but unverified terminal claims remain outside the 1% audit tolerances. No live use or nomination is authorized.

## Before/after economics at 10 bp (continuous account)

| Row | Selection / valuation | Ending NAV | CAGR | Max DD | Tradable exposure | Idle cash | Locked exposure | Avg positions | Mean annual turnover | Costs | Missing entries | Skipped fills | Unresolved ending | Unresolved claims | Unresolved % NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Frozen AS05 carry | $160,180.35 | 8.25% | -39.14% | 62.88% | 7.03% | 29.62% | 99.9 | 6.110 | $4,587.02 | 2 | 2 | $72,408.62 | $72,408.62 | 45.20% |
| 2 | Corrected valuation/bookkeeping, original selections | $160,180.35 | 8.25% | -39.14% | 62.88% | 7.03% | 29.62% | 99.9 | 6.110 | $4,587.02 | 2 | 2 | $72,408.62 | $57,442.49 | 45.20% |
| 3 | Verified continuity/settlement, original selections mapped | $161,005.90 | 8.34% | -40.42% | 64.82% | 7.07% | 27.68% | 100.0 | 6.233 | $4,628.42 | 2 | 2 | $70,034.78 | $64,224.78 | 43.50% |
| 4 | Corrected primary (rebuilt eligibility/ranks) | $146,053.83 | 6.58% | -42.93% | 65.64% | 6.53% | 27.40% | 100.0 | 6.372 | $4,517.41 | 2 | 2 | $65,537.20 | $61,004.60 | 44.87% |

Unresolved ending is suspended equities plus unresolved terminal claims; unresolved claims excludes still-suspended temporary gaps. Row 1 uses the frozen AS05 unresolved claim series. Missing entries and skipped fills both count unfilled target allocations because of missing opens or insufficient cash.
### Stepwise changes

| Step | Δ NAV | Δ CAGR | Δ Max DD | Δ Tradable exp. | Δ Idle cash | Δ Locked exp. | Δ Avg positions | Δ Turnover | Δ Costs | Δ Missing + skipped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 → 2 | $0.00 | +0.00 pp | +0.00 pp | -0.00 pp | -0.00 pp | -0.00 pp | 0.0 | 0.000 | $0.00 | 0 |
| 2 → 3 | $825.55 | +0.09 pp | -1.28 pp | +1.93 pp | +0.04 pp | -1.94 pp | 0.0 | 0.123 | $41.40 | 0 |
| 3 → 4 | $-14,952.08 | -1.76 pp | -2.50 pp | +0.83 pp | -0.54 pp | -0.29 pp | -0.0 | 0.139 | $-111.00 | 0 |

### Corrected primary costs and fixed-order zero-value sensitivity

| Cost | Carry ending NAV | Carry CAGR | Carry max DD | Fixed-order stress ending NAV | Stress CAGR | Stress max DD | Carry class | Stress class |
|---|---:|---:|---:|---:|---:|---:|---|---|
| 0 bp | $151,902.39 | 7.29% | -42.16% | $84,934.80 | -2.71% | -60.53% | — | — |
| 5 bp | $148,955.79 | 6.93% | -42.54% | $82,703.83 | -3.14% | -61.06% | — | — |
| 10 bp | $146,053.83 | 6.58% | -42.93% | $80,516.62 | -3.58% | -61.59% | ARCHIVE_EARLY | ARCHIVE_EARLY |
| 25 bp | $137,659.32 | 5.52% | -44.06% | $74,227.63 | -4.89% | -63.15% | — | — |

The fixed-order zero-value sensitivity applies a haircut to the same recorded holdings at each missing close, restores observed value on resumption, and never transfers the haircut to cash, receivables or order sizing. It replaces the old dynamic zero run, which is reported only as a frozen comparison.

### 2024 slice at 5 bp and January 2024 fresh start

| Account | 2024 return | SPY 2024 return | 2024 max DD (strategy / SPY) |
|---|---:|---:|---|
| Frozen AS05 continuous | 14.89% | 23.85% | -9.59% / -8.09% |
| Corrected primary continuous | 13.69% | 23.85% | -10.10% / -8.09% |
| Corrected primary fresh start Jan 2024 (Dec 2023 signal) | 28.75% | 25.50% | -15.75% / -8.36% |
| Row 2 fresh start Jan 2024 | 30.11% | 25.50% | -15.60% / -8.36% |
| Row 3 fresh start Jan 2024 | 30.74% | 25.50% | -15.80% / -8.36% |

Inherited-portfolio effect on the 2024 comparison: continuous corrected primary 13.69% vs fresh start 28.75%; difference -15.05 pp.

### Diagnostics only (never executable or bounds)

| Diagnostic | Ending NAV | CAGR | Max DD | Unresolved ending | Synthetic cash | Classification |
|---|---:|---:|---:|---:|---:|---|
| Corrected primary carry | $146,053.83 | 6.58% | -42.93% | $65,537.20 | $0.00 | ARCHIVE_EARLY |
| After 20 missing closes: isolate claim outside slot count, cash unavailable | $141,965.30 | 6.07% | -43.00% | $59,374.09 | $0.00 | ARCHIVE_EARLY |
| After 20 missing closes: hypothetical 100% settlement at split-adjusted last mark | $166,386.01 | 8.94% | -44.90% | $1,893.78 | $84,273.37 | ARCHIVE_EARLY |

## Cause table and residual uncertainty

| Cause | Cases | Ending cases | Frozen ending claims | Unresolved frozen ending | Ending economic value | Locked dollar-days | Stale days | Reserved slot-days |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| delisting_cutoff_without_documented_terms | 54 | 54 | 51 | 51 ($60,837.73) | $63,960.58 | $53,235,310.36 | 48420 | 48420 |
| same_ticker_identity_change_unverified_continuity | 11 | 8 | 2 | 2 ($2,075.65) | $8,343.95 | $8,795,944.17 | 8894 | 8894 |
| verified_same_share_class_ticker_change | 8 | 7 | 7 | 0 ($0.00) | $9,495.24 | $7,929,834.55 | 6118 | 6118 |
| raw_bar_gap_or_directory_disappearance | 5 | 0 | 0 | 0 ($0.00) | $0.00 | $4,736.72 | 14 | 14 |

- Frozen AS05 interruptions: 69 unique cases across 69 assets (60 ending claims on 60 assets; 9 resumed cases). Stale-mark log observations reconciled: 55467 (unique asset-sessions 55467); daily missing-close held days 55467; missing-open held days 55467; reserved slot-days 55467; locked dollar-days/value-days $61,690,241.62; longest age 1475 sessions; cases with a first missed exit 64; excluded replacement target occurrences 2650.
- Combined unique cases across frozen and corrected paths: 78 across 75 assets; additional corrected-path cases: 9; combined stale days 63446; reserved slot-days 63446; locked dollar-days/value-days $69,965,825.79; longest age 1475 sessions; cases with first missed exit 73; cases with excluded replacement targets 73; cases with raw bars present on missing dates 9; cases with raw rows after end 9.
- Unresolved ending mark: $65,537.20 / NAV 44.87% (claims-only fraction 41.77%); mean unresolved exposure 27.80%. Frozen audit tolerances: 1% ending and 1% mean unresolved exposure.
- Stage A classifications: corrected carry **ARCHIVE_EARLY**, fixed-order stress **ARCHIVE_EARLY**, isolate diagnostic **ARCHIVE_EARLY**, settlement diagnostic **ARCHIVE_EARLY**.
- Reconciliation passed: yes; unverified terminal claims remain: True.
- Ending classification of corrected primary: cash $80,511.01; receivables $5.61; tradable equities $0.00; suspended equities $4,532.60; unresolved claims $61,004.60; sum equals ending NAV $146,053.83.
- Split stale-mark reciprocal adjustments in corrected primary: 0 held-position events coincided with missing closes (the fixture separately verifies reciprocal share/mark adjustment); daily tradability is classified separately from reserved slots (mean reserved slots 33.97). Verified settlement events applied in corrected primary: 0 (stock conversions 0; documented extinguishments 0). Local reference/action tables contain no documented merger/delisting consideration terms, so unresolved terminal claims remain at the split-adjusted last valid mark and never infer consideration from the last quote.
- Smallest missing source/event set by affected dollar-days: documented terminal consideration/payment terms and continuity evidence for 59 unresolved ending cases in the corrected primary ($65,537.20 ending mark; $53,374,576.78 locked dollar-days), and 53 unresolved frozen AS05 ending claims ($62,913.38 ending mark; $51,274,419.84 locked dollar-days); leading source gap is delisting_cutoff_without_documented_terms (52 cases, $48,312,492.52 locked dollar-days). Top corrected-primary unresolved ending cases: ['FPRX', 'MIK', 'HOME', 'APHA', 'MDP', 'MWK', 'HMHC', 'GSKY', 'APTS', 'SRRA', 'CPLG', 'APR', 'PSXP', 'MIME', 'RRD'].
- Why limited: unresolved ending mark 44.87% of NAV exceeds 1% audit tolerance; mean unresolved exposure 27.80% exceeds 1% audit tolerance.

## Validation and audit

- Supplied `audit_fixtures`: original signature {'carry_end': 100000.0, 'tradable_end': 150000.0, 'cash_if_no_future_bar': 25000.0, 'cash_if_later_resumption': 0.0, 'split_day_nav': 150000.0}; corrected signature {'carry_end': 100000.0, 'tradable_end': 150000.0, 'cash_if_no_future_bar': 0.0, 'cash_if_later_resumption': 0.0, 'split_day_nav': 100000.0}; passed: True.
- Frozen AS05 reconciliation to report within $0.01: passed **True**; carry/spy/zero/zero-spy ending NAVs $160,180.35 / $195,733.18 / $89,074.29 / $195,733.18; ending claims 60 summing $72,408.62; stale-mark log rows 55467 (unique 55467).
- Corrected identity build: 9463 dated segments → 8852 economic assets; verified continuity links 611; rejected links 60 by reason {'conflicting_cik': 19, 'non_adjacent_sessions': 24, 'overlapping_dated_intervals': 6, 'overlapping_bars': 11}; ambiguous split tickers ['NYC', 'PMD', 'QBAK', 'RELV', 'SFE', 'SLG', 'TTSH']; original-asset mapping duplicates 0 / unmapped orders 0; date-aware identity mappings 15 (same-ticker reuse or identity splits mapped by signal date; any remaining skipped row-3 entries are original selections whose old identity had ended before entry or frozen missing-open names).
- 253-session eligibility comparison on 72 signal dates: frozen mean 1692.2 vs corrected 1713.1; common name-dates 121653, added 1693, removed 187 (unique economic assets added 378, removed 35).
- SPY unchanged reconciliation (max abs daily NAV difference by cost): {'0bp': 0.0, '5bp_bridge': 0.0, '10bp': 0.0, '25bp': 0.0}; all within $0.01: True.
- Independent corrected ledger replay to $0.01: {'row2_corrected_bookkeeping': {'passed': True, 'days_compared': 1494, 'max_abs_nav_difference_carry': 2.473825588822365e-10, 'max_abs_nav_difference_stress': 1.8917489796876907e-10, 'issues': []}, 'row3_continuity_settlement': {'passed': True, 'days_compared': 1494, 'max_abs_nav_difference_carry': 2.0372681319713593e-10, 'max_abs_nav_difference_stress': 1.4551915228366852e-10, 'issues': []}, 'row4_corrected_primary': {'passed': True, 'days_compared': 1494, 'max_abs_nav_difference_carry': 1.6007106751203537e-10, 'max_abs_nav_difference_stress': 1.0186340659856796e-10, 'issues': []}}.
- AS05R fixture tests: return code 0; summary 10 passed in 0.22s.
- Daily five-way reconciliation (cash + receivables + tradable equities + suspended equities + unresolved claims = NAV): failed 0 of 1494 days in corrected primary.

## Reproducibility

One resumable offline command from the project root (all large outputs through the `output/` symlink to NAS):

```bash
.venv/bin/python -m experiments.as05r.runner --config config/as05r_settlement_v1.json --run-id as05r_v1_20261217
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217`
- Compact case CSV: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS05R_CASES.csv`
- Machine-readable decisions: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS05R_DECISIONS.json`
- Machine-readable checksums: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS05R_CHECKSUMS.json`; full artifact manifest: `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/artifacts_manifest.json`
- Config hash: `5e046934c9efbdb1e82f9cca22891ce60d09fba4b6ac99c6f00f70ad7ef4b84b`
- Input manifest hash: `e3d1e54fb179ba4179bd4375753aaa711cd3414c929cc4efc01f0a0ca1d3df15`
- Implementation hash: `05db7ebf16da9820aba6830006d557e154386e89565b9cf3fbbfc188f8768a6f`
- Observed wall time: 61.69 s; peak memory: 5480.0 MB

Preserve the frozen manifest, full ledgers, validation records and case CSV. No live changes, optimization, or external service calls are authorized.
