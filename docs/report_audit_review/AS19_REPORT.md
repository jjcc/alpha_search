# AS19 | Trend-based exposure management

**Evidence status:** VERIFIED_REPLAY  
**Economic disposition:** RETAIN_FOR_REVIEW

Run `as08_20_v2_20261217_as19` · Window 2021-01-04 to 2026-12-14 · Original economic prior High; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS19 primary at 10 bp ended $186,415.75, net CAGR 11.05%, max drawdown -8.85%, SPY gap -0.91 pp, invested 65.46%; evidence VERIFIED_REPLAY, disposition RETAIN_FOR_REVIEW.

- **Primary rule.** Daily 126-session price channel on split-consistent SPY: enter when close strictly exceeds prior 126-session high, exit when close strictly falls below prior 63-session low, otherwise retain state; current t excluded from both reference windows; start cash, carry warmup state to first funded open.
- **Why this label.** reconciliation and required invariants passed; unresolved exposure within 1% audit tolerance
- **Reusable discovery.** Evaluating a fixed daily channel with explicit warmup state, state-change-only execution and equal-exposure SPY timing controls shows the path of drawdown avoidance versus missed rallies without treating the timing rule as a stock-selection signal.
- **Reopening condition.** Reopen with an independent out-of-window SPY path or a predeclared model deciding when to trust the regime rule (deferred higher-order work); do not tune the channel lengths.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS19_primary | cost_grid | 0.0 | $188,237.09 | 11.23% | -8.67% | -0.77 | $0.00 | 1.694 | 65.05% | 0.00% | $188,237.09 |
| AS19_primary | primary | 10.0 | $186,415.75 | 11.05% | -8.85% | -0.91 | $1,430.79 | 1.693 | 65.06% | 0.00% | $186,415.75 |
| AS19_primary | cost_grid | 25.0 | $183,715.69 | 10.77% | -9.12% | -1.13 | $3,549.29 | 1.692 | 65.09% | 0.00% | $183,715.69 |
| AS19_monthly_SPY_SMA200_control | control | 10.0 | $149,516.19 | 7.00% | -25.98% | -4.96 | $1,650.16 | 2.236 | 80.37% | 0.00% | $149,516.19 |
| AS19_delay1 | sensitivity | 10.0 | $184,754.98 | 10.88% | -11.25% | -1.08 | $1,413.19 | 1.688 | 65.11% | 0.00% | $184,754.98 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Trend exposure diagnostics

- Daily 126-session high entering / 63-session low exit on split-consistent SPY; warmup state reconstructed from 2020-01-02; carry state into first funded open 2021-01-04: 1.
- Funded states: 978 invested days of 1494 (65.46%); switches 9; longest cash run 333 sessions; median/mean time to re-enter after exits 65.0/121.5 sessions.
- Drawdown avoided vs monthly SPY/SMA200 control: 17.13 pp difference in maximum drawdown magnitude; SPY compounded return during prior-state cash days (missed rally) 6.11%; monthly SPY/SMA200 control CAGR 7.00% vs primary 11.05%.
- Circular-shift daily decision controls: 500 draws from nonzero lags 1..1746, unique lags 418; primary CAGR percentile 85.8; shifts are descriptive timing controls, not independent paths.

## Robustness, calendar decomposition and delay sensitivity

| Period/check | Value |
|---|---:|
| Calendar year 2021 return | 27.95% |
| Calendar year 2022 return | -6.21% |
| Calendar year 2023 return | 8.25% |
| Calendar year 2024 return | 24.54% |
| Calendar year 2025 return | 9.11% |
| Calendar year 2026 return (partial) | 5.60% |
| 2021_23 strategy return | 29.91% |
| 2021_23 SPY return | 31.49% |
| 2024_26 strategy return | 43.50% |
| 2024_26 SPY return | 48.86% |
| Strongest relative full year removed | 2022 (excess 11.73 pp) |
| Remaining cumulative advantage after best-year removal | -39.75 pp |
| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [-67.05, 34.87] |
| Complete months / draws / seed | 71 / 2000 / 10419 |
| One-session entry-delay sensitivity: ending NAV / CAGR | $184,754.98 / 10.88% |

Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.

## Data, coverage and risk

- SPY validation reuses AS06 data; SPY 10 bp single-purchase reconstruction within $0.01 of $195,733.18: True. No leverage, shorts or interest; time in cash earns zero.
- Daily decision states 1747 sessions from 2020-01-02; funded decisions start 2021-01-04 and stop opening new exposure after the final eligible close; final close liquidation 2026-12-14.
- Primary fees $$1,430.79; dividends accrued $$6,787.75; utilization 65.06%; terminal receivables $$0.00.

## Validation and audit

- Independent daily ledger replay: passed; max abs daily NAV difference 5.82e-11.
- Mandatory SPY 10 bp reconciliation: reconstructed $195,733.18 vs reported $195,733.18; within $0.01: True.
- Tests: see batch test record `/mnt/nas_nfs/dev/s104/alpha_search/output/base08_20/as08_20_v2_20261217/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.
- Independent ETF ledger replay: passed=True, max abs daily NAV difference=$0.00000000; reconciliation failures 0.
- Required edge fixtures: equality at either channel boundary leaves state unchanged; excluded t from both reference windows; state cannot flip before determining close (synthetic tests).

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as19/as08_20_v2_20261217_as19`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as19/as08_20_v2_20261217_as19/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 3.74 s; peak worker memory: 2633.1 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
