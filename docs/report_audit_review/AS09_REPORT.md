# AS09 | Residual momentum

**Evidence status:** DATA_BLOCKED  
**Economic disposition:** INCONCLUSIVE

Run `as08_20_v2_20261217_as09` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS09 primary DATA_BLOCKED (no admissible dated historical sector mapping); labeled diagnostic MARKET_ONLY_DIAGNOSTIC at 10 bp ended $75,764.14, net CAGR -4.56%, max drawdown -49.20%, ending unresolved 79.77% (DATA_LIMITED).

- **Primary rule.** PRIMARY: 126-day two-factor SPY+sector residual fit to t-63, sum 63 residuals (blocked by sector mapping). DIAGNOSTIC ONLY: market-only SPY residual momentum on all eligible stocks.
- **Why this label.** No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary.
- **Reusable discovery.** Separating historical SIC peer membership from present-day sector labels makes the data dependency explicit: coverage can look high while the required point-in-time sector provenance is still absent.
- **Reopening condition.** Obtain true point-in-time dated issuer-to-sector assignments available by each signal date, or a predeclared independent replication with that input; do not substitute a present-day cache or SIC diagnostic for the primary.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS09_primary | primary | 10.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| MARKET_ONLY_DIAGNOSTIC | diagnostic | 0.0 | $78,811.12 | -3.93% | -47.55% | -15.93 | $0.00 | 8.357 | 99.82% | 79.08% | $16,486.50 |
| MARKET_ONLY_DIAGNOSTIC | diagnostic | 10.0 | $75,764.14 | -4.56% | -49.20% | -16.52 | $4,459.93 | 8.343 | 99.90% | 79.77% | $15,325.73 |
| MARKET_ONLY_DIAGNOSTIC | diagnostic | 25.0 | $71,524.18 | -5.48% | -51.52% | -17.39 | $10,692.42 | 8.318 | 99.95% | 80.70% | $13,802.33 |
| local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| raw_R63_same_regression_support_control | control | 10.0 | $105,604.09 | 0.92% | -40.29% | -11.04 | $4,679.75 | 6.756 | 99.32% | 79.69% | $21,448.82 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Historical sector mapping coverage and SIC scope

- Historical label source: `None`; manifest label_snapshot=2026-11-10; labelled_issuers=5099; monthly label rows=126130.
- Present-day-derived sector coverage across eligible signal rows: mean 98.98%, minimum month 98.40%; historical SIC coverage mean 99.03%, minimum month 98.46%; unknown counts remain in monthly coverage file on NAS. Coverage is reported even though provenance blocks the primary.
- **Why primary is DATA_BLOCKED:** No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary.
- Diagnostic only: Single-factor SPY residual momentum diagnostic on all eligible stocks (126 daily simple-return observations ending t-63; sum 63 out-of-estimation residuals). Primary two-factor residual momentum is blocked by missing dated historical sector assignments; this variant is never relabeled as the primary.

## Diagnostic-only funded accounts

- Diagnostic eligible/valid per date total/min/mean: 123346 / 1382 / 1713.1; valid residuals total/min/mean: 123346 / 1382 / 1713.1; mean market beta 1.110.

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Gap vs SPY (pp) | Fees | Unresolved end | Stress ending NAV | Evidence | Disposition |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| AS09_primary | primary | 10.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | DATA_BLOCKED | INCONCLUSIVE |
| MARKET_ONLY_DIAGNOSTIC | diagnostic | 0.0 | $78,811.12 | -3.93% | -47.55% | -15.93 | $0.00 | 79.08% | $16,486.50 | DATA_LIMITED | DEPRIORITIZE |
| MARKET_ONLY_DIAGNOSTIC | diagnostic | 10.0 | $75,764.14 | -4.56% | -49.20% | -16.52 | $4,459.93 | 79.77% | $15,325.73 | DATA_LIMITED | DEPRIORITIZE |
| MARKET_ONLY_DIAGNOSTIC | diagnostic | 25.0 | $71,524.18 | -5.48% | -51.52% | -17.39 | $10,692.42 | 80.70% | $13,802.33 | DATA_LIMITED | DEPRIORITIZE |
| local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 6.54% | $149,709.58 |  |  |
| raw_R63_same_regression_support_control | control | 10.0 | $105,604.09 | 0.92% | -40.29% | -11.04 | $4,679.75 | 79.69% | $21,448.82 |  |  |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.00% | $196,114.74 |  | BENCHMARK |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.00% | $195,733.18 |  | BENCHMARK |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.00% | $195,162.26 |  | BENCHMARK |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.00% | $199,904.59 |  | BENCHMARK_SENSITIVITY |

## Data, coverage and risk

- Historical label source: `None`; manifest label_snapshot=2026-11-10; labelled_issuers=5099; monthly label rows=126130.
- Present-day-derived sector coverage across eligible signal rows: mean 98.98%, minimum month 98.40%; historical SIC coverage mean 99.03%, minimum month 98.46%; unknown counts remain in monthly coverage file on NAS. Coverage is reported even though provenance blocks the primary.
- **Why primary is DATA_BLOCKED:** No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary.
- Diagnostic only: Single-factor SPY residual momentum diagnostic on all eligible stocks (126 daily simple-return observations ending t-63; sum 63 out-of-estimation residuals). Primary two-factor residual momentum is blocked by missing dated historical sector assignments; this variant is never relabeled as the primary.
- Diagnostic eligible/valid per date total/min/mean: 123346 / 1382 / 1713.1; valid residuals total/min/mean: 123346 / 1382 / 1713.1; mean market beta 1.110.
- Unresolved ending/mean exposures for diagnostic account: 79.77% / 45.55%; diagnostic local control net CAGR 8.25%.

## Validation and audit

- Independent daily ledger replay: failed/not applicable; max abs daily NAV difference 0.00e+00.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Diagnostic independent ledger replay: passed=True, max abs daily NAV difference=$0.00000000; diagnostic daily reconciliation failures 0 of 1494.
- Present-day label propagation cannot be upgraded to a dated historical sector assignment by this run; coverage was measured on every signal date before reporting.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as09/as08_20_v2_20261217_as09`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as09/as08_20_v2_20261217_as09/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 6.91 s; peak worker memory: 1612.6 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
