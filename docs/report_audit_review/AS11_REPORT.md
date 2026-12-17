# AS11 | Short-term mean reversion within long-term uptrends

**Evidence status:** DATA_LIMITED  
**Economic disposition:** DEPRIORITIZE

Run `as08_20_v2_20261217_as11` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS11 primary at 10 bp ended $99,558.11, net CAGR -0.07%, max drawdown -41.97%, gap to SPY -12.04 pp; 5251 fills from 48303 logged signals; ending unresolved 13.27%; evidence DATA_LIMITED, disposition DEPRIORITIZE.

- **Primary rule.** At close t: P[t]>SMA200 and SMA50>SMA200; R5 crosses from >-5% to <=-5%; rank most negative R5; 20 equal 5% slots; H=5 sessions; next-open entry, exit at entry open +5; retry delayed sales; no leverage/shorts.
- **Why this label.** ending unresolved exposure 13.27% or mean unresolved exposure 8.29% exceeds 1%
- **Reusable discovery.** Dated crossing logic distinguishes a first short-term decline from repeated below-threshold closes; separating accepted fills from skipped full-account opportunities shows whether trend filtering and slot scarcity change the apparent edge.
- **Reopening condition.** Reopen with a fresh independent sample and adjudicated settlement for missing exits; no parameter search or overlay.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS11_primary | cost_grid | 0.0 | $153,713.60 | 7.50% | -34.27% | -4.50 | $0.00 | 70.241 | 77.29% | 10.14% | $138,121.25 |
| AS11_primary | primary | 10.0 | $99,558.11 | -0.07% | -41.97% | -12.04 | $41,665.57 | 69.798 | 77.66% | 13.27% | $86,350.88 |
| AS11_primary | cost_grid | 25.0 | $54,635.09 | -9.67% | -63.27% | -21.58 | $77,529.44 | 69.201 | 78.26% | 18.88% | $44,318.52 |
| AS11_unfiltered_control | control | 0.0 | $111,268.21 | 1.81% | -38.41% | -10.19 | $0.00 | 68.345 | 76.51% | 11.08% | $98,935.95 |
| AS11_unfiltered_control | control | 10.0 | $74,385.55 | -4.86% | -47.34% | -16.82 | $35,808.57 | 67.241 | 77.06% | 15.11% | $63,147.57 |
| AS11_unfiltered_control | control | 25.0 | $41,141.61 | -13.88% | -67.42% | -25.79 | $66,923.11 | 65.476 | 78.08% | 24.09% | $31,230.21 |
| AS11_delay1 | sensitivity | 10.0 | $63,973.89 | -7.24% | -55.54% | -19.20 | $32,291.74 | 68.208 | 78.36% | 19.56% | $51,457.45 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Event, opportunity and unfiltered-control diagnostics

Qualifying primary signals: 48303 logged; accepted/filled 5251/5251; skipped full 41796, held 879, missing open 1, insufficient cash 12, exit past calendar cutoff 364. Unfiltered crossing control signals: 10168 fills. Retained one unfiltered event per crossing in detector; consecutive below-threshold closes do not create repeat events until R5 resets above -5%.

Unconditional same-day liquid-uptrend stock five-session forward return: mean 0.16%, median 0.25%, positive fraction 54.94% over 1489 dates (768.1 names/date average).

## Independent equal-dollar opportunity screen (all unfiltered signals, net of round-trip 10 bp)

| Screen | Opportunities | Missing entry | Missing exit | Gross mean | Net mean | Net median | Net excess vs SPY mean | Net excess median | Net excess 5th pct | Worst net excess |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| primary signals | 47939 | 0.02% | 0.10% | 0.55% | 0.27% | 0.14% | -0.2 bp | -0.4 bp | -11.5 bp | -105.8 bp |
| control signals | 123203 | 0.02% | 0.07% | 0.51% | 0.25% | 0.14% | -0.2 bp | -0.3 bp | -11.0 bp | -106.2 bp |

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 1.94% |
| Calendar year 2022 return | -9.55% |
| Calendar year 2023 return | 20.92% |
| Calendar year 2024 return | -7.09% |
| Calendar year 2025 return | -20.82% |
| Calendar year 2026 return (partial) | 21.37% |
| 2021_23 strategy return | 11.51% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | -10.72% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 8.39 pp) |
| Remaining cumulative advantage after best-year removal | -128.45 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-213.44, 27.52] |
| Complete months / draws / seed | 71 / 2000 / 10411 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $63,973.89 / -7.24% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/cache/corrected_47b1d93524f0c6593051` passed=True; daily universe size 3773 assets ever eligible in monthly snapshots, with daily eligibility reconstructed from the latest available month-end snapshot plus 253-close history, raw close >= $5, 20-session average dollar volume >= $10M and latest volume > 300k.
- Daily signals evaluated on 1494 sessions; primary signals 48303; fills 10499; mean positions 19.4; ending unresolved 13.27%; mean unresolved 8.29%; missing-close mean count 1.83.
- Daily studies use the latest already available directory snapshot (aging monthly snapshot, never the next snapshot) and never interpolate membership; historical vendor backfills remain inherited from the frozen AS05R panel. Missing-close equity marks are stressed at zero on identical orders and restored on resumption.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 7.28e-11.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Event account independent ledger replay: passed=True, max abs daily NAV difference=$0.00000000; five-way reconciliation failures 0 of 1494.
- Required edge fixture: repeated qualifying closes create one crossing event until R5 resets above -5% (AS11); prior volatility windows exclude t and tied prior high is not a breakout (AS13); synthetic tests in tests/test_base08_20*.py.
- Opportunity screen unfiltered opportunities: 47939; missing entry fraction 0.02%; missing exit fraction 0.10%; net excess mean -0.2 bp, worst -105.8 bp.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as11/as08_20_v2_20261217_as11`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as11/as08_20_v2_20261217_as11/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 8.71 s; peak worker memory: 1702.3 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
