# AlphaSearch04 Data Readiness and Implementation Report

Updated: 2026-09-03  
Decision: **implementation ready for synthetic verification; prospective observation blocked**

## Technical summary

AlphaSearch04 should remain the next trend study, but its evidence clock cannot
start. The linked archive is a large, internally consistent market-history
snapshot: 18,634,885 daily rows, 41,046 ticker strings, 1,255 sessions, zero
duplicate ticker-date keys, and an exact match between the union calendar and
SPY from 2021-07-22 through 2026-07-22. It does not identify historical common
stocks, listing intervals, delisting/cash-merger proceeds, the provider's
adjustment rules, or source-arrival time. Five of six frozen prerequisites
therefore fail.

An expanded read-only audit of the aggregation main project, `ml`,
`new_approach`, and `third_approach` found useful staging evidence but no source
that changes these gates. The 98,260-row “security episode” catalog is generated
from ticker price gaps, not permanent identity; the statement/CIK and current
sector bridges are not effective-dated; and no branch contains terminal
corporate-action valuation. See the dedicated aggregation reference-data audit
for the complete lineage and counts.

The risk-managed shadow engine is now implemented without looking at a new
market outcome. It constructs a strict 63-return equal-weight volatility
history from 64 exact-session closes, moves to cash when that history is
incomplete, solves target holdings after transaction costs without leverage,
keeps missing new entries in cash, and refuses to invent a stale price for an
existing holding. Its signal and daily-capital event store is append-only,
allows one terminal decision per registered signal, and cryptographically
chains every event. The real ledger exists but contains zero observations.

This is an engineering milestone, not alpha evidence. No 2025 or 2026 outcome
was used to change the frozen 15% volatility target, 63-session lookback,
ranking rule, costs, or gates.

## One prerequisite passes; five still block observation

| Frozen prerequisite | Status | Evidence and implication |
|---|---:|---|
| Global session calendar | Pass | All 1,255 union dates match SPY dates in the audited snapshot. Exact-session lags are feasible. |
| Point-in-time security type | Blocked | Price rows have ticker and OHLCV fields only. ETFs, ADRs, OTC securities, preferreds, and other products cannot be excluded historically with evidence. |
| Listing and exchange eligibility | Blocked | No exchange or effective listing interval is present. Current TradingView/yfinance fields in the sister project are not historical evidence. |
| Delisting and cash-merger returns | Blocked | No delisting return, merger consideration, liquidation distribution, or equivalent event table exists. Missing exits cannot be valued defensibly. |
| Adjustment semantics | Blocked | Filenames say “adjusted,” but no inspected local provider document defines whether open/close and volume reflect splits, dividends, symbol changes, or merger cash. |
| Source-arrival timestamps | Blocked | The market `timestamp` aligns to the trading event; it is not an ingestion time. Filesystem modification time is also not proof of when data first became available. |

The latest market row is 2026-07-22. Even if the semantic blockers were fixed,
this snapshot cannot form the earliest frozen 2026-09-30 signal.

## The linked data is useful, but only within its proven scope

The 12 price files have one schema and no duplicate ticker-date keys. The audit
found 212 invalid rows (0.00114%): zero or otherwise invalid open/close values,
primarily in thinly traded symbols during 2022–2025. Those rows can be excluded
deterministically, but exclusion does not solve delisting treatment.

The three financial-statement histories contain 680,393 rows, CIK, period end,
and filing date with no missing filing dates. They are promising inputs for a
future filing-date-as-of feature layer. They do not contain accession/revision
IDs or source-arrival timestamps, and their ticker arrays are not documented as
historically effective. They must not be used as the stock-universe authority.

The sister project's sector lookup has 7,410 unique tickers: 4,219 current
yfinance GICS mappings, 1,274 SEC SIC fallbacks, and 1,917 rows without a source
classification. It has no effective dates. It is suitable for descriptive
sector features or coverage analysis, but not for proving historical listing
eligibility or sector membership.

The sister project also contains two reusable but non-authoritative bridges:
98,260 observed ticker-gap episodes across 40,231 tickers and 14,478
statement-observed ticker/CIK pairs. They are now copied into explicitly labelled
staging tables with source hashes and false gate-eligibility flags. TradingView
preserves exchange and stock type for 62,090 filtered candidate observations,
but only from 157 candidate snapshots beginning June 19, 2026; it is not a
full-universe history. None of these assets supplies delisting returns, merger
consideration, liquidation distributions, or symbol-successor links.

