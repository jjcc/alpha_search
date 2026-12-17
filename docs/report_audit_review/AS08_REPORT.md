# AS08 | Sector-relative momentum

**Evidence status:** DATA_BLOCKED  
**Economic disposition:** INCONCLUSIVE

Run `as08_20_v2_20261217_as08` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS08 primary DATA_BLOCKED (no admissible dated historical sector mapping); labeled diagnostic SIC_PEER_INDUSTRY_DIAGNOSTIC at 10 bp ended $107,569.93, net CAGR 1.24%, max drawdown -33.90%, ending unresolved 71.76% (DATA_LIMITED).

- **Primary rule.** PRIMARY: R126 minus matching sector ETF R126; requires dated historical issuer-to-sector assignment (blocked). DIAGNOSTIC ONLY: SIC peer-industry relative R126 with >=20 other names.
- **Why this label.** No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary.
- **Reusable discovery.** Separating historical SIC peer membership from present-day sector labels makes the data dependency explicit: coverage can look high while the required point-in-time sector provenance is still absent.
- **Reopening condition.** Obtain true point-in-time dated issuer-to-sector assignments available by each signal date, or a predeclared independent replication with that input; do not substitute a present-day cache or SIC diagnostic for the primary.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS08_primary | primary | 10.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| SIC_PEER_INDUSTRY_DIAGNOSTIC | diagnostic | 0.0 | $110,526.18 | 1.70% | -32.92% | -10.30 | $0.00 | 4.558 | 96.83% | 71.02% | $32,025.42 |
| SIC_PEER_INDUSTRY_DIAGNOSTIC | diagnostic | 10.0 | $107,569.93 | 1.24% | -33.90% | -10.73 | $2,776.00 | 4.573 | 97.11% | 71.76% | $30,382.70 |
| SIC_PEER_INDUSTRY_DIAGNOSTIC | diagnostic | 25.0 | $103,232.16 | 0.54% | -35.35% | -11.37 | $6,783.02 | 4.592 | 97.46% | 72.74% | $28,140.15 |
| local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 3.857 | 97.94% | 6.54% | $149,709.58 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Historical sector mapping coverage and SIC scope

- Historical label source: `None`; manifest label_snapshot=2026-11-10; labelled_issuers=5099; monthly label rows=126130.
- Present-day-derived sector coverage across eligible signal rows: mean 98.98%, minimum month 98.40%; historical SIC coverage mean 99.03%, minimum month 98.46%; unknown counts remain in monthly coverage file on NAS. Coverage is reported even though provenance blocks the primary.
- **Why primary is DATA_BLOCKED:** No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary.
- Diagnostic only: SIC peer-industry relative R126 diagnostic (>=20 other eligible names per SIC; historical SIC spans). Not a substitute for the present-day sector primary.

## Diagnostic-only funded accounts

- Diagnostic signals: 72 dates; supported name-observations total/min/mean: 46571 / 460 / 646.8; diagnostic decisions still inherit the same unresolved-exposure and reconciliation limitations as other stock accounts.

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Gap vs SPY (pp) | Fees | Unresolved end | Stress ending NAV | Evidence | Disposition |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| AS08_primary | primary | 10.0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | DATA_BLOCKED | INCONCLUSIVE |
| SIC_PEER_INDUSTRY_DIAGNOSTIC | diagnostic | 0.0 | $110,526.18 | 1.70% | -32.92% | -10.30 | $0.00 | 71.02% | $32,025.42 | DATA_LIMITED | INCONCLUSIVE |
| SIC_PEER_INDUSTRY_DIAGNOSTIC | diagnostic | 10.0 | $107,569.93 | 1.24% | -33.90% | -10.73 | $2,776.00 | 71.76% | $30,382.70 | DATA_LIMITED | INCONCLUSIVE |
| SIC_PEER_INDUSTRY_DIAGNOSTIC | diagnostic | 25.0 | $103,232.16 | 0.54% | -35.35% | -11.37 | $6,783.02 | 72.74% | $28,140.15 | DATA_LIMITED | INCONCLUSIVE |
| local_liquid_control | control | 10.0 | $160,185.00 | 8.25% | -36.34% | -3.71 | $2,781.64 | 6.54% | $149,709.58 |  |  |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.00% | $196,114.74 |  | BENCHMARK |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.00% | $195,733.18 |  | BENCHMARK |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.00% | $195,162.26 |  | BENCHMARK |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.00% | $199,904.59 |  | BENCHMARK_SENSITIVITY |

## Data, coverage and risk

- Historical label source: `None`; manifest label_snapshot=2026-11-10; labelled_issuers=5099; monthly label rows=126130.
- Present-day-derived sector coverage across eligible signal rows: mean 98.98%, minimum month 98.40%; historical SIC coverage mean 99.03%, minimum month 98.46%; unknown counts remain in monthly coverage file on NAS. Coverage is reported even though provenance blocks the primary.
- **Why primary is DATA_BLOCKED:** No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary.
- Diagnostic only: SIC peer-industry relative R126 diagnostic (>=20 other eligible names per SIC; historical SIC spans). Not a substitute for the present-day sector primary.
- Diagnostic signals: 72 dates; supported name-observations total/min/mean: 46571 / 460 / 646.8; diagnostic decisions still inherit the same unresolved-exposure and reconciliation limitations as other stock accounts.
- Unresolved ending/mean exposures for diagnostic account: 71.76% / 46.96%; diagnostic local control net CAGR 8.25%.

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

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as08/as08_20_v2_20261217_as08`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as08/as08_20_v2_20261217_as08/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 6.53 s; peak worker memory: 1537.9 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
