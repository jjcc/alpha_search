# AlphaSearch05: Monthly Momentum After Turnover Costs and Risk

Decision: **ARCHIVE_EARLY**  
Generated: 2026-12-17T01:13:28.264389+00:00  
Run: `as05_v1_20261216` · Config: `/home/jchen/workspaces/alpha_search/config/as05_primary_momentum_v1.json`

## Decision and first screen

Frozen Stage A early-rejection rule triggered under both unresolved-value assumptions

The frozen Stage A early-rejection rule triggered under both unresolved-value assumptions. Stage B was not run; no nomination or live action is authorized.

Primary portfolio: dated US primary NYSE/Nasdaq common shares, one share class per issuer, top-100 12−1 momentum, 1% target per name, fractional shares, next-open simultaneous rebalance, actual traded-notional costs. Benchmark: SPY bought at the first portfolio open and held through the final close, including distributions. Costs are per traded side.

### Paired performance (10 bp per side; continuous account)

| Field | Primary carry | SPY carry | Primary zero-recovery | SPY zero-recovery |
|---|---:|---:|---:|---:|
| Ending NAV | $160,180.35 | $195,733.18 | $89,074.29 | $195,733.18 |
| Cumulative return | 60.18% | 95.73% | -10.93% | 95.73% |
| CAGR | 8.25% | 11.96% | -1.93% | 11.96% |
| Max daily drawdown | -39.14% | -24.12% | -50.84% | -24.12% |
| Annualized volatility | 26.66% | 16.37% | 26.98% | 16.37% |
| Sharpe (0 rf) | 0.432 | 0.774 | 0.063 | 0.774 |
| Beta to SPY | 1.012 | 1.000 | 1.011 | 1.000 |
| Worst year | 0.60% | -17.93% | -12.89% | -17.93% |
| Ending unresolved dollars | $72,408.62 | — | $0.00 | — |

Elapsed-day CAGR uses actual elapsed days / 365.25. Drawdown includes initial capital in the peak series. The zero-recovery scenario values confirmed untradable/unresolved end positions at zero; the carry scenario keeps their last valid mark.

### Stage A frozen gates

| Policy | Net CAGR (10bp) | Spy CAGR (10bp) | G (pp) | D (pp) | Full years | Partial years | Classification |
|---|---:|---:|---:|---:|---:|---|---|
| carry | 8.25% | 11.96% | -3.71 pp | +15.02 pp | 5 | [2026] | **ARCHIVE_EARLY** |
| zero | -1.93% | 11.96% | -13.89 pp | +26.72 pp | 5 | [2026] | **ARCHIVE_EARLY** |

Frozen early-rejection rule: net CAGR ≤ 0, or G < −2 pp, or G ≤ 0 with D ≥ 0. Nomination requires G ≥ +2 pp and G ≥ 0.5 × max(D, 0), plus the Stage B conditions.

### First-screen decision details

- **Period:** 2021-01-04 through 2026-12-14; 5 full calendar years; partial years [2026].
- **Failed gates:** carry policy archive flags {'net_cagr_le_zero': False, 'G_lt_minus_two': True, 'G_le_zero_and_D_ge_zero': True}; zero-recovery policy archive flags {'net_cagr_le_zero': True, 'G_lt_minus_two': True, 'G_le_zero_and_D_ge_zero': True}. Stage B gates apply only if Stage A passes.
- **Largest uncertainty:** confirmed merger/delisting consideration is unavailable; unresolved positions differ by $71,106.06 in ending NAV between carry and zero recovery (+10.18 pp CAGR), yet both unresolved-value assumptions produce the same Stage A classification.
- **Reusable discovery:** the earlier single-year momentum evidence did not persist across this continuous multi-year top-100 12-1 implementation after actual traded-notional costs, turnover and drawdown; the funded base should be judged on net wealth against SPY, not on prediction evidence alone.

### Gross, net and stress outcomes (same continuous account)

