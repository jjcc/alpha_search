# AS15 | Momentum acceleration and deceleration

**Evidence status:** DATA_LIMITED  
**Economic disposition:** DEPRIORITIZE

Run `as08_20_v2_20261217_as15` · Window 2021-01-04 to 2026-12-14 · Original economic prior Medium-high; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS15 primary at 10 bp ended at $75,750.59, net CAGR -4.56%, maximum drawdown -61.02%, gap to SPY -16.53 pp, ending unresolved 35.52% of NAV; evidence DATA_LIMITED, disposition DEPRIORITIZE.

- **Primary rule.** Log(Pt/Pt-21) - log(Pt-21/Pt-42), full eligible ranking without positive-return filter; top 100.
- **Why this label.** ending unresolved exposure 35.52% or mean unresolved exposure 21.29% exceeds 1%
- **Reusable discovery.** Acceleration separates recent speed-up from endpoint strength and preserves the sign of both adjacent intervals; the bottom-100 cohort provides a long-only descriptive check on reversal of the same score.
- **Reopening condition.** Reopen only with a predeclared independent validation window or the documented settlement evidence needed to replace stale unresolved marks; no parameter search.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS15_primary | cost_grid | 0.0 | $84,912.61 | -2.71% | -57.99% | -14.71 | $0.00 | 18.858 | 99.31% | 33.67% | $56,325.20 |
| AS15_primary | primary | 10.0 | $75,750.59 | -4.56% | -61.02% | -16.53 | $8,097.65 | 18.821 | 99.60% | 35.52% | $48,846.17 |
| AS15_primary | cost_grid | 25.0 | $63,701.49 | -7.31% | -65.06% | -19.21 | $18,551.98 | 18.714 | 99.86% | 38.56% | $39,136.98 |
| AS15_local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| AS15_R21_control | control | 10.0 | $93,605.34 | -1.11% | -45.76% | -13.07 | $8,171.85 | 15.094 | 98.54% | 50.12% | $46,691.96 |
| AS15_bottom100_descriptive | control | 10.0 | $75,214.36 | -4.68% | -50.01% | -16.64 | $9,420.59 | 16.733 | 99.51% | 61.37% | $29,058.58 |
| AS15_delay1 | sensitivity | 10.0 | $68,956.66 | -6.06% | -60.67% | -18.02 | $8,131.75 | 18.423 | 99.69% | 42.26% | $39,817.50 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Acceleration transition diagnostics

Selected name-observations: 7200; negative-to-positive acceleration: 5386 (74.81%); continuing positive trends: 1068 (14.83%). Negative acceleration exits through the ordinary monthly ranking only; the bottom-100 cohort is reported separately as a descriptive long-only control.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | -9.39% |
| Calendar year 2022 return | -29.67% |
| Calendar year 2023 return | 5.74% |
| Calendar year 2024 return | -3.33% |
| Calendar year 2025 return | 12.07% |
| Calendar year 2026 return (partial) | 3.77% |
| 2021_23 strategy return | -32.62% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 12.42% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2025 (excess -4.79 pp) |
| Remaining cumulative advantage after best-year removal | -99.91 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-215.60, -47.05] |
| Complete months / draws / seed | 71 / 2000 / 10415 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $68,956.66 / -6.06% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/cache/corrected_47b1d93524f0c6593051` passed=True; cache artifact hash checks 17 passed.
- Signals/rebalances: 72 signal dates, 72 with selections, 7200 selected name-observations; 123346 eligible rows across 72 monthly snapshots; local liquid control uses top 100 by trailing 20-session raw dollar volume on the same eligible set.
- Unresolved ending and mean exposures (suspended plus unresolved claims): 35.52% / 21.29%; missing-close days 18.066265060240966 mean/day; ending receivables $40.46. Case file rows: 40.
- Inherited AS05R identity/action limitations: unresolved merger/delisting claims are carried at last split-adjusted mark; no consideration inferred from last quote; no final-bar knowledge used in decisions.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 5.82e-10.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Daily five-way NAV reconciliation failed days: 0 of 1494; selection dates checked at first/middle/last snapshots: 3; fill count 11623, missing entry opens 3, missing exit opens 27995.
- Bootstrap and robustness recorded in report; one-session delay sensitivity ending NAV $68,956.66 vs primary $75,750.59.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as15/as08_20_v2_20261217_as15`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as15/as08_20_v2_20261217_as15/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 8.14 s; peak worker memory: 1753.8 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
