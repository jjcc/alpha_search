# Alpha Search research index

Updated 2026-12-17 · Offline research · Last reviewed revision awaiting final commit

**Current decision** — AS05R completed on 2026-12-17 with verdict **DATA_LIMITED**. The corrected causal engine, supplied fixture audit, frozen AS05 reconciliation, independent ledger replay and five-way NAV reconciliation passed; corrected primary Stage A remains **ARCHIVE_EARLY** under carry, fixed-order zero-value stress and both diagnostics at 10 bp (ending NAV $146,053.83 carry, $80,516.62 stress; CAGR 6.58% / -3.58%). Unverified terminal claims remain: $65,537.20 unresolved ending mark (44.87% of NAV; claims-only 41.77%) and 27.80% mean unresolved exposure exceed the frozen 1% audit tolerances. No live use or Stage B is authorized. See [AS05R_REPORT.md](../report_audit_review/AS05R_REPORT.md), [AS05R_CASES.csv](../report_audit_review/AS05R_CASES.csv) and [AS05R_DECISIONS.json](../report_audit_review/AS05R_DECISIONS.json).

AS05 remains frozen at [AS05_REPORT.md](../report_audit_review/AS05_REPORT.md) with **ARCHIVE_EARLY**; its archive decision is confirmed on the corrected implementation only within the audit tolerances, which the unresolved claims exceed.

| Read in this order | Purpose |
|---|---|
| [AS05R_REPORT.md](../report_audit_review/AS05R_REPORT.md) | AS05R reconciliation, corrected attribution, cause table and DATA_LIMITED verdict |
| [AS05R_CASES.csv](../report_audit_review/AS05R_CASES.csv) | Compact interruption case census with all 60 frozen ending claims ranked by locked dollar-days |
| [AS05R_DECISIONS.json](../report_audit_review/AS05R_DECISIONS.json) | Machine-readable AS05R decision, validation and smallest missing evidence set |
| [AS05_REPORT.md](../report_audit_review/AS05_REPORT.md) | Frozen AS05 decision, first-screen evidence and verification record |
| [AS05_AUDIT.md](../report_audit_review/AS05_AUDIT.md) | Independent review that motivated AS05R |
| [AS05R_PLAN.md](../plan_design/AS05R_PLAN.md) | Reconciled settlement/identity assignment |
| [AS_REVIEW_01.md](../report_audit_review/AS_REVIEW_01.md) | Historical findings, corrections and decisions |
| [Original trend report](../alphasearch03_canonical_trend_report.md) | Historical comparison only |
| [Strategy extraction](../trend_strategy_extraction_report.md) | Evidence on exposure reduction and timing |

## Filing convention

Use `plan_design` for pre-coding specifications, `report_audit_review` for completed work and independent reviews, and `others` for working references and the decision index. Keep earlier documents in place to preserve links and the original protocol. Keep large run artifacts outside Git. Record future decisions here with date, evidence link, disposition and reopening condition.

## What carries forward

| Observation | Status | What could change the decision |
|---|---|---|
| Twelve-month strength excluding the last month | AS05 primary — AS05R DATA_LIMITED (Stage A ARCHIVE_EARLY) | Documented merger/delisting consideration and continuity evidence for the 59 corrected-primary unresolved ending cases ($65,537.20; 53.37M locked dollar-days), then rerun AS05R without changing frozen rules; the 2021-01-04 to 2026-12-14 continuous top-100 implementation did not pass the funded SPY screen (carry net CAGR 8.25% vs SPY 11.96%, G −3.71 pp, D +15.02 pp; corrected primary 6.58% CAGR, G −5.38 pp, D +18.80 pp) |
| Short-term reversal and low volatility | Exploratory only | Independent portfolio evidence beyond the return from simply reducing risk |
| Large recent gain with rough path | Possible warning sign | On a viable base, avoided losses outweigh skipped winners and replacement costs after controlling for volatility |
| Volatility scaling and monthly SPY timing | Retired implementations | New evidence of selection or timing skill at comparable exposure |
| Formula search and GPU ranking | Deferred | A defined incremental economic question and credible baseline |

The AS05 evidence is historical even for dates the old AlphaSearch03 runner never scored. Preserve the original stop decision. Version any later change to the new rules before examining additional outcomes. AS05 evidence summary (run `as05_v1_20261216` on NAS under `output/as05/`): verification passed, including independent ledger NAV reconciliation within $0.01 and raw-source rank recomputation on the first/middle/last signal dates; Stage B was not run because Stage A archived early under both unresolved-value assumptions, with unresolved merger/delisting consideration the largest uncertainty.