| Policy | Cost | Primary ending NAV | SPY ending NAV | Primary CAGR | SPY CAGR | Gap (pp) | Primary max DD | SPY max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| carry | 0bp | $166,407.23 | $196,114.74 | 8.95% | 12.00% | -3.05 pp | -38.53% | -24.12% |
| carry | 5bp_bridge | $163,268.42 | $195,923.86 | 8.60% | 11.98% | -3.38 pp | -38.81% | -24.12% |
| carry | 10bp | $160,180.35 | $195,733.18 | 8.25% | 11.96% | -3.71 pp | -39.14% | -24.12% |
| carry | 25bp | $151,277.89 | $195,162.26 | 7.21% | 11.91% | -4.69 pp | -40.29% | -24.12% |
| zero | 0bp | $92,489.10 | $196,114.74 | -1.31% | 12.00% | -13.30 pp | -49.80% | -24.12% |
| zero | 5bp_bridge | $90,766.17 | $195,923.86 | -1.62% | 11.98% | -13.60 pp | -50.32% | -24.12% |
| zero | 10bp | $89,074.29 | $195,733.18 | -1.93% | 11.96% | -13.89 pp | -50.84% | -24.12% |
| zero | 25bp | $84,179.57 | $195,162.26 | -2.86% | 11.91% | -14.76 pp | -52.36% | -24.12% |

### Annual returns (continuous account; partial years flagged)

| Year | Primary carry | SPY carry | Excess | Partial? | Primary zero | SPY zero |
|---:|---:|---:|---:|---|---:|---:|
| 2021 | 4.65% | 27.95% | -23.30 pp | no | -6.08% | 27.95% |
| 2022 | 0.60% | -17.93% | +18.54 pp | no | -12.89% | -17.93% |
| 2023 | 14.69% | 25.23% | -10.54 pp | no | 1.69% | 25.23% |
| 2024 | 14.60% | 23.85% | -9.25 pp | no | 3.50% | 23.85% |
| 2025 | 11.84% | 16.85% | -5.02 pp | no | 7.76% | 16.85% |
| 2026 | 3.50% | 2.85% | +0.65 pp | yes | -4.01% | 2.85% |

### 2024 slice (continuous account; prior closing NAV as base)

| Cost / policy | Primary 2024 return | SPY 2024 return | Primary 2024 max DD | SPY 2024 max DD |
|---|---:|---:|---:|---:|
| 5bp_bridge / carry | 14.89% | 23.85% | -9.59% | -8.09% |
| 5bp_bridge / zero | 3.77% | 23.85% | -12.23% | -8.09% |
| 10bp / carry | 14.60% | 23.85% | -9.61% | -8.09% |
| 10bp / zero | 3.50% | 23.85% | -12.34% | -8.09% |

The old AlphaSearch03 headline (35.5% vs 23.2% at 5 bp) used a different adjusted source, broader ticker universe, membership-only turnover cost, and a different missing-open fallback. The new 5 bp bridge run is a separate continuous-account measurement and is not tuned to reproduce that headline. The legacy membership comparison, when archived selections are present, is recorded in `legacy_as03_comparison.json`.

## Stage B robustness — skipped

Stage B was not run because Stage A did not pass the frozen early-rejection screen. Control portfolios, diagnostics, delayed purchases and block-bootstrap intervals are deliberately absent rather than invented.

## Attribution and risk observations

- **carry**: peak single-issuer weight 3.77%, mean top-issuer weight 1.59%.
  Ending unresolved positions: 60; peak unresolved carry value $75,115.05 on 2026-09-03; oldest unresolved age 1475 sessions; ending carry value $72,408.62.
  Top five contributors (net PnL including costs/dividends): KOD ($4,360.90), BE ($4,254.40), CVNA ($4,122.47), APP ($3,768.28), HIMS ($3,578.81).
