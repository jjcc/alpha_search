# AS20 | Earnings and fundamental momentum

**Evidence status:** DATA_LIMITED  
**Economic disposition:** RETAIN_FOR_REVIEW

Run `as08_20_v2_20261217_as20` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS20 primary at 10 bp ended at $179,405.26, net CAGR 10.33%, maximum drawdown -19.46%, gap to SPY -1.63 pp, ending unresolved 8.48% of NAV; evidence DATA_LIMITED, disposition RETAIN_FOR_REVIEW.

- **Primary rule.** Original as-filed quarterly NetIncomeLoss score = (latest quarter - four fiscal quarters earlier)/positive total assets at earlier quarter end; original 10-Q/10-K accessions only, Q4 derived only from compatible annual minus first three original quarters; acceptance before signal close; quarter age <=180 days; top 100 equal 1% slots.
- **Why this label.** ending unresolved exposure 8.48% or mean unresolved exposure 7.57% exceeds 1%
- **Reusable discovery.** Matching original filer facts to signal dates through acceptance timestamps, original accessions and Q4 derivation separates fundamental improvement from later restatements and from price momentum.
- **Reopening condition.** Reopen only after acquiring a complete verified original-filing snapshot for the full 2021-2026 window or after material coverage gaps are documented and filled by a predeclared source; no restatement backfill.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS20_primary | cost_grid | 0.0 | $182,072.74 | 10.61% | -19.38% | -1.39 | $0.00 | 2.424 | 97.86% | 8.41% | $166,768.10 |
| AS20_primary | primary | 10.0 | $179,405.26 | 10.33% | -19.46% | -1.63 | $2,031.00 | 2.426 | 97.91% | 8.48% | $164,184.44 |
| AS20_primary | cost_grid | 25.0 | $175,476.63 | 9.92% | -19.58% | -1.98 | $5,016.84 | 2.429 | 97.98% | 8.60% | $160,380.42 |
| local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| R126_top100_control | control | 10.0 | $128,992.60 | 4.38% | -40.55% | -7.59 | $4,365.26 | 5.835 | 97.43% | 67.12% | $42,415.42 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |
| AS20_equal_weight_same_coverage | control | 10.0 | $146,062.91 | 6.58% | -26.82% | -5.38 | $1,560.01 | 2.180 | 99.67% | 22.70% | $112,901.99 |
| AS20_delay1 | sensitivity | 10.0 | $179,323.76 | 10.32% | -19.33% | -1.64 | $2,042.41 | 2.426 | 97.89% | 8.60% | $163,905.07 |

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 27.62% |
| Calendar year 2022 return | -5.76% |
| Calendar year 2023 return | 9.94% |
| Calendar year 2024 return | 9.30% |
| Calendar year 2025 return | 19.04% |
| Calendar year 2026 return (partial) | 4.28% |
| 2021_23 strategy return | 32.23% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 35.68% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 12.18 pp) |
| Remaining cumulative advantage after best-year removal | -48.15 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-79.33, 48.47] |
| Complete months / draws / seed | 71 / 2000 / 10420 |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- SEC facts source `/mnt/nas_share/dev/data/shared/sec/facts/20261207`; scanned rows 639319; original 10-Q/10-K filtered rows 290068; missing acceptance dropped 28; exact duplicates removed 0; conflicting duplicate accession-period groups dropped 0; Ciks with quarters 3946; direct quarter records 96637; derived Q4 records 17616.
- Coverage by month: 72 months; valid names min/mean/max 1081 / 1380.0 / 1717; coverage min/mean/max 76.51% / 80.48% / 83.70%; coverage>=500 & >=50% every month: True.
- Selected count across months: total 7200; dates with selections 72 of 72; missing/short-coverage months are explicitly reported rather than filled with a favorable assumption.
- Original filings only: amendments /A and non-periodic forms excluded; duplicate facts deduplicated by identical rows, conflicting same-accession-period values dropped; Q4 derived only from compatible annual minus three original quarters. Acceptance cutoff is the signal-day regular close (16:00 ET, strict); maximum fiscal-quarter age 180 days.
- Primary unresolved ending/mean exposures: 8.48% / 7.57%; inherited AS05R identity/action limitations apply.
- Prior NewSub10 disclosure-recency result is not reused as an earnings proxy; this study uses original NetIncomeLoss and Assets facts only.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 1.46e-10.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- AS20 fixture coverage: after-hours acceptance excluded at signal close; amended /A ignored; fiscal-year mismatch/Q4 derivation/duplicate-fact checks exercised in synthetic tests; later revision cannot change an earlier rank (point-in-time original prefix); independent ledger replay passed=True.
- Primary missing entry/exit open events: 0 / 14788; daily NAV reconciliations failed 0 of 1494.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as20/as08_20_v2_20261217_as20`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as20/as08_20_v2_20261217_as20/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 37.43 s; peak worker memory: 2633.1 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
