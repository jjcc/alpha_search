# AlphaSearch01: Daily Price/Volume Formula Tournament Plan

## Purpose

Run the first evidence-producing alpha-factory tournament on the linked daily
US-stock history. This is signal discovery, not a trading strategy or live
trading authorization.

## Plain-language terms

- **Candidate:** one canonical formula proposed by the search.
- **Tournament:** every candidate evaluated under one frozen dataset, seed,
  budget, and scoring procedure; the ledger includes failures and rejections.
- **Holdout:** dates withheld from discovery decisions until final comparison.
- **Shadow-only:** a result may be recorded and studied but cannot affect a
  scanner, capital allocation, or trade.

## Frozen source, population, and timing

- Source: `shared/history/us-stocks-daily-adjusted-*.csv.gz`, inspected 2026-09-03.
- Input grain: one ticker and trading date with adjusted OHLCV, VWAP, and
  transaction count. Candidate key is `(ticker, trade_date)`.
- Signal time: market close on date *t*. All formula inputs use only rows dated
  at or before *t*; target is adjusted close-to-close forward return beginning
  after *t*.
- Eligible row: at least 126 prior rows for the ticker, close >= $5, and 20-day
  average dollar volume >= $1m. The liquidity rule is an availability proxy,
  not a claim of tradability.
- Exact-session rule: a target is retained only when the ticker has every next
  global market session required for its horizon. Missing ticker sessions are
  censored rather than bridged.
- Horizons: 1, 5, 20 trading sessions. Main discovery score is mean daily
  Spearman IC at 5 sessions; 1/20-session results are recorded as decay checks.
- Development period: 2022-01-03 through 2024-12-31. Holdout: 2025-01-02
  through 2025-12-31. 2026 data is excluded from this first tournament.

## Search directions and fixed budget

The same 200-candidate deterministic random-search budget and seed `20260903`
apply to each direction. Each direction receives the same grammar, eligibility,
folds, horizon set, and reporting. Duplicate canonical hashes are logged and
rejected; a rejected formula still consumes a trial.

1. **Medium-horizon momentum:** price returns, moving means, and volatility
   scaling; tests slow information diffusion / underreaction.
2. **Short-horizon reversal:** 1- to 5-session price moves and short-term
   volatility; tests temporary liquidity pressure or overreaction.
3. **Price-volume participation:** relative volume, volume change, and their
   interaction with returns; tests information arrival or participation change.
4. **Volatility/range state:** realised volatility, intraday range, and their
   interaction with trend; tests compression/expansion and risk appetite.

No fundamentals, options, GEX, sector-neutralisation, or market-neutralisation
are admitted in AlphaSearch01: their point-in-time timestamps/classifications
have not passed this study's source gate.

The executable grammar uses precomputed causal primitives (`price.return_*`,
`price.volatility_20d`, `price.range_pct`, `volume.relative`, and
`volume.change_5d`) plus safe arithmetic, absolute value, clipping, and
cross-sectional ranks/z-scores. This keeps the first tournament small enough
to audit while still testing each direction; a later grammar extension must be
versioned as a new study.

## Gates before outcome interpretation

1. Required OHLCV columns, valid dates/prices/volumes, no duplicate
   ticker-dates, and file/date coverage must pass.
2. Independent target recomputation and exact-session censoring must pass.
3. The formula executor must reject future access, non-finite values, unsafe
   divide denominators, out-of-range lookbacks, and unavailable features.
4. Each retained completed trial must have daily IC, coverage, decile spread,
   all three horizons, and its source/config/code provenance in the ledger.

## Advancement gates

A candidate can be marked `shadow_candidate` only if it has nontrivial
coverage, directionally stable development subperiod results, a positive
holdout IC/spread in the same direction, and a documented mechanism plus
falsifier. This study will not compute DSR/PBO/CSCV until the full tournament
artifact exists; before any promotion, those defenses, diversity filtering,
matched negative controls, dependence-aware uncertainty, and a distinct
cost/capacity study are mandatory.

## Outputs

- `artifacts/alphasearch01/quality.json` and `quality_report.md`
- `artifacts/alphasearch01/panel.parquet` (if quality passes)
- `artifacts/alphasearch01/experiments.sqlite` append-only event ledger
- `artifacts/alphasearch01/trial_metrics.parquet` and `summary.json`
- `docs/alphasearch01_daily_price_volume_report.md`