- **zero**: peak single-issuer weight 3.77%, mean top-issuer weight 1.55%.
  Ending unresolved positions: 60; zero policy values them at $0; their last valid marks sum $54,186.39; peak unresolved policy value $2,468.56 on 2026-06-24; oldest unresolved age 1475 sessions.
  Top five contributors (net PnL including costs/dividends): CVNA ($2,813.19), SMCI ($2,648.15), BE ($2,483.87), KOD ($2,478.93), APP ($2,409.77).

- Costs and turnover: primary 10 bp paid $4,587.02 in costs over 6155 fills; gross traded notional was $4,587,016.21 and dividends accrued $3,439.49 (carry).
- Mean daily invested value / NAV: 92.98% (carry), 64.71% (zero); mean locked exposure: 29.62% / 1.43%.
- Missing trades (missing entry opens): 2 carry / 2 zero; skipped fills: 2 / 2; partial fills: 831 / 100; stale-mark events: 55467 / 55467.

## Data boundary, validation and unresolved evidence

- Session calendar and bars: 18700222 valid rows, 1747 sessions 2020-01-02 to 2026-12-14; duplicate ticker-date keys 0; invalid OHLCV rows 0; SPY matches global calendar: True.
- Dated identities: 167 snapshots, 9762 identity episodes; mean eligible names per signal date 1692.2 (range 1367–2034). Excluded ambiguous split tickers: ['PMD', 'QBAK', 'RELV', 'SFE', 'SLG', 'TTSH'].
- Identity availability caveat: dated_directory rows carry as_of_date from the vendor directory query but were retrieved on 2026-12-07; available_at_utc is null. This is a dated vendor backfill, not a contemporaneous snapshot.
- Split validation: 2599 clean events; open/close ratio match either 92.53% (AAPL/NVDA examples recorded in validation artifacts).
- Dividends: 53676 USD CD/SC events; deduplicated exact duplicates 11; missing pay dates 8; invalid pay≤ex dates 65 (exact economic duplicates deduplicated; conflicting pay dates use latest date; missing pay dates remain unpaid receivables; pay<=ex shifted to next session).
- Corporate actions: 7 confirmed option-evidence events applied; the source is not complete for all tickers (corporate_actions is option-contract evidence for a bounded ticker universe; unknown distribution gaps are carried as price moves and terminal events as unresolved). Confirmed merger/liquidation consideration is not available, so terminal/unpriced positions are carried unresolved and zero-recovery is reported alongside carry.

## Verification

- Overall verification passed: **True**
- Independent ledger replay (primary carry/zero) and raw SPY reconstruction: max NAV difference 1.746e-10 (tolerance $0.01); ledger checks passed: True; SPY checks passed: True.
- Independent raw-source rank recomputation (first/middle/last signal dates): passed **True**.
- Synthetic accounting fixtures: 9/9 passed.
- Legacy AS03 membership comparison on 30 common signal dates: mean overlap fraction of our names 82.97%, exact set matches 0; legacy exceptions {'dates': 29, 'missing_entries': 3, 'missing_exits': 36, 'position_slots': 2900}. Differences are expected from source/universe/fee/fallback changes and are not tuned.

## Reproducibility

One offline command (from the project root; output is stored through the `output/` symlink to NAS):

```bash
.venv/bin/python -m experiments.as05.runner --config config/as05_primary_momentum_v1.json --run-id as05_v1_20261216
```

- Run directory: `/mnt/nas_nfs/dev/s104/alpha_search/output/as05/as05_v1_20261216`
- Config hash: `aa49830a65605e7edd19570c53aab5a880922748c28ce334718ae05b79a3e2b7`
- Input manifest hash: `7fa1ae5c42f6c0ecec62295f950db498e6edff8d6525bed87b9cb5feec25e529`
- Implementation hash: `46ca2426fcf20ea7f4b3c9528bc48782fb6a1d1c48b29f9c73a431eb81621bb6`
- Wall time: 59.03 s; peak memory: 4842.8 MB

Preserve this report, the frozen manifest, validation records, ledger and verification outputs. No live changes, optimization, or automatic follow-up are authorized.
