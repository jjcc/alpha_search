# AlphaSearch05R: Settlement and Identity Reconciliation

Verdict: **DATA_LIMITED**  
Generated: 2026-12-17T01:45:38.844693+00:00 · Run `as05r_dev_01` · Period 2021-01-04 to 2026-12-14

## Verdict first

Unverified terminal claims remain and unresolved ending mark 44.87% of NAV exceeds 1% audit tolerance; mean unresolved exposure 27.80% exceeds 1% audit tolerance

The corrected engine, causal tests and independent reconciliation passed, but unverified terminal claims remain outside the 1% audit tolerances. No live use or nomination is authorized.

## Before/after economics at 10 bp (continuous account)

| Row | Selection / valuation | Ending NAV | CAGR | Max DD | Tradable exposure | Idle cash | Locked exposure | Avg positions | Mean annual turnover | Costs | Missing entries | Skipped fills | Unresolved ending | Unresolved % NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Frozen AS05 carry | $160,180.35 | 8.25% | -39.14% | 62.88% | 7.03% | 29.62% | 99.9 | 6.110 | $4,587.02 | 2 | 2 | $72,408.62 | 0.00% |
| 2 | Corrected valuation/bookkeeping, original selections | $160,180.35 | 8.25% | -39.14% | 62.88% | 7.03% | 29.62% | 99.9 | 6.110 | $4,587.02 | 2 | 2 | $72,408.62 | 45.20% |
| 3 | Verified continuity/settlement, original selections mapped | $165,734.75 | 8.87% | -40.42% | 65.35% | 7.18% | 27.03% | 99.8 | 6.250 | $4,672.45 | 11 | 11 | $69,459.45 | 41.91% |
| 4 | Corrected primary (rebuilt eligibility/ranks) | $146,053.83 | 6.58% | -42.93% | 65.64% | 6.53% | 27.40% | 100.0 | 6.372 | $4,517.41 | 2 | 2 | $65,537.20 | 44.87% |

### Stepwise changes

| Step | Δ NAV | Δ CAGR | Δ Max DD | Δ Tradable exp. | Δ Idle cash | Δ Locked exp. | Δ Avg positions | Δ Turnover | Δ Costs | Δ Missing + skipped |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 → 2 | $0.00 | +0.00 pp | +0.00 pp | -0.00 pp | -0.00 pp | -0.00 pp | 0.0 | 0.000 | $0.00 | 0 |
| 2 → 3 | $5,554.40 | +0.01 pp | -0.01 pp | +0.02 pp | +0.00 pp | -0.03 pp | -0.1 | 0.140 | $85.44 | 18 |
| 3 → 4 | $-19,680.92 | -0.02 pp | -0.03 pp | +0.00 pp | -0.01 pp | +0.00 pp | 0.1 | 0.122 | $-155.04 | -18 |

### Corrected primary costs and fixed-order zero-value sensitivity

| Cost | Carry ending NAV | Carry CAGR | Carry max DD | Fixed-order stress ending NAV | Stress CAGR | Stress max DD | Carry class | Stress class |
|---|---:|---:|---:|---:|---:|---:|---|---|
| 0bp | $151,902.39 | 7.29% | -42.16% | $84,934.80 | -2.71% | -60.53% | — | — |
| 5bp_bridge | $148,955.79 | 6.93% | -42.54% | $82,703.83 | -3.14% | -61.06% | — | — |
| 10bp | $146,053.83 | 6.58% | -42.93% | $80,516.62 | -3.58% | -61.59% | ARCHIVE_EARLY | ARCHIVE_EARLY |
| 25bp | $137,659.32 | 5.52% | -44.06% | $74,227.63 | -4.89% | -63.15% | — | — |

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

| Cause | Cases | Ending cases | Ending economic value | Locked dollar-days | Stale days | Reserved slot-days |
|---|---:|---:|---:|---:|---:|---:|
| delisting_cutoff_without_documented_terms | 54 | 54 | $63,968.96 | $53,243,255.73 | 48420 | 48420 |
| same_ticker_identity_change_unverified_continuity | 12 | 8 | $8,329.78 | $8,765,839.07 | 8898 | 8898 |
| verified_same_share_class_ticker_change | 8 | 7 | $9,495.24 | $7,929,834.55 | 6118 | 6118 |
| raw_bar_gap_or_directory_disappearance | 7 | 0 | $0.00 | $4,736.72 | 22 | 22 |

