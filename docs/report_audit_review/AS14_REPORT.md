# AS14 | Relative strength emergence

**Evidence status:** DATA_LIMITED  
**Economic disposition:** DEPRIORITIZE

Run `as08_20_v2_20261217_as14` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS14 primary at 10 bp ended at $94,402.29, net CAGR -0.96%, maximum drawdown -28.72%, gap to SPY -12.93 pp, ending unresolved 20.46% of NAV; evidence DATA_LIMITED, disposition DEPRIORITIZE.

- **Primary rule.** Current R63 percentile >=80% minus prior month-end <60%, ranked by percentile gain; top up to 100 slots, empty cash.
- **Why this label.** ending unresolved exposure 20.46% or mean unresolved exposure 8.28% exceeds 1%
- **Reusable discovery.** Requiring both a prior and current observable R63 rank creates a strict two-date support sample; new listings and unavailable prior ranks are logged rather than silently backfilled.
- **Reopening condition.** Reopen only with a predeclared independent validation window or the documented settlement evidence needed to replace stale unresolved marks; no parameter search.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS14_primary | cost_grid | 0.0 | $102,169.55 | 0.36% | -26.00% | -11.64 | $0.00 | 13.207 | 62.63% | 19.82% | $81,917.65 |
| AS14_primary | primary | 10.0 | $94,402.29 | -0.96% | -28.72% | -12.93 | $6,929.25 | 13.198 | 62.89% | 20.46% | $75,086.12 |
| AS14_primary | cost_grid | 25.0 | $83,798.40 | -2.93% | -33.57% | -14.84 | $16,343.64 | 13.182 | 63.28% | 21.49% | $65,793.01 |
| AS14_local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| AS14_current_strength_same_support | control | 10.0 | $88,006.83 | -2.13% | -41.82% | -14.09 | $3,689.59 | 7.220 | 95.71% | 62.38% | $33,104.97 |
| AS14_count_matched_current_strength | control | 10.0 | $101,058.65 | 0.18% | -33.09% | -11.78 | $3,671.37 | 6.792 | 80.23% | 55.75% | $44,721.36 |
| AS14_delay1 | sensitivity | 10.0 | $88,346.79 | -2.06% | -33.20% | -14.02 | $6,526.53 | 13.176 | 62.63% | 20.42% | $70,302.32 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Emergence support and new listings

Unavailable prior-rank observations: 11235; observations lacking prior eligible membership (new listings/unavailable ranks): 11235. The first paired month starts after the first complete prior month-end with 63-session history and 253-session eligibility support.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | -9.49% |
| Calendar year 2022 return | -10.98% |
| Calendar year 2023 return | 3.85% |
| Calendar year 2024 return | 3.66% |
| Calendar year 2025 return | 12.52% |
| Calendar year 2026 return (partial) | -3.26% |
| 2021_23 strategy return | -16.33% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 12.83% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 6.95 pp) |
| Remaining cumulative advantage after best-year removal | -132.46 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-177.76, -44.35] |
| Complete months / draws / seed | 71 / 2000 / 10414 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $88,346.79 / -2.06% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/cache/corrected_47b1d93524f0c6593051` passed=True; cache artifact hash checks 17 passed.
- Signals/rebalances: 71 signal dates, 71 with selections, 3994 selected name-observations; 123346 eligible rows across 72 monthly snapshots; local liquid control uses top 100 by trailing 20-session raw dollar volume on the same eligible set.
- Unresolved ending and mean exposures (suspended plus unresolved claims): 20.46% / 8.28%; missing-close days 8.517402945113789 mean/day; ending receivables $21.83. Case file rows: 23.
- Inherited AS05R identity/action limitations: unresolved merger/delisting claims are carried at last split-adjusted mark; no consideration inferred from last quote; no final-bar knowledge used in decisions.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 1.16e-10.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Daily five-way NAV reconciliation failed days: 0 of 1494; selection dates checked at first/middle/last snapshots: 3; fill count 7855, missing entry opens 1, missing exit opens 13137.
- Bootstrap and robustness recorded in report; one-session delay sensitivity ending NAV $88,346.79 vs primary $94,402.29.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as14/as08_20_v2_20261217_as14`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as14/as08_20_v2_20261217_as14/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 8.54 s; peak worker memory: 1753.8 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
