# AS10 | 52-week high proximity

**Evidence status:** DATA_LIMITED  
**Economic disposition:** INCONCLUSIVE

Run `as08_20_v2_20261217_as10` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior High (higher-order value UNTESTED).

## Decision and result first

AS10 primary at 10 bp ended at $112,363.15, net CAGR 1.98%, maximum drawdown -14.15%, gap to SPY -9.98 pp, ending unresolved 86.46% of NAV; evidence DATA_LIMITED, disposition INCONCLUSIVE.

- **Primary rule.** Score P[t]/max(P[t-251..t]) over 252 split-consistent closes; top 100, 1% slots, next-open execution, 10/0/25 bp costs.
- **Why this label.** ending unresolved exposure 86.46% or mean unresolved exposure 57.87% exceeds 1%
- **Reusable discovery.** Decomposing proximity to the 52-week high from endpoint R252 lets the review distinguish fresh-high leadership from broad 12-month appreciation; the local liquid control and R252 account isolate selection from liquidity.
- **Reopening condition.** Reopen only with a predeclared independent validation window or the documented settlement evidence needed to replace stale unresolved marks; no parameter search.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS10_primary | cost_grid | 0.0 | $117,500.61 | 2.75% | -13.33% | -9.25 | $0.00 | 7.415 | 97.06% | 84.90% | $17,737.90 |
| AS10_primary | primary | 10.0 | $112,363.15 | 1.98% | -14.15% | -9.98 | $4,982.59 | 7.472 | 97.79% | 86.46% | $15,217.32 |
| AS10_primary | cost_grid | 25.0 | $105,050.04 | 0.83% | -15.30% | -11.07 | $11,994.99 | 7.536 | 98.74% | 88.80% | $11,760.70 |
| AS10_local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| AS10_R252_control | control | 10.0 | $188,169.85 | 11.22% | -40.71% | -0.74 | $4,133.59 | 4.724 | 93.09% | 39.38% | $114,070.54 |
| AS10_delay1 | sensitivity | 10.0 | $114,347.26 | 2.28% | -14.72% | -9.68 | $5,199.13 | 7.688 | 97.80% | 84.12% | $18,157.48 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## 52-week high proximity diagnostics

Mean selected peak age: 8.79 sessions; tied peak-score observations in eligible cross-sections: 1555. Scores are P[t]/max(P[t-251..t]) and include t; split-adjusted flat series preserves score 1.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 18.13% |
| Calendar year 2022 return | -8.09% |
| Calendar year 2023 return | -0.01% |
| Calendar year 2024 return | 5.05% |
| Calendar year 2025 return | 1.04% |
| Calendar year 2026 return (partial) | -2.48% |
| 2021_23 strategy return | 8.56% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 3.51% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 9.85 pp) |
| Remaining cumulative advantage after best-year removal | -116.26 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-153.74, -24.64] |
| Complete months / draws / seed | 71 / 2000 / 10410 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $114,347.26 / 2.28% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/cache/corrected_47b1d93524f0c6593051` passed=True; cache artifact hash checks 17 passed.
- Signals/rebalances: 72 signal dates, 72 with selections, 7200 selected name-observations; 123346 eligible rows across 72 monthly snapshots; local liquid control uses top 100 by trailing 20-session raw dollar volume on the same eligible set.
- Unresolved ending and mean exposures (suspended plus unresolved claims): 86.46% / 57.87%; missing-close days 59.88621151271754 mean/day; ending receivables $11.29. Case file rows: 89.
- Inherited AS05R identity/action limitations: unresolved merger/delisting claims are carried at last split-adjusted mark; no consideration inferred from last quote; no final-bar knowledge used in decisions.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 2.04e-10.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Daily five-way NAV reconciliation failed days: 0 of 1494; selection dates checked at first/middle/last snapshots: 3; fill count 5111, missing entry opens 4, missing exit opens 92616.
- Bootstrap and robustness recorded in report; one-session delay sensitivity ending NAV $114,347.26 vs primary $112,363.15.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as10/as08_20_v2_20261217_as10`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as10/as08_20_v2_20261217_as10/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 8.53 s; peak worker memory: 1612.6 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
