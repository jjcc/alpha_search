# AS18 | Market breadth and participation

**Evidence status:** VERIFIED_REPLAY  
**Economic disposition:** RETAIN_FOR_REVIEW

Run `as08_20_v2_20261217_as18` · Window 2021-01-04 to 2026-12-14 · Original economic prior Medium; original higher-order prior High (higher-order value UNTESTED).

## Decision and result first

AS18 primary at 10 bp ended $150,011.65, net CAGR 7.06%, max drawdown -16.93%, SPY gap -4.90 pp, invested 51/72 months; evidence VERIFIED_REPLAY, disposition RETAIN_FOR_REVIEW.

- **Primary rule.** At completed month-end compute fraction of eligible common stocks with split-consistent P[t] > SMA200; invest SPY at next open only when strictly above 50%, otherwise cash; trade only on state changes; coverage requires >=500 eligible issuers and valid histories for >=95%.
- **Why this label.** reconciliation and required invariants passed; unresolved exposure within 1% audit tolerance
- **Reusable discovery.** Monthly breadth needs explicit denominator coverage and state-change-only trading; comparing common dates with the SPY-SMA200 policy separates participation breadth from price-trend timing and exposes missed rallies.
- **Reopening condition.** Reopen only with an expanded independent market sample or verified historical breadth constituents; do not tune the breadth threshold or add overlays.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS18_primary | cost_grid | 0.0 | $152,686.01 | 7.38% | -16.43% | -4.62 | $0.00 | 2.982 | 70.73% | 0.00% | $152,686.01 |
| AS18_primary | primary | 10.0 | $150,011.65 | 7.06% | -16.93% | -4.90 | $2,267.88 | 2.981 | 70.77% | 0.00% | $150,011.65 |
| AS18_primary | cost_grid | 25.0 | $146,058.54 | 6.58% | -17.68% | -5.33 | $5,591.84 | 2.980 | 70.80% | 0.00% | $146,058.54 |
| AS18_SPY_above_SMA200_control | control | 10.0 | $149,516.19 | 7.00% | -25.98% | -4.96 | $1,650.16 | 2.236 | 80.37% | 0.00% | $149,516.19 |
| AS18_delay1 | sensitivity | 10.0 | $151,026.10 | 7.18% | -19.29% | -4.78 | $2,256.79 | 2.966 | 70.56% | 0.00% | $151,026.10 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Breadth and timing diagnostics

- Monthly candidate dates 72; eligible denominator min/mean/max 1382 / 1713.1 / 2075; valid-history fraction min 100.00%; coverage exceptions (eligible>=500 and valid>=95% required): 0 of 72 months.
- Breadth P[t]>SMA200 mean/min/max 57.00% / 16.49% / 90.35%; invested months 51 of 72; switches 17; agreement with SPY-above-SMA200 policy 90.28% on 72 monthly dates.
- SPY-above-SMA200 control 10 bp CAGR 7.00%, max drawdown -25.98%; primary 10 bp CAGR 7.06%, max drawdown -16.93%.
- Circular-shift monthly timing controls: 500 draws sampled with replacement from nonzero monthly state-change lags, unique lags 17; primary CAGR percentile 51.4; shifts are descriptive timing controls, not independent paths.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 23.84% |
| Calendar year 2022 return | -11.33% |
| Calendar year 2023 return | 4.71% |
| Calendar year 2024 return | 24.68% |
| Calendar year 2025 return | 6.00% |
| Calendar year 2026 return (partial) | -1.29% |
| 2021_23 strategy return | 14.99% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 30.46% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 6.60 pp) |
| Remaining cumulative advantage after best-year removal | -69.33 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-105.73, 12.50] |
| Complete months / draws / seed | 71 / 2000 / 10418 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $151,026.10 / 7.18% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- Stock breadth eligibility uses AS05R corrected monthly candidates on each signal date; 200-session SMA requires valid split-consistent closes; coverage exceptions flagged before scoring: 0. Missing coverage is not treated as bearish.
- ETF/SPY timing uses AS06 validated ETF data; SPY 10 bp SPY reconciliation within $0.01: True; all trades charged on state changes only; final close liquidation.
- Primary fees $$2,267.88; dividends accrued $$6,991.38; utilization 70.77%; time in market 70.83%.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 1.16e-10.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Independent ETF ledger replay: passed=True, max abs daily NAV difference=$0.00000000; reconciliation failures 0.
- Required edge fixtures: exactly 50% breadth implies cash; missing directory triggers a coverage exception; tomorrow's membership cannot change today's breadth (synthetic tests).

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as18/as08_20_v2_20261217_as18`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as18/as08_20_v2_20261217_as18/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 4.14 s; peak worker memory: 2633.1 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
