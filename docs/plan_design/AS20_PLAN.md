# AS20 | Earnings and fundamental momentum

Monthly stocks · Economic prior High · Higher-order prior Very high

**Question.** Does improvement in reported earnings identify profitable stocks beyond price-only momentum?

Read the [shared protocol](AS08_AS20_PROTOCOL.md) and [ownership rules](AS08_AS20_104.md). Implement only AS20 and its specified controls. This assignment has no dependency on another new result.

## Frozen primary

Use original as-filed quarterly US GAAP net income or loss attributable to the parent (NetIncomeLoss) in USD. Score = (most recent quarterly amount minus amount four fiscal quarters earlier) / positive total assets at the earlier quarter end. Match fiscal periods and consolidated scope. Derive Q4 only from compatible annual minus first three originally reported quarters. Require distinct original 10-Q or 10-K accession, CIK link known at the date, and SEC acceptance before the prior regular close. Maximum age of latest fiscal quarter at signal is 180 days. Preserve original filings, no later restatements. Rank descending with empty slots in cash.

## Controls and interpretation

Compare with R(126) top 100 and equal-weight same-coverage universe. Audit shared/sec/edgar_submissions_20260912/ and other local SEC facts. Submissions alone establish dates only. Prior NewSub10 tested disclosure recency and found no reliable upside. Do not repeat it as an earnings proxy. Require at least 500 valid names and 50% coverage each month for a full claim. Stop at the last verified complete filing snapshot and match SPY. If facts are missing, return accession, fact and mapping coverage plus precise missing fields.

## Required extra fixture

Test an after-hours acceptance, amended filing, fiscal-year change, duplicate facts and Q4 derivation. A later revision must never change an earlier rank.

## Handoff

Run all supported checks and the cost grid. Write `docs/report_audit_review/AS20_REPORT.md` and `AS20_SUMMARY.csv` with the shared fields, including evidence status if blocked. Save replayable outputs in `output/as20/<run_id>/`. Preserve skipped decisions and one reusable finding. Stop before higher-order testing.
