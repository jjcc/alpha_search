# AlphaSearch06: Sector Rotation vs SPY

Verdict: **NO_ADVANCE**

Run `as06_v1_20261217` · Generated 2026-12-17T02:06:28.884077+00:00 · Period 2021-01-04 to 2026-12-14

## Verdict first

The fixed eleven-sector ETF rotation did not pass the frozen screen. At 10 bp it returned 7.81% net CAGR versus 11.96% for SPY, with G = -4.15 pp and D = -3.38 pp; the 10 bp archive-early gate triggered: G=-4.15 pp < -2 pp. Diagnostics were not run, as required when the primary fails early.

**Exact failures:** archive early at 10 bp: G=-4.15 pp < -2 pp; G=-4.15 pp < required 2.00 pp; primary net CAGR 7.81% <= equal sectors 11.75%; primary 25 bp net CAGR 6.59% <= SPY 11.91%; diagnostics and candidate screens not run because the 10 bp archive-early gate rejected

## Paired economics

| Account | Ending NAV | Net CAGR | Max DD | G vs SPY (pp) | D vs SPY (pp) | Utilization | Annualized turnover | Fees | Dividends accrued | Terminal receivables | Worst year |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Primary top-3 rotation, 10 bp | $156,370.40 | 7.81% | -20.74% | -4.15 pp | -3.38 pp | 99.82% | 7.543 | $6,187.53 | $13,901.81 | $0.00 | 2026 (-3.57%) |
| All 11 sectors equal-weight, 10 bp | $193,507.96 | 11.75% | -19.24% | -0.22 pp | -4.88 pp | 99.87% | 0.689 | $589.68 | $16,052.41 | $0.00 | 2022 (-10.70%) |
| SPY single purchase, 10 bp | $195,733.18 | 11.96% | -24.12% | +0.00 pp | +0.00 pp | 96.83% | 0.333 | $285.54 | $10,276.74 | $0.00 | 2022 (-17.93%) |
| SPY dividend-reinvested sensitivity, 10 bp | $199,904.59 | 12.36% | -24.47% | +0.40 pp | +0.35 pp | 99.79% | 0.359 | $310.69 | $10,700.58 | $0.00 | 2022 (-18.17%) |

**Biggest caveat:** the eleven ETFs are a small, retrospective, US-sector instrument set, and the result is a single historical path with no live-validation claim. The data and accounting checks passed, but no live use is authorized.

**Reusable discovery:** a pure ETF cash ledger using raw bars, split ratios and ex-date distributions independently reconstructed the continuous 10 bp single-purchase SPY account at $195,733.18 versus the reported $195,733.18 (absolute difference $0.0043); all 10 accounts replayed from their ledger events within $0.01.

## Cost grid and gross-versus-net reconciliation

| Account | Cost | Ending NAV | CAGR | Max DD | Utilization | Fees | Dividends accrued |
|---|---:|---:|---:|---:|---:|---:|---:|
| primary_rotation | 0bp | $163,599.72 | 8.63% | -20.69% | 99.79% | $0.00 | $14,228.01 |
| primary_rotation | 10bp | $156,370.40 | 7.81% | -20.74% | 99.82% | $6,187.53 | $13,901.81 |
| primary_rotation | 25bp | $146,122.25 | 6.59% | -20.82% | 99.85% | $14,912.24 | $13,427.57 |
| equal_sectors | 0bp | $194,286.15 | 11.82% | -19.23% | 99.87% | $0.00 | $16,084.94 |
| equal_sectors | 10bp | $193,507.96 | 11.75% | -19.24% | 99.87% | $589.68 | $16,052.41 |
| equal_sectors | 25bp | $192,347.58 | 11.63% | -19.27% | 99.87% | $1,468.61 | $16,003.63 |
| spy_single_purchase | 0bp | $196,114.74 | 12.00% | -24.12% | 96.83% | $0.00 | $10,287.02 |
| spy_single_purchase | 10bp | $195,733.18 | 11.96% | -24.12% | 96.83% | $285.54 | $10,276.74 |
| spy_single_purchase | 25bp | $195,162.26 | 11.91% | -24.12% | 96.83% | $712.79 | $10,261.37 |

Gross-versus-net primary: 0 bp ending NAV $163,599.72 / CAGR 8.63% versus 10 bp ending NAV $156,370.40 / CAGR 7.81%. CAGR drag +0.82 pp; 10 bp fees $6,187.53; ending-NAV difference $7,229.32. Gross is the identical rule at 0 bp; net charges 10 bp on every fill including liquidation. The ending-NAV difference exceeds fees because cost savings would have compounded differently in the gross path.

## Annual returns, contributions and switches

| Year | Primary | Equal sectors | SPY | Primary P&L ($) | Partial |
|---|---:|---:|---:|---:|---|
| 2021 | 18.46% | 29.03% | 27.95% | $18,462.31 | False |
| 2022 | 3.22% | -10.70% | -17.93% | $3,815.39 | False |
| 2023 | 12.30% | 16.90% | 25.23% | $15,044.36 | False |
| 2024 | 14.03% | 16.32% | 23.85% | $19,271.68 | False |
| 2025 | 3.55% | 13.28% | 16.85% | $5,563.14 | False |
| 2026 | -3.57% | 9.02% | 2.85% | $-5,786.48 | True |

