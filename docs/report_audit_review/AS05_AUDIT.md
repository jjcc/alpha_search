# AS05 independent review | What did the archive decision establish?

16 December 2026 · bf19f8c · [Frozen report](AS05_REPORT.md) · [Next assignment](../plan_design/AS05R_PLAN.md)

**Keep ARCHIVE_EARLY for the frozen implementation. The economic verdict for a normally settled portfolio remains open.** The two policies agree on rejection, but both reserve capacity for securities that disappear. Neither models receipt and reinvestment of verified acquisition proceeds. Resolve this shared problem before using this engine to reject other base strategies.

## Economic evidence

From January 4, 2021 through December 14, 2026 the 10 bp carry account compounded at 8.25% versus 11.96% for SPY. Maximum drawdown was −39.14% versus −24.12%. The strategy trailed in four of five full years. In 2022 it beat SPY by 18.54 points. Frozen holdings could damp both losses and gains, so this single year cannot establish defensive skill.

* Removing costs raised the carry CAGR by 0.70 points. The gross gap remained −3.05 points. Cost reduction alone cannot rescue this replay.
* The 2024 bridge earned 14.89% versus the earlier 35.5%, a 20.61-point difference. The 82.97% membership overlap covers 30 common signal dates. It does not establish agreement in funded holdings, weights or cash. The evidence cannot apportion this difference yet.
* At the end, $72,408.62 of $160,180.35 was unresolved (45.20%). The remainder was $87,771.73 including any receivables. Mean invested exposure of 92.98% included 29.62% locked, leaving about 63.36% outside that reported category. The lock flag is refreshed at rebalance, so this subtraction only approximates freely tradable exposure.
* Sixty ending claims and a maximum age of 1,475 sessions justify investigating the entire event history. With 60 locked names at a rebalance, only 40 of 100 slots can accept tradable targets. The zero scenario still reserves slots despite writing off their value. A $71,106.06 ending NAV difference is a path-dependent sensitivity, not a settlement estimate.

## Independent checks

I inspected [data.py](../../experiments/as05/data.py), [portfolio.py](../../experiments/as05/portfolio.py) and the execution report. The reported ledger agreement confirms accounting under the supplied rules. It cannot verify the economic identity of a missing security.

| Finding | Reproduction or evidence | Scope |
|---|---|---|
| Both scenarios lose capacity | In a two-slot toy account A disappears, B stays flat and candidate C doubles. Carry finishes at $100k. With A tradable at its prior price, C enters and the account finishes at $150k. | Mechanism only. Blocked replacements can also lose money. |
| Zero recovery uses future availability | The valuation functions consult the final bar index of the full history. With identical bars through the rebalance, changing only whether A resumes later gives $25k versus $0 cash on the same day. | Confirmed causal defect in the zero scenario. Carry does not use that condition to set its price. |
| Stale split mark | The action handler doubles quantity without halving the fallback mark. A 2-for-1 split without a same-day quote produces $150k NAV on a flat $100k portfolio until prices return. | Confirmed in a fixture. Historical incidence unknown. |
| Episode continuity | The data loader partitions by ticker, snapshot continuity and identity signature. A rename, skipped snapshot or metadata change can split one economic position into disconnected asset IDs. | Plausible cause only. Trace each case before merging anything. |

The [fixtures](../../experiments/as05r/audit_fixtures.py) ran locally with NumPy and the original simulator in summary-only mode. Polars was unavailable, so its unused schema imports were stubbed. No portfolio arithmetic was replaced. The full data, NAS ledger and production test suite were not run locally. The report also documents backfilled identity snapshots with unknown availability and limited corporate-action evidence. These constrain any subsequent interpretation.

## Decision

Spend one bounded run on the common data and accounting layer. Preserve AS05 and keep Stage B and smoothness paused. The corrected comparison may improve or worsen the result. Require event evidence, a complete reconciliation and the original economic criteria before advancing.
