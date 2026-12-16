# AlphaSearch04 Data Readiness and Implementation Report

Updated: 2026-09-04
Decision: **infrastructure ready; wait for the first complete future signal**

## Technical summary

AlphaSearch04's source infrastructure is now ready for prospective use under a
pre-observation data-policy amendment. The machine decision is
`ready_wait_for_future_signal`, and the real ledger remains empty. This is not
alpha evidence and does not admit August retroactively. The earliest possible
signal remains September 30, 2026, conditional on another complete as-of
capture at that month-end.

The live Eroya capture provides 13,154 active ticker-directory rows and 23,469
inactive rows. Eligibility now requires current US common-stock status and a
non-null share-class FIGI; no ticker, CIK, or observed price gap can substitute.
An August 31 diagnostic join found 1,787 stable-ID common stocks from 1,968
otherwise eligible common stocks, comfortably above the 500-name breadth gate
but with 181 names excluded. Because the directory arrived September 4, those
counts measure implementation coverage only and cannot prove August 31
point-in-time membership.

Thirty-one freshly captured all-market files add 385,861 rows and extend prices
from July 23 through September 3. Every one of the 31 source byte counts matches,
and each has a provider publication time, retrieval time, and SHA-256 receipt.
Two ticker strings have conflicting simultaneous securities in every file;
both are excluded, leaving 385,799 unique-key rows with zero invalid prices.

The new daily files are unadjusted. Of 106 split events joined to adjacent
prices, 105 behave like unadjusted OHLC, none like adjusted OHLC, and one is
ambiguous. The implementation therefore adjusts returns and share counts only
on the split execution date. Eroya also exposes dated dividends and ticker
events. It does not expose complete merger/liquidation proceeds or a vendor
delisting return, so an unresolved held security is valued at zero pending a
confirmed settlement and blocks any promotion decision.

The checkpointed action archive is complete: 7,441 unique split events and
1,092,562 unique dividend events, with no duplicate provider event IDs or blank
tickers. Announced future actions are retained, but the ledger may use only
information available at its observation time. Historical ticker-to-FIGI links
remain explicitly non-authoritative staging evidence.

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

## All amended infrastructure prerequisites pass

| Frozen prerequisite | Status | Evidence and implication |
|---|---:|---|
| Global session calendar | Pass | The historical union calendar matches SPY; each future capture is revalidated. |
| Point-in-time security type | Pass prospectively | The dated Eroya directory supplies type; only current common stocks with share-class FIGI are admitted. |
| Listing and exchange eligibility | Pass prospectively | Active status and primary exchange are captured at decision time. No historical interval is inferred from the current snapshot. |
| Terminal-event handling | Pass under amendment | Ticker/inactive events are captured; unresolved holdings are worth zero until confirmed and prevent promotion. |
| Adjustment semantics | Pass | 105 decisive split examples identify raw OHLC; split returns and holdings use the execution-date ratio. |
| Source-arrival timestamps | Pass | Thirty-one price files plus reference/action calls have provider or request arrival times and hashes. |

The latest market row is September 3. September 30 still requires all later
September sessions plus a fresh reference/action capture; no missing month may
be backfilled.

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

The new Eroya evidence resolves the prospective use case without relabelling
those historical bridges. Repeated FIGIs across inactive ticker records are
kept as possible symbol lineage; effective dates come from ticker-event records
when needed. The original historical archive remains diagnostic-only for these
semantics.

The separate prospective security-snapshot contract admits 4,180 rows after
removing the two ambiguous ticker strings. It has zero null identifiers, zero
null exchanges, zero duplicate FIGIs, zero duplicate tickers, and zero
non-common/inactive inclusions. Its metadata explicitly marks historical
intervals as non-authoritative, so it cannot pass the stricter retrospective
security-master validator.

## Implemented safeguards preserve the frozen test

The implementation adds four boundaries needed before unattended observation:

1. A selected basket needs 64 valid positive closes and the applicable split
   multiplier for every name to produce exactly 63 causal daily returns. Any
   gap records a cash decision.