- Frozen AS05 interruptions: 69 unique cases (60 ending claims); stale-mark observations reconciled: 55467 (unique asset-sessions 55467); daily missing-close held days 55467.
- Combined unique cases across frozen and corrected paths: 81; additional corrected-path cases: 12.
- Unresolved ending mark: $65,537.20 / NAV 44.87% (claims-only fraction 41.77%); mean unresolved exposure 27.80%. Frozen audit tolerances: 1% ending and 1% mean unresolved exposure.
- Stage A classifications: corrected carry **ARCHIVE_EARLY**, fixed-order stress **ARCHIVE_EARLY**, isolate diagnostic **ARCHIVE_EARLY**, settlement diagnostic **ARCHIVE_EARLY**.
- Reconciliation passed: 10000%; unverified terminal claims remain: True.
- Smallest missing source/event set by affected dollar-days: documented terminal consideration/payment terms for delisting_cutoff_without_documented_terms events (and repeated acquisition/delisting terms) (51 ending cases, $60,837.73 ending mark, $50,045,489.55 locked dollar-days; top cases ['CLCT', 'FPRX', 'MIK', 'HOME', 'MDP', 'APHA', 'MWK', 'HMHC', 'GSKY', 'APTS']).
- Why limited: unresolved ending mark 44.87% of NAV exceeds 1% audit tolerance; mean unresolved exposure 27.80% exceeds 1% audit tolerance.

## Validation and audit

- Supplied `audit_fixtures`: original signature {'carry_end': 100000.0, 'tradable_end': 150000.0, 'cash_if_no_future_bar': 25000.0, 'cash_if_later_resumption': 0.0, 'split_day_nav': 150000.0}; corrected signature {'carry_end': 100000.0, 'tradable_end': 150000.0, 'cash_if_no_future_bar': 0.0, 'cash_if_later_resumption': 0.0, 'split_day_nav': 100000.0}; passed: True.
- Frozen AS05 reconciliation to report within $0.01: passed **True**; carry/spy/zero/zero-spy ending NAVs $160,180.35 / $195,733.18 / $89,074.29 / $195,733.18; ending claims 60 summing $72,408.62; stale-mark log rows 55467 (unique 55467).
- Corrected identity build: 9463 dated segments → 8852 economic assets; verified continuity links 611; rejected links 60 by reason {'conflicting_cik': 19, 'non_adjacent_sessions': 24, 'overlapping_dated_intervals': 6, 'overlapping_bars': 11}; ambiguous split tickers ['NYC', 'PMD', 'QBAK', 'RELV', 'SFE', 'SLG', 'TTSH']; original-asset mapping duplicates 0 / unmapped orders 0.
- SPY unchanged reconciliation (max abs daily NAV difference by cost): {'0bp': 0.0, '5bp_bridge': 0.0, '10bp': 0.0, '25bp': 0.0}; all within $0.01: True.
- Independent corrected ledger replay to $0.01: {'row2_corrected_bookkeeping': {'passed': True, 'days_compared': 1494, 'max_abs_nav_difference_carry': 2.473825588822365e-10, 'max_abs_nav_difference_stress': 1.8917489796876907e-10, 'issues': []}, 'row3_continuity_settlement': {'passed': True, 'days_compared': 1494, 'max_abs_nav_difference_carry': 2.3283064365386963e-10, 'max_abs_nav_difference_stress': 1.1641532182693481e-10, 'issues': []}, 'row4_corrected_primary': {'passed': True, 'days_compared': 1494, 'max_abs_nav_difference_carry': 1.6007106751203537e-10, 'max_abs_nav_difference_stress': 1.0186340659856796e-10, 'issues': []}}.
- AS05R fixture tests: return code 0; summary 9 passed in 0.21s.
- Daily five-way reconciliation (cash + receivables + tradable equities + suspended equities + unresolved claims = NAV): failed 0 of 1494 days in corrected primary.

## Reproducibility

One resumable offline command from the project root (all large outputs through the `output/` symlink to NAS):

```bash
.venv/bin/python -m experiments.as05r.runner --config config/as05r_settlement_v1.json --run-id as05r_dev_01 --output-root output/as05r_dev
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r_dev/as05r_dev_01`
- Compact case CSV: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS05R_CASES.csv`
- Config hash: `5e046934c9efbdb1e82f9cca22891ce60d09fba4b6ac99c6f00f70ad7ef4b84b`
- Input manifest hash: `e3d1e54fb179ba4179bd4375753aaa711cd3414c929cc4efc01f0a0ca1d3df15`
- Implementation hash: `750459e023c5fcc6fa02b55c5984d8d566ecef7c956616bf49981ff4a446e2d8`
- Observed wall time: 59.55 s; peak memory: 5336.1 MB

Preserve the frozen manifest, full ledgers, validation records and case CSV. No live changes, optimization, or external service calls are authorized.
