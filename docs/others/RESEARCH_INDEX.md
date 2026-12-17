# Alpha Search research index

Updated 2026-12-16 · Offline research · Last reviewed revision bf19f8c

**Next assignment** — [AS05R settlement and identity audit](../plan_design/AS05R_PLAN.md). The [independent review](../report_audit_review/AS05_AUDIT.md) found that both valuation policies reserve slots indefinitely. Resolve that shared limitation before testing another portfolio on this engine.

**Current decision** — AS05 was executed on 2026-12-16 and returned **ARCHIVE_EARLY** under both unresolved-value assumptions (frozen Stage A early-rejection rule). No base strategy has passed. The AS05 result is recorded in [AS05_REPORT.md](../report_audit_review/AS05_REPORT.md); reopen only with a predeclared change to the rules and new evidence.

| Read in this order | Purpose |
|---|---|
| [AS05_REPORT.md](../report_audit_review/AS05_REPORT.md) | Executed AS05 decision, first-screen evidence and verification record |
| [AS_REVIEW_01.md](../report_audit_review/AS_REVIEW_01.md) | Historical findings, corrections and decisions |
| [AS05_PLAN.md](../plan_design/AS05_PLAN.md) | Frozen implementation and run instructions for 104 |
| [Original trend report](../alphasearch03_canonical_trend_report.md) | Historical comparison only |
| [Strategy extraction](../trend_strategy_extraction_report.md) | Evidence on exposure reduction and timing |

## Filing convention

Use `plan_design` for pre-coding specifications, `report_audit_review` for completed work and independent reviews, and `others` for working references and the decision index. Keep earlier documents in place to preserve links and the original protocol. Keep large run artifacts outside Git. Record future decisions here with date, evidence link, disposition and reopening condition.

## What carries forward

| Observation | Status | What could change the decision |
|---|---|---|
| Twelve-month strength excluding the last month | AS05 primary — ARCHIVE_EARLY | A new predeclared design with genuinely new evidence; the 2021-01-04 to 2026-12-14 continuous top-100 implementation did not pass the funded SPY screen (carry net CAGR 8.25% vs SPY 11.96%, G −3.71 pp, D +15.02 pp; zero-recovery −1.93% CAGR) |
| Short-term reversal and low volatility | Exploratory only | Independent portfolio evidence beyond the return from simply reducing risk |
| Large recent gain with rough path | Possible warning sign | On a viable base, avoided losses outweigh skipped winners and replacement costs after controlling for volatility |
| Volatility scaling and monthly SPY timing | Retired implementations | New evidence of selection or timing skill at comparable exposure |
| Formula search and GPU ranking | Deferred | A defined incremental economic question and credible baseline |

The AS05 evidence is historical even for dates the old AlphaSearch03 runner never scored. Preserve the original stop decision. Version any later change to the new rules before examining additional outcomes. AS05 evidence summary (run `as05_v1_20261216` on NAS under `output/as05/`): verification passed, including independent ledger NAV reconciliation within $0.01 and raw-source rank recomputation on the first/middle/last signal dates; Stage B was not run because Stage A archived early under both unresolved-value assumptions, with unresolved merger/delisting consideration the largest uncertainty.
