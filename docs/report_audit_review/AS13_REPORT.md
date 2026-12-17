# AS13 | Volatility contraction and expansion

**Evidence status:** DATA_LIMITED  
**Economic disposition:** DEPRIORITIZE

Run `as08_20_v2_20261217_as13` · Window 2021-01-04 to 2026-12-14 · Original economic prior Medium-high; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS13 primary at 10 bp ended $88,590.36, net CAGR -2.02%, max drawdown -31.83%, gap to SPY -13.98 pp; 954 fills from 15543 logged signals; ending unresolved 91.34%; evidence DATA_LIMITED, disposition DEPRIORITIZE.

- **Primary rule.** At t: prior 10/60 sample return std ending t-1, std60>0 and std10/std60<=0.60; close > max prior 20 closes and daily return >2*prior10 std; rank daily return / prior60 vol; 20 slots; H=10 sessions.
- **Why this label.** ending unresolved exposure 91.34% or mean unresolved exposure 66.07% exceeds 1%
- **Reusable discovery.** Computing both prior volatility windows strictly through t-1 prevents a large t-day move from manufacturing its own contraction signal; the no-contraction control isolates signal scarcity from tail-loss avoidance.
- **Reopening condition.** Reopen with a fresh independent sample and adjudicated settlement for missing exits; no parameter search or overlay.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS13_primary | cost_grid | 0.0 | $91,737.76 | -1.44% | -30.82% | -13.44 | $0.00 | 13.435 | 92.08% | 95.65% | $3,988.45 |
| AS13_primary | primary | 10.0 | $88,590.36 | -2.02% | -31.83% | -13.98 | $8,054.99 | 14.032 | 91.60% | 91.34% | $7,674.50 |
| AS13_primary | cost_grid | 25.0 | $78,578.97 | -3.97% | -36.76% | -15.88 | $18,126.14 | 13.754 | 92.15% | 95.47% | $3,557.66 |
| AS13_no_contraction_control | control | 0.0 | $70,919.44 | -5.62% | -38.47% | -17.62 | $0.00 | 17.961 | 88.36% | 80.66% | $13,714.18 |
| AS13_no_contraction_control | control | 10.0 | $63,966.34 | -7.24% | -42.79% | -19.20 | $7,795.15 | 17.936 | 88.75% | 83.82% | $10,347.82 |
| AS13_no_contraction_control | control | 25.0 | $52,430.43 | -10.29% | -49.41% | -22.20 | $16,914.55 | 17.256 | 88.80% | 94.42% | $2,926.46 |
| AS13_delay1 | sensitivity | 10.0 | $81,102.57 | -3.46% | -36.63% | -15.42 | $8,572.82 | 16.772 | 90.48% | 84.94% | $12,211.99 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Volatility contraction/expansion diagnostics

Contraction primary signals logged 15543; accepted/filled 954/954; skipped full 14444, held 76, missing open 7, insufficient cash 23, past cutoff 39. Same high/expansion/no-contraction control fills 2445. Prior 10/60 volatilities exclude day t; an extreme move at t leaves both prior volatility measures unchanged, and a tied prior high is not a breakout.

## Independent equal-dollar opportunity screen (all unfiltered signals, net of round-trip 10 bp)

| Screen | Opportunities | Missing entry | Missing exit | Gross mean | Net mean | Net median | Net excess vs SPY mean | Net excess median | Net excess 5th pct | Worst net excess |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| primary signals | 15504 | 0.20% | 1.18% | 0.25% | -0.93% | -0.15% | -1.4 bp | -0.8 bp | -13.9 bp | -109.9 bp |
| control signals | 52970 | 0.09% | 0.55% | 0.22% | -0.44% | -0.13% | -0.8 bp | -0.7 bp | -13.9 bp | -109.9 bp |

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 8.56% |
| Calendar year 2022 return | -9.16% |
| Calendar year 2023 return | -8.98% |
| Calendar year 2024 return | -0.41% |
| Calendar year 2025 return | 1.00% |
| Calendar year 2026 return (partial) | -1.88% |
| 2021_23 strategy return | -10.24% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | -1.30% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 8.78 pp) |
| Remaining cumulative advantage after best-year removal | -140.99 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-215.05, -27.10] |
| Complete months / draws / seed | 71 / 2000 / 10413 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $81,102.57 / -3.46% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `/mnt/nas_nfs/dev/s104/alpha_search/output/as05r/as05r_v1_20261217/cache/corrected_47b1d93524f0c6593051` passed=True; daily universe size 3773 assets ever eligible in monthly snapshots, with daily eligibility reconstructed from the latest available month-end snapshot plus 253-close history, raw close >= $5, 20-session average dollar volume >= $10M and latest volume > 300k.
- Daily signals evaluated on 1494 sessions; primary signals 15543; fills 1890; mean positions 19.5; ending unresolved 91.34%; mean unresolved 66.07%; missing-close mean count 13.18.
- Daily studies use the latest already available directory snapshot (aging monthly snapshot, never the next snapshot) and never interpolate membership; historical vendor backfills remain inherited from the frozen AS05R panel. Missing-close equity marks are stressed at zero on identical orders and restored on resumption.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 7.28e-11.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Event account independent ledger replay: passed=True, max abs daily NAV difference=$0.00000000; five-way reconciliation failures 0 of 1494.
- Required edge fixture: repeated qualifying closes create one crossing event until R5 resets above -5% (AS11); prior volatility windows exclude t and tied prior high is not a breakout (AS13); synthetic tests in tests/test_base08_20*.py.
- Opportunity screen unfiltered opportunities: 15504; missing entry fraction 0.20%; missing exit fraction 1.18%; net excess mean -1.4 bp, worst -109.9 bp.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as13/as08_20_v2_20261217_as13`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as13/as08_20_v2_20261217_as13/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 6.68 s; peak worker memory: 1753.8 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
