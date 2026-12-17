# AS16 | Gap continuation and reversal

**Evidence status:** VERIFIED_REPLAY  
**Economic disposition:** DEPRIORITIZE

Run `as08_20_v2_20261217_as16` · Window 2021-01-04 to 2026-12-14 · Original economic prior Medium-high; original higher-order prior Very high (higher-order value UNTESTED).

## Decision and result first

AS16 continuation 10 bp ended $2,783.70, net CAGR -45.26%, max drawdown -97.70%, SPY gap -57.22 pp; 20911 intraday fills, 13 failed closing exits locked; evidence VERIFIED_REPLAY, disposition DEPRIORITIZE.

- **Primary rule.** Daily positive opening gap >=3% (continuation arm) / <=-3% (fixed reversal arm), rank absolute gap; observe completed first minute 09:30-09:31 bar close, freeze 5% prior-NAV shares, enter 09:32 minute open; exit same-day closing auction minute; 20 slots; stress 09:35 entry; no shorts/overnight by design.
- **Why this label.** reconciliation and required invariants passed; unresolved exposure within 1% audit tolerance.
- **Reusable discovery.** Same-day gap events can be evaluated with bar-start minute timestamps by observing the completed 09:30-09:31 first minute, entering at the 09:32 open, and using the session-specific SPY closing minute for the auction exit; failed exits create explicit locked overnight positions instead of theoretical fills.
- **Reopening condition.** Reopen only with a verified auction-print minute feed or predeclared independent intraday sample; do not tune gap thresholds or entry/exit minutes.

## Accounts and costs

| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AS16_continuation_entry_0932 | primary | 10.0 | $2,783.70 | -45.26% | -97.70% | -57.22 | $42,584.80 | 338.966 | 0.05% | 0.00% | $2,783.70 |
| AS16_continuation_entry_0932 | cost_grid | 0.0 | $22,545.65 | -22.17% | -83.02% | -34.17 | $0.00 | 346.127 | 0.05% | 0.00% | $22,545.65 |
| AS16_continuation_entry_0932 | cost_grid | 25.0 | $120.38 | -67.73% | -99.90% | -79.63 | $62,478.33 | 346.094 | 0.05% | 0.00% | $120.38 |
| AS16_reversal_entry_0932 | cost_grid | 10.0 | $10,280.13 | -31.80% | -90.70% | -43.76 | $62,755.89 | 301.869 | 0.02% | 0.00% | $10,280.13 |
| AS16_reversal_entry_0932 | cost_grid | 0.0 | $65,383.03 | -6.90% | -52.62% | -18.90 | $0.00 | 309.652 | 0.02% | 0.00% | $65,383.03 |
| AS16_reversal_entry_0932 | cost_grid | 25.0 | $638.96 | -57.26% | -99.40% | -69.17 | $76,352.46 | 299.702 | 0.02% | 0.00% | $638.96 |
| AS16_continuation_stress_0935 | sensitivity | 10.0 | $5,926.17 | -37.84% | -95.09% | -49.80 | $53,488.05 | 341.414 | 0.05% | 0.00% | $5,926.17 |
| SPY_single_purchase_0bp | benchmark | 0.0 | $196,114.74 | 12.00% | -24.12% | n/a | $0.00 | 0.333 | 96.83% | 0.00% | $196,114.74 |
| SPY_single_purchase_10bp | benchmark | 10.0 | $195,733.18 | 11.96% | -24.12% | n/a | $285.54 | 0.333 | 96.83% | 0.00% | $195,733.18 |
| SPY_single_purchase_25bp | benchmark | 25.0 | $195,162.26 | 11.91% | -24.12% | n/a | $712.79 | 0.333 | 96.83% | 0.00% | $195,162.26 |
| SPY_dividend_reinvested_10bp | sensitivity | 10.0 | $199,904.59 | 12.36% | -24.47% | n/a | $310.69 | 0.359 | 99.79% | 0.00% | $199,904.59 |

## Intraday execution and arm diagnostics

- Continuation primary (09:32 entry, 10 bp): total gap signals 54145, listed top candidates 35350, filled entries 20911, closed exits 20898, failed closing exits/halts locked overnight 13, delayed open exits 13, overnight locked position-days 0.
- Continuation fill misses: missing minute rows 1504, missing first-minute close 0, missing 09:32 entry open 0, capacity/full 12935, already held 0; intraday invested minutes 8068446.0.
- Reversal arm (09:32 entry, 10 bp): total signals 51664, filled entries 18513, closed exits 18507, failed closing exits 6, delayed open exits 6, overnight locked position-days 0.
- 09:35 entry stress (continuation, 10 bp): filled entries 20932, closed exits 20919, failed closing exits 13; ending NAV $5,926.17, CAGR -37.84%.
- SPY same-interval intraday reference: 1494 days available; mean 09:32-to-close interval return 0.01%, median 0.04%, positive fraction 53.15%. Continuous SPY single-purchase account remains the mandatory external benchmark.

## Data, coverage and risk

- Local minute source `/mnt/nas_share/dev/data/shared/eroya_parquet/us-stocks-minute-aggs`; 2021-2026 monthly parquet files scanned 72; extracted 2944490 required minute rows for event candidates and SPY. Timestamps are UTC bar-start stamps; converted to America/New_York gives minute-start labels (09:30 bar = completed first minute ending 09:31; enter at 09:32 open; stress at 09:35 open).
- Daily gap event universe from the AS05R corrected panel with latest available month-end directory snapshot: previous-close daily eligibility and 20-session liquidity/history checks; prior close adjusted for splits; known ex-distribution dates and ambiguous-action rows removed; gap >=3% continuation and gap <=-3% reversal; rank by absolute gap. Files scanned: 72 months; SPY same-day close timestamps available 1494/1494 sessions.
- Primary unresolved ending/mean exposure: 0.00% / 0.05%; no shorting or intentional overnight exposure; any failed closing exit is locked to the first executable subsequent regular open and reported in cases/events on NAS.
- Daily open-to-close results are descriptive only and are not substituted for the intraday primary. All fills use minute open/close data; trigger-day daily open is never used as an entry fill.

## Validation and audit

- Independent ledger replay / accounting check: passed; daily reconciliation failed 0 of 1494.
- Mandatory SPY 10 bp reconciliation within $0.01: True; configured SPY ending NAV $195,733.18.
- Tests: see batch pytest record for tests/test_base08_20_common.py; AS16 pure helpers test gap/action adjustment, freeze shares from first-minute close, 09:32/09:35 entry times, entry-minute price invariance and early close/DST/halting behaviors.
- Required fixture: changing the last price of the entry minute does not alter selection because selection is based on daily opening gap and rank; entry at 09:32/09:35, never trigger open; DST conversion, early close via SPY closing minute, halted/missing closing minute lock handling exercised in synthetic tests and logs.
- Exact command run; scan/extraction time 152.11 s before final report; daily reconciliation failures 0 of 1494.

## Reproducibility

```bash
.venv/bin/python -m experiments.base08_20.batch_runner --config config/as08_20_batch_v1.json --batch-run-id as08_20_v2_20261217
```

- Run directory (NAS): `/home/jchen/workspaces/alpha_search/output/as16/as08_20_v2_20261217_as16`
- Artifact manifest: `/home/jchen/workspaces/alpha_search/output/as16/as08_20_v2_20261217_as16/artifacts_manifest.json`
- Config hash: `c344ce71dcf34b38643815692c06fd7b6692b7be4adf63a2239decfa5835953b`
- Observed study wall time: 152.14 s; peak worker memory: 2633.1 MB

No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.