- Sector switches in primary: 50 of 71 monthly transitions; 64 one-for-one replacements (64 additions, 64 exits); mean signal membership overlap 69.95%.
- Largest sector contribution (absolute): XLC $32,460.10 (32.46% of starting capital; 57.58% of total P&L). Top contributions: [['XLC', 32460.100040612117], ['XLF', 13848.313060172346], ['XLE', 10428.606951235102], ['XLK', 7895.044107612783], ['XLI', 7170.609044825156], ['XLU', 5565.876953611063]]. Bottom: [['XLB', -4303.159611697229], ['XLP', -4947.788876582592], ['XLRE', -6282.817659671811], ['XLY', -6779.067203784449]].
- Worst calendar year for primary: 2026 at -3.57%; partial 2026 is flagged and included in the annual table.

## Diagnostics

Diagnostics (top-2/top-4, delayed purchases, random sector paths and best-year-excluded concentration check) were **not run** because the 10 bp primary triggered the archive-early rejection: G=-4.15 pp < -2 pp.

## Data validation and audit

- Identity and presence: 1747 exact sessions from 2020-01-02 to 2026-12-14; all 12 instruments have complete opens and closes on every session (duplicate ticker/date rows 0, invalid OHLCV rows 0, calendar gaps >4 days 0); identity FIGIs present and unique: True.
- Splits: 5 local split events; split-date adjusted-return checks (ticker, date, ratio, return): [('XLB', '2025-12-05', 2.0, -0.003278), ('XLE', '2025-12-05', 2.0, -0.004121), ('XLK', '2025-12-05', 2.0, 0.007318), ('XLU', '2025-12-05', 2.0, -0.00938), ('XLY', '2025-12-05', 2.0, 0.005543)]; all within tolerance: True; extreme non-split discontinuity flags: []; maximum non-split absolute daily close return 20.14%.
- Cash distributions: 324 ex-date records; types {'CD': 324}; currencies {'USD': 324}; special/capital-gain types []; duplicate IDs 0; duplicate ticker/ex-date groups 0; missing pay dates 0; pay-before-ex rows 0; terminal pay-after-end rows 0; ex-date rows not on a session 0. The local distribution feed is non-empty for all twelve instruments and was explicitly not assumed to mean zero.
- Signal check: 72 completed month-end signals, lookback 126; first signal 2020-12-31 fully available with 126-session warmup history; last signal 2026-11-30 enters 2026-12-01 and ends at the final close.
- SPY consistency: reconstructed 10 bp single-purchase ending NAV $195,733.18 vs reported $195,733.18, absolute difference $0.0043; CAGR 11.96%; max drawdown -24.12%; within $0.01: True.
- Independent ledger replay from recorded fills, splits, dividend accruals/payments and final liquidation: all accounts passed: True; max daily NAV differences are reported in machine-readable summary.
- Ledger replay details: {"primary_rotation_0bp": {"passed": true, "max_abs_daily_nav_difference": 1.1641532182693481e-10}, "primary_rotation_10bp": {"passed": true, "max_abs_daily_nav_difference": 2.9103830456733704e-10}, "primary_rotation_25bp": {"passed": true, "max_abs_daily_nav_difference": 2.3283064365386963e-10}, "equal_sectors_0bp": {"passed": true, "max_abs_daily_nav_difference": 2.9103830456733704e-11}, "equal_sectors_10bp": {"passed": true, "max_abs_daily_nav_difference": 2.9103830456733704e-11}, "equal_sectors_25bp": {"passed": true, "max_abs_daily_nav_difference": 5.820766091346741e-11}, "spy_single_purchase_0bp": {"passed": true, "max_abs_daily_nav_difference": 0.0}, "spy_single_purchase_10bp": {"passed": true, "max_abs_daily_nav_difference": 2.9103830456733704e-11}, "spy_single_purchase_25bp": {"passed": true, "max_abs_daily_nav_difference": 0.0}, "spy_dividend_reinvested_10bp": {"passed": true, "max_abs_daily_nav_difference": 2.9103830456733704e-11}}.
- Decision record: NO_ADVANCE; archive early: True; failures: ['archive early at 10 bp: G=-4.15 pp < -2 pp', 'G=-4.15 pp < required 2.00 pp', 'primary net CAGR 7.81% <= equal sectors 11.75%', 'primary 25 bp net CAGR 6.59% <= SPY 11.91%', 'diagnostics and candidate screens not run because the 10 bp archive-early gate rejected'].
- Tests: `tests/test_as06.py` return code 0; summary 6 passed in 1.08s.

## Reproducibility

```bash
.venv/bin/python -m experiments.as06.runner --config config/as06_sector_rotation_v1.json --run-id as06_v1_20261217
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/as06/as06_v1_20261217`
- Summary CSV: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS06_SUMMARY.csv`
- Decisions JSON: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS06_DECISIONS.json`
- Checksums JSON: `/home/jchen/workspaces/alpha_search/docs/report_audit_review/AS06_CHECKSUMS.json`
- Artifact manifest: `/mnt/nas_nfs/dev/s104/alpha_search/output/as06/as06_v1_20261217/artifacts_manifest.json`
- Freeze manifest hash: `c87e4349eb417dcf22689c081b870f19984235854d3c08f071aa683fac7d762b`
- Config hash: `92723007d095201666992ced1dd3a7922abcb8a7d2dba6cc3fdfdc2edf038d91`
- Source manifest hash: `5cfa08979f4a8d42ba21f3d8e11e21a0c8fdb76417ea25c1f2abf0c7d101b563`
- Implementation hash: `c133d445f2f5df2ca23dabf2a0e2c7923cc2f75f3942b683aebef724ee3a9638`
- Observed wall time: 4.67 s; peak memory: 703.0 MB

Preserve the frozen manifest, full account ledgers and validation records on NAS. No live use is authorized.