2. Exposure remains `min(1, 0.15 / annualized volatility)` with no leverage and
   no floor. Nothing was optimized on exposed outcomes.
3. Open rebalancing reserves transaction costs before final sizing. A missing
   new entry remains cash. Confirmed splits update shares; an unresolved
   terminal holding is carried at zero until confirmed settlement and blocks
   promotion.
4. Signal registration, acceptance/rejection, daily marks, and exceptions are
   immutable hash-chained events. Unique constraints prevent a second terminal
   outcome or duplicate daily mark for the same observation date.

The full repository suite passes 41 tests, including synthetic causal sizing,
missing-history cash behavior, cost reservation, missing-exit refusal,
split-neutral return/share accounting, source pagination/redaction, daily-file
normalization, append-only mutation rejection, terminal uniqueness, and
hash-chain checks.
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
- The September 4 directory cannot establish August 31 membership. The 1,787-
  name eligible count is a coverage diagnostic, not a backfilled observation.
- Excluding 181 common stocks without FIGI changes the AlphaSearch03 population.
  That rule is frozen before AlphaSearch04 outcomes but may affect comparability.
- Two ambiguous ticker strings are excluded completely because ticker-only
  prices cannot identify which simultaneous security produced a row.
- Complete merger/liquidation proceeds remain unavailable. Zero pending value
  prevents optimistic bias but can temporarily understate equity; promotion is
  prohibited until every such event resolves.
- The current prospective ledger is empty by design. Synthetic tests verify
  accounting invariants, not expected return, drawdown reduction, or capacity.
- The original earliest date is a lower bound, not an obligation. September 30
  is admitted only if its own capture is complete; missed months are never
  backfilled.

## Recommended next steps

1. Schedule the free-plan prospective cadence within five requests per minute:
   month-end active/inactive directory capture, daily price manifest/file, and
   same-date split/dividend queries; query ticker events only for exceptions.
2. At September 30, rerun stable-ID coverage, duplicate/ambiguity, source-time,
   split/action, calendar, and price-quality checks before registering a signal.
3. Start the immutable shadow ledger only if the complete September capture
   passes. Otherwise record a missed month and wait for the next month-end.
4. Continue for at least 18 rebalances and both frozen SPY/SMA200 states. No
   live trading or threshold revision is authorized.

Use the aggregation episode endings as an exception/reconciliation queue after
an authoritative source arrives, not as inferred delistings. Use the CIK bridge
only as supporting issuer evidence because its relationship to ticker is many-
to-many.

## Further questions

- Can ticker-event queries resolve every future inactive-symbol transition, or
  will some remain zero-valued and promotion-blocking?
- Will the free-plan five-request-per-minute allowance remain sufficient for
  month-end directory pagination, or should the capture be spread over a
  predeclared window?
- Are statement revisions available by accession number, or should an SEC filing
  archive become the authoritative as-of source before AlphaML01?

## Reproducible evidence

- Machine audit: `artifacts/alphasearch04/data_readiness_audit.json`
- Aggregation lineage/gap audit: `artifacts/alphasearch04/aggregation_reference_audit/audit.json`
- Eroya readiness audit: `artifacts/alphasearch04/eroya_existing_source_readiness.json`
- Eroya source captures: `artifacts/alphasearch04/source_captures/eroya*`
- Audited staging tables: `artifacts/alphasearch04/aggregation_reference_audit/*.parquet`
- Target contracts: `schemas/security-master.schema.json` and `schemas/corporate-actions.schema.json`
- Readiness decision: `artifacts/alphasearch04/readiness.json`
- Empty prospective ledger: `artifacts/alphasearch04/prospective_events.sqlite`
- Audit command: `python scripts/audit_alphasearch04_data.py`
- Readiness command: `python -m alpha_research.prospective_trend check-readiness`
- Ledger integrity command: `python -m alpha_research.prospective_trend verify-ledger`
