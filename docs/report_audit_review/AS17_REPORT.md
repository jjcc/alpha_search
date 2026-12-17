# AS17 | Sector leadership transition

**Evidence status:** VERIFIED_REPLAY  
**Economic disposition:** RETAIN_FOR_REVIEW

Run `as08_20_v2_20261217_as17` · Window 2021-01-04 to 2026-12-14 · Original economic prior Medium-high; original higher-order prior High (higher-order value UNTESTED).

## Decision and result first

AS17 primary at 10 bp ended $133,897.62, net CAGR 5.03%, max drawdown -16.32%, gap to SPY -6.93 pp, zero-entrant months 12; evidence VERIFIED_REPLAY, disposition RETAIN_FOR_REVIEW.

- **Primary rule.** Rank 11 sector ETFs by trailing 63-session total return; buy only sectors newly entering top three from outside top three at prior month-end, one-third NAV each, vacant thirds cash, rebuilt each signal; ties by ticker.
- **Why this label.** reconciliation and required invariants passed; unresolved exposure within 1% audit tolerance
- **Reusable discovery.** A leadership-transition rule can be evaluated separately from persistent leadership by counting actual membership entrants; rank swaps inside the existing top three correctly trade nothing and move the account to cash when no new leader enters.
- **Reopening condition.** Reopen only with a predeclared independent ETF window or after documenting an economic mechanism for transition leadership; no parameter or top-count optimization.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS17_primary | cost_grid | 0.0 | $141,769.04 | 6.05% | -14.99% | -5.95 | $0.00 | 9.654 | 40.00% | 0.00% | $141,769.04 |
| AS17_primary | primary | 10.0 | $133,897.62 | 5.03% | -16.32% | -6.93 | $6,401.61 | 9.661 | 40.04% | 0.00% | $133,897.62 |
| AS17_primary | cost_grid | 25.0 | $122,877.05 | 3.53% | -18.28% | -8.38 | $15,318.09 | 9.672 | 40.10% | 0.00% | $122,877.05 |
| AS17_persistent_top3_63d_control | control | 10.0 | $204,359.03 | 12.78% | -18.89% | 0.82 | $9,232.35 | 9.941 | 99.83% | 0.00% | $204,359.03 |
| AS17_count_matched_strongest_control | control | 10.0 | $129,879.09 | 4.50% | -15.31% | -7.47 | $4,500.13 | 6.380 | 39.96% | 0.00% | $129,879.09 |
| AS17_AS06_126d_rotation_reference | control | 10.0 | $156,370.40 | 7.81% | -20.74% | -4.15 | $6,187.53 | 7.543 | 99.82% | 0.00% | $156,370.40 |
| AS17_equal_sectors_reference | reference | 10.0 | $193,507.96 | 11.75% | -19.24% | -0.22 | $589.68 | 0.689 | 99.87% | 0.00% | $193,507.96 |
| AS17_delay1 | sensitivity | 10.0 | $113,794.84 | 2.20% | -17.69% | -9.76 | $5,899.17 | 9.689 | 40.13% | 0.00% | $113,794.84 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Leadership transition diagnostics

- 63-session total-return rankings on 72 completed month-end signals; entrants per month min/mean/max 0/1.19/3; zero-entrant months 12 of 72; mean target cash fraction from vacant thirds 60.19%.
- Schedule trades only rebuild from scratch each month: entrants are held at one-third target NAV each with vacant thirds in cash; rank swaps among the same top three create no entrant (zero entrants => all cash). Entry/exit count logged in fills; primary total gross notional $$6,401,608.22, fees $$6,401.61.
- Controls at 10 bp: persistent 63d top3 CAGR 12.78%; count-matched strongest CAGR 4.50%; AS06 126d rotation reference CAGR 7.81%; equal sectors reference CAGR 11.75%.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 2.68% |
| Calendar year 2022 return | -2.44% |
| Calendar year 2023 return | 9.45% |
| Calendar year 2024 return | 9.99% |
| Calendar year 2025 return | 0.12% |
| Calendar year 2026 return (partial) | 10.90% |
| 2021_23 strategy return | 9.64% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 22.12% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 15.49 pp) |
| Remaining cumulative advantage after best-year removal | -101.26 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-132.68, 6.51] |
| Complete months / draws / seed | 71 / 2000 / 10417 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $113,794.84 / 2.20% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- ETF data source and validation reuse AS06 config `/home/jchen/workspaces/alpha_search/config/as06_sector_rotation_v1.json`; 1747 sessions verified, 11 sector ETFs + SPY, splits/distributions/corporate-action checks passed=True; SPY 10 bp reconstruction vs $195,733.18 within $0.01=True.
- Signals: 72 completed month-end dates (2020-12-31 to 2026-11-30); warmup 2020 for 63/126-session histories; total-return index includes distributions on ex-date; final close liquidation 2026-12-14; no leverage/shorts.
- Primary fees $$6,401.61; dividends accrued $$4,160.40; ending receivables $$0.00; utilization 40.04%; turnover 9.661.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 0.00e+00.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Independent ETF ledger replay: passed=True, max abs daily NAV difference=$0.00000000; daily reconciliation failures 0 of 1494.
- Required edge fixture: if the same three leaders swap internal ranks, entrants=0 and target schedule is empty/cash; synthetic tests cover this, splits, dividends, costs, missing opens and future-data immutability.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as17/as08_20_v2_20261217_as17`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as17/as08_20_v2_20261217_as17/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 0.41 s; peak worker memory: 2633.1 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
