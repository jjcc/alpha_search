# Alpha Search research index

Updated 2026-12-16 · Offline research · Last reviewed revision 1aa4a47

**Current decision** — Recheck monthly 12−1 momentum against funded SPY before spending effort on overlays. No base strategy has passed. No AS05 results exist yet.

| Read in this order | Purpose |
|---|---|
| [AS_REVIEW_01.md](../report_audit_review/AS_REVIEW_01.md) | Historical findings, corrections and decisions |
| [AS05_PLAN.md](../plan_design/AS05_PLAN.md) | Self-contained implementation and run instructions for 104 |
| [Original trend report](../alphasearch03_canonical_trend_report.md) | Historical comparison only |
| [Strategy extraction](../trend_strategy_extraction_report.md) | Evidence on exposure reduction and timing |

## Filing convention

Use `plan_design` for pre-coding specifications, `report_audit_review` for completed work and independent reviews, and `others` for working references and the decision index. Keep earlier documents in place to preserve links and the original protocol. Keep large run artifacts outside Git. Record future decisions here with date, evidence link, disposition and reopening condition.

## What carries forward

| Observation | Status | What could change the decision |
|---|---|---|
| Twelve-month strength excluding the last month | AS05 primary | Competitive multi-year net compounding with tolerable drawdown and robust accounting |
| Short-term reversal and low volatility | Exploratory only | Independent portfolio evidence beyond the return from simply reducing risk |
| Large recent gain with rough path | Possible warning sign | On a viable base, avoided losses outweigh skipped winners and replacement costs after controlling for volatility |
| Volatility scaling and monthly SPY timing | Retired implementations | New evidence of selection or timing skill at comparable exposure |
| Formula search and GPU ranking | Deferred | A defined incremental economic question and credible baseline |

The AS05 evidence is historical even for dates the old AlphaSearch03 runner never scored. Preserve the original stop decision. Version any later change to the new rules before examining additional outcomes.
