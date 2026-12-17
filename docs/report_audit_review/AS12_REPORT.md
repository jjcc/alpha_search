# AS12 | Multi-horizon trend agreement

**Evidence status:** DATA_LIMITED  
**Economic disposition:** INCONCLUSIVE

Run `as08_20_v2_20261217_as12` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS12 primary at 10 bp ended at $157,983.09, net CAGR 8.00%, maximum drawdown -36.61%, gap to SPY -3.96 pp, ending unresolved 41.69% of NAV; evidence DATA_LIMITED, disposition INCONCLUSIVE.

- **Primary rule.** Average same-date percentile ranks of R21, R63, R126 and 12-1; top 100 equal 1% slots.
- **Why this label.** ending unresolved exposure 41.69% or mean unresolved exposure 27.46% exceeds 1%
- **Reusable discovery.** Averaging same-date component percentile ranks, rather than ranking average returns, preserves the fixed four-horizon definition and permits an explicit dispersion audit.
- **Reopening condition.** Reopen only with a predeclared independent validation window or the documented settlement evidence needed to replace stale unresolved marks; no parameter search.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS12_primary | cost_grid | 0.0 | $168,472.70 | 9.17% | -34.37% | -2.83 | $0.00 | 10.190 | 95.53% | 40.44% | $100,343.58 |
| AS12_primary | primary | 10.0 | $157,983.09 | 8.00% | -36.61% | -3.96 | $8,276.74 | 10.234 | 96.02% | 41.69% | $92,126.33 |
| AS12_primary | cost_grid | 25.0 | $143,605.20 | 6.28% | -39.82% | -5.63 | $19,667.11 | 10.296 | 96.73% | 43.61% | $80,980.92 |
| AS12_local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| AS12_12_1_control | control | 10.0 | $156,945.00 | 7.88% | -42.06% | -4.08 | $3,870.09 | 5.086 | 92.81% | 39.91% | $94,306.18 |
| AS12_delay1 | sensitivity | 10.0 | $140,725.82 | 5.92% | -40.42% | -6.05 | $7,673.93 | 10.394 | 96.37% | 42.71% | $80,623.42 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Component rank dispersion

Mean selected component-rank dispersion: 0.1747. Component ranks are averaged; the rank of average return is never used.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 33.87% |
| Calendar year 2022 return | -12.66% |
| Calendar year 2023 return | 1.92% |
| Calendar year 2024 return | 23.62% |
| Calendar year 2025 return | 5.16% |
| Calendar year 2026 return (partial) | 1.98% |
| 2021_23 strategy return | 19.17% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 32.57% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2021 (excess 5.92 pp) |
| Remaining cumulative advantage after best-year removal | -34.97 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-121.83, 86.36] |
| Complete months / draws / seed | 71 / 2000 / 10412 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $140,725.82 / 5.92% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/cache/corrected_47b1d93524f0c6593051` passed=True; cache artifact hash checks 17 passed.
- Signals/rebalances: 72 signal dates, 72 with selections, 7200 selected name-observations; 123346 eligible rows across 72 monthly snapshots; local liquid control uses top 100 by trailing 20-session raw dollar volume on the same eligible set.
- Unresolved ending and mean exposures (suspended plus unresolved claims): 41.69% / 27.46%; missing-close days 31.07496653279786 mean/day; ending receivables $-0.00. Case file rows: 54.
- Inherited AS05R identity/action limitations: unresolved merger/delisting claims are carried at last split-adjusted mark; no consideration inferred from last quote; no final-bar knowledge used in decisions.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 3.49e-10.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Daily five-way NAV reconciliation failed days: 0 of 1494; selection dates checked at first/middle/last snapshots: 3; fill count 8042, missing entry opens 3, missing exit opens 48108.
- Bootstrap and robustness recorded in report; one-session delay sensitivity ending NAV $140,725.82 vs primary $157,983.09.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as12/as08_20_v2_20261217_as12`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as12/as08_20_v2_20261217_as12/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 7.51 s; peak worker memory: 1702.3 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