## Implemented safeguards preserve the frozen test

The implementation adds four boundaries needed before unattended observation:

1. A selected basket needs 64 valid positive closes for every name to produce
   exactly 63 daily returns. Any gap records a cash decision.
2. Exposure remains `min(1, 0.15 / annualized volatility)` with no leverage and
   no floor. Nothing was optimized on exposed outcomes.
3. Open rebalancing reserves transaction costs before final sizing. A missing
   new entry remains cash; a missing mark for an existing holding raises an
   exception so a delisting record must be supplied explicitly.
4. Signal registration, acceptance/rejection, daily marks, and exceptions are
   immutable hash-chained events. Unique constraints prevent a second terminal
   outcome or duplicate daily mark for the same observation date.

The full repository suite passes 29 tests, including synthetic causal sizing,
missing-history cash behavior, cost reservation, missing-exit refusal,
append-only mutation rejection, terminal uniqueness, and hash-chain checks.
The added reference-data cases reject episode-shaped tables and terminal actions
without valuation while accepting a complete, authoritative synthetic row.

## Limitations and robustness boundaries

- The audited ticker count is not a count of eligible common stocks; it is a
  count of raw ticker strings across all provided US market rows.
- Exact agreement with SPY establishes a session calendar only for the current
  snapshot. Each future delivery still needs a content hash and arrival record.
- A filing date is necessary but not sufficient for point-in-time fundamentals;
  amendments, restatements, vendor revisions, and ticker/CIK history remain
  unresolved.
- The current prospective ledger is empty by design. Synthetic tests verify
  accounting invariants, not expected return, drawdown reduction, or capacity.
- The original earliest date is a lower bound, not an obligation. Because the
  data gate is still closed, the first valid observation must be a later complete
  month-end after all prerequisites pass; missed months will not be backfilled.

## Recommended next steps

1. Acquire or construct a dated security master keyed by permanent security ID,
   with security type, primary exchange, listing interval, ticker-effective
   interval, and explicit inclusion flags.
2. Add a corporate-action table containing delisting returns, merger cash/stock
   consideration, liquidations, symbol changes, and effective/availability time.
3. Save the provider's adjustment specification beside the data and test split,
   dividend, and merger examples against raw-to-adjusted transformations.
4. Change data ingestion to write an immutable receipt before research use:
   source URI or vendor ID, retrieval start/end, first-available timestamp,
   byte size, SHA-256, row/date bounds, schema version, and validation outcome.
5. After all six gates pass, admit the next complete month-end signal to the
   empty prospective ledger. Do not backfill 2026-09-30 if readiness is achieved
   later.

Use the aggregation episode endings as an exception/reconciliation queue after
an authoritative source arrives, not as inferred delistings. Use the CIK bridge
only as supporting issuer evidence because its relationship to ticker is many-
to-many.

## Further questions

- Does the upstream vendor expose a reference-security endpoint and corporate-
  actions/delisted-securities product compatible with the existing adjusted
  bars?
- Can the ingestion job capture vendor response headers or delivery-manifest
  timestamps rather than relying on filesystem metadata?
- Are statement revisions available by accession number, or should a SEC filing
  archive become the authoritative as-of source before AlphaML01?

## Reproducible evidence

- Machine audit: `artifacts/alphasearch04/data_readiness_audit.json`
- Aggregation lineage/gap audit: `artifacts/alphasearch04/aggregation_reference_audit/audit.json`
- Audited staging tables: `artifacts/alphasearch04/aggregation_reference_audit/*.parquet`
- Target contracts: `schemas/security-master.schema.json` and `schemas/corporate-actions.schema.json`
- Readiness decision: `artifacts/alphasearch04/readiness.json`
- Empty prospective ledger: `artifacts/alphasearch04/prospective_events.sqlite`
- Audit command: `python scripts/audit_alphasearch04_data.py`
- Readiness command: `python -m alpha_research.prospective_trend check-readiness`
- Ledger integrity command: `python -m alpha_research.prospective_trend verify-ledger`
