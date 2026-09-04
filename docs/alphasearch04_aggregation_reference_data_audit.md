# AlphaSearch04 Aggregation Reference-Data Audit

Updated: 2026-09-03  
Decision: **reuse the partial evidence, but keep both reference-data gates closed**

## Technical summary

Aggregation contains more reusable identity evidence than the first
AlphaSearch04 audit found, but not the two authoritative datasets the protocol
requires. Its replay layer has 98,260 non-overlapping observed ticker episodes
for 40,231 ticker strings. The financial statements supply 14,478 observed
ticker-to-CIK pairs, and 157 saved TradingView prefilter files preserve exchange
and stock-type fields for 62,090 filtered candidate observations. These assets
can accelerate reconciliation and coverage testing.

They cannot form a dated security master. The episode ID is literally the
ticker plus a sequence number created after a price gap longer than 45 calendar
days. CIK identifies an SEC registrant rather than a particular listed security,
and the statement ticker arrays are not documented as effective intervals. The
TradingView files contain only already-filtered 2026 candidates and do not save
the `is_primary` or `active_symbol` values used by the query.

No inspected aggregation branch contains an authoritative corporate-action
table. The available pieces are a `split_adjusted` label in an internal
normalization manifest, 71 heuristic split-suspect price rows from an earlier
diagnostic, dated earnings snapshots, and an empty manual-event template. None
provides delisting returns, merger or liquidation consideration, successor
security links, or authoritative availability time. AlphaSearch04 therefore
remains `blocked_data_prerequisites` and must not backfill a prospective signal.

## The useful inventory is substantial but structurally incomplete

| Asset | Observed scale | What it can safely do | Why it cannot pass the gate | Severity |
|---|---:|---|---|---:|
| Price-gap security episodes | 98,260 rows; 40,231 tickers | Prevent rolling features crossing long ticker-data gaps | No permanent ID, type, exchange, ticker-change link, or official listing interval | Critical |
| Statement ticker/CIK observations | 14,478 pairs; 7,289 CIKs | Candidate issuer bridge and reconciliation evidence | CIK is issuer-level; 368 tickers map to multiple CIKs and 3,111 CIKs map to multiple tickers | High |
| Current sector lookup | 7,410 tickers; 5,330 ticker/CIK pairs | Descriptive sector features and coverage checks | Current classification with no effective dates or security-level identity | High |
| TradingView prefilter snapshots | 157 files; 62,090 rows; 2,224 tickers | Dated exchange/type evidence for saved candidates | Filtered subset only; June 19–September 3, 2026; query predicates are not stored as values | High |
| Earnings snapshots | 78 files; 143,221 observations | Prospective earnings context with staleness checks | Earnings are not terminal corporate actions | Medium |
| Manual-event template | 0 rows | Future human-reviewed warnings | No permanent ID or valuation fields; currently empty | High |

The counts are descriptive inventory measures, not estimates. “Critical” means
the gap can change membership or realized return enough to invalidate the
study; “High” means the source is useful only after authoritative linkage;
“Medium” means the source is valid for a different, narrower purpose.

## All four code paths ultimately reuse the same ticker-based foundation

The main scanner saves daily filtered TradingView candidates and downloads
ticker-keyed prices. The `ml` replay normalizes the Eroya adjusted price files,
joins latest reported shares by ticker and filing date, and creates ticker-local
gap episodes. This is the only branch that adds episode isolation.

`new_approach` imports that replay data. It adds a current ticker/sector lookup
using yfinance GICS and SEC SIC, and uses statement filing dates as earnings
proxies. Its own documentation explicitly warns that current sector labels are
not strictly point-in-time.

`third_approach` imports the `new_approach` candidate frame and the same
normalized ticker/OHLCV partitions. It improves exact-session future-path
labels and portfolio accounting, but adds no new security identity or
corporate-action source. Its strong path-label validation therefore does not
resolve ticker reuse or missing terminal cash flows.

This lineage matters because apparent agreement across the branches is not
independent evidence: the branches inherit the same ticker identity and price
adjustment assumptions.

## Permanent identity and terminal valuation remain the two critical failures

The security-master requirement is a dated mapping from a stable security ID to
ticker, issuer, type, primary exchange, and official listing/ticker intervals,
plus explicit inclusion decisions and availability time. An observed price
episode is evidence that a string traded in the file; it is not proof of which
security traded, why it disappeared, or whether a later reuse of the symbol is
the same instrument.

The corporate-action requirement is a dated event record linked to that stable
security ID. A terminal event must contain enough cash, stock, or return fields
to value an open holding. A disappearance from the price file, even at the end
of an episode, cannot distinguish acquisition, bankruptcy, suspension, vendor
coverage loss, ticker change, or temporary trading gap.

The audit found 84,716 episodes ending before the price dataset's terminal date
and 12,112 tickers with more than one episode. These are a high-value exception
queue for matching against an authoritative action feed; they are not 84,716
delistings. Treating them as delistings would invent outcomes and bias both the
eligible universe and the capital ledger.

## Two explicit staging tables preserve value without overstating evidence

The audit writes two Parquet tables under
`artifacts/alphasearch04/aggregation_reference_audit/`:

- `observed_security_episodes.parquet` preserves the 98,260 ticker-gap episodes,
  source hash, construction method, and explicit false flags for permanent-ID,
  authoritative-listing, and gate eligibility.
- `ticker_cik_observations.parquet` aggregates statement-observed ticker/CIK
  pairs with first/last filing dates, observation counts, ambiguity counts, and
  the same explicit non-authoritative and non-eligible flags.

The strict target contracts are saved as
`schemas/security-master.schema.json` and
`schemas/corporate-actions.schema.json`. Runtime validators additionally require
documented authoritative semantics; merely renaming provisional columns cannot
make a source pass. Synthetic tests cover a valid security row, rejection of an
episode-shaped table, and rejection of a terminal action without valuation.

## Method and robustness checks

The review traced imports and source paths through the main scanner, `ml`,
`new_approach`, and `third_approach`, then profiled the actual Parquet, CSV, and
JSON artifacts. Checks covered schema, row/key counts, uniqueness, interval
overlap, date bounds, mapping cardinality, field completeness, point-in-time
semantics, source hashes, and fitness for the AlphaSearch04 decision.

The episode IDs are unique and their intervals do not overlap within ticker.
Those checks confirm the table is internally suitable for its intended rolling-
calculation purpose. They do not validate permanent identity. The CIK bridge's
many-to-many relationships were retained rather than forced to one-to-one.
TradingView snapshot counts include only filenames matching the saved prefilter
pattern; no claim is made about the full exchange universe.

No statistical interval is appropriate for these inventory counts. The
decision uncertainty is semantic: an undiscovered authoritative source could
change readiness. The audit searched the linked aggregation/shared data used by
the four branches; it did not claim that no suitable vendor product exists
outside the inspected workspace.

## Recommended construction path

1. Acquire one authoritative, versioned security-level source with stable IDs,
   historical ticker/exchange/type/listing intervals, and delivery timestamps.
   Use the saved contract as the landing schema.
2. Acquire the matching corporate-action/delisted-security feed. Require
   delisting returns or explicit cash/stock/liquidation consideration and
   successor-security links, not only action labels.
3. Use the observed episode endings as reconciliation tests: every terminal or
   interrupted episode should resolve to an action, a symbol/listing transition,
   a documented suspension, or an explicit vendor-data exception.
4. Use the ticker/CIK staging table only as supporting issuer evidence. Never
   collapse a many-to-many mapping without security-level proof.
5. Begin daily full-universe reference snapshots going forward. Save the actual
   `is_primary` and `active_symbol` values, query version, retrieval timestamp,
   response hash, and raw response—not just passing candidates.
6. Re-run both strict validators and the AlphaSearch04 readiness command. Admit
   only the first complete month-end after all gates pass; do not reconstruct
   missed prospective months.

## Further questions

- Does the Eroya vendor offer companion symbol/reference and corporate-action
  products keyed to the adjusted-bar identifiers?
- Can the data license provide historical delisted-security returns and merger
  terms, or will a second authoritative source be required?
- What stable security identifier is available across share classes and
  ticker changes: vendor ID, FIGI, CUSIP history, or another security-level key?
- Can future TradingView collection archive a full unfiltered US stock universe
  response with source arrival time, not only scanner candidates?

Machine-readable evidence:
`artifacts/alphasearch04/aggregation_reference_audit/audit.json`.
