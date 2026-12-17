# Alpha Search research index

[AS08–AS20 comparison discoveries](../report_audit_review/AS08_AS20_DISCOVERIES.md) · [AS11R diagnostic](../plan_design/AS11R_PLAN.md). Investigate the gap between average pullback outcomes and the funded portfolio. Correct AS11 and AS13 opportunity measurement before interpreting it.

Updated 2026-12-17 UTC · Offline research · Last reviewed revision a9d1019

[AS11R review](../report_audit_review/AS11R_AUDIT.md) — Deprioritize AS11 and AS13. The uptrend advantage reverses on equally weighted matched dates. Preserve the question of whether signal clustering predicts broad rebounds or incremental stock returns.

[Base verification 01 review](../report_audit_review/AS_BASE_VERIFY_01_AUDIT.md) supersedes the earlier AS20 assessment. The initial earnings portfolio selected zero finite scores. Defer AS20. Keep AS19 and the AS17 all-leaders control for independent-history checks alongside AS06 equal sectors. See the [amended prior matrix](AS08_AS20_PRIORS.md).

[AS08–AS20 audit](../report_audit_review/AS08_AS20_AUDIT.md) · [Next verification on 104](../plan_design/AS_BASE_VERIFY_01.md). All thirteen IDs accounted for. Prioritize the AS19 channel and the AS17 persistent top-three comparator. Verify AS20 filing timing and unresolved claims. Keep AS06 equal sectors as a reference. Higher-order value remains untested.

## Base strategy selection for future work

SPY buy-and-hold is a mandatory benchmark. A base strategy can qualify for higher-order research while trailing SPY. Prioritize credible net profitability, drawdown, capital use, costs and stability. State the gap and a plausible mechanism for improvement. Avoid automatic rejection based on the SPY gap alone. Do not credit hypothetical improvements to the base.

The first candidate is the AS06 equal-weight portfolio of eleven sector ETFs. The AS07 pullback rule merits a separate funded feasibility review if stock settlement data permit. See the [independent review](../report_audit_review/AS06_AS07_AUDIT.md). Measure every enhancement against the unchanged base and SPY on identical dates after costs, including skipped winners and changes in exposure.

## Frozen study decisions

**Current decisions (2026-12-17)** — **AS05R: DATA_LIMITED**; **AS06: NO_ADVANCE**; **AS07: DATA_SENSITIVE**. No base strategy has passed or advanced, and no live use is authorized.

- **AS05R** — The corrected causal engine, supplied fixture audit, frozen AS05 reconciliation, independent ledger replay and five-way NAV reconciliation passed; corrected primary Stage A remains **ARCHIVE_EARLY** under carry, fixed-order zero-value stress and both diagnostics at 10 bp (ending NAV $146,053.83 carry, $80,516.62 stress; CAGR 6.58% / -3.58%). Unverified terminal claims remain: $65,537.20 unresolved ending mark (44.87% of NAV; claims-only 41.77%) and 27.80% mean unresolved exposure exceed the frozen 1% audit tolerances. See [AS05R_REPORT.md](../report_audit_review/AS05R_REPORT.md), [AS05R_CASES.csv](../report_audit_review/AS05R_CASES.csv) and [AS05R_DECISIONS.json](../report_audit_review/AS05R_DECISIONS.json).
- **AS06** — Sector rotation returned **NO_ADVANCE** at the archive-early gate: primary top-3 rotation at 10 bp ended at $156,370.40, net CAGR 7.81%, G −4.15 pp and D −3.38 pp versus SPY's $195,733.18 / 11.96% / −24.12% drawdown. Equal-weight sectors returned 11.75% net CAGR. Diagnostics were not run because the primary failed the 10 bp archive-early gate. See [AS06_REPORT.md](../report_audit_review/AS06_REPORT.md) and [AS06_SUMMARY.csv](../report_audit_review/AS06_SUMMARY.csv).
- **AS07** — The six-ranking opportunity screen returned **DATA_SENSITIVE** with no qualifying lead. M6's apparent excess over continuous SPY changed sign under missing-exit stress (+11.4 bp base versus −190.1 bp stress); M12, REV, LOWVOL, PULLBACK and LIQUID did not qualify under both exit valuations. The frozen AS05 panel's material inputs matched the manifest; its diagnostic `validation.json` sidecar checksum mismatch is logged as non-material. See [AS07_REPORT.md](../report_audit_review/AS07_REPORT.md), [AS07_SUMMARY.csv](../report_audit_review/AS07_SUMMARY.csv) and [AS07_CASES.csv](../report_audit_review/AS07_CASES.csv).

AS05 remains frozen at [AS05_REPORT.md](../report_audit_review/AS05_REPORT.md) with **ARCHIVE_EARLY**; its archive decision is confirmed on the corrected implementation only within the audit tolerances, which the unresolved claims exceed.

| Read in this order | Purpose |
|---|---|
| [AS05R_REPORT.md](../report_audit_review/AS05R_REPORT.md) | AS05R reconciliation, corrected attribution, cause table and DATA_LIMITED verdict |
| [AS05R_CASES.csv](../report_audit_review/AS05R_CASES.csv) | Compact interruption case census with all 60 frozen ending claims ranked by locked dollar-days |
| [AS05R_DECISIONS.json](../report_audit_review/AS05R_DECISIONS.json) | Machine-readable AS05R decision, validation and smallest missing evidence set |
| [AS06_REPORT.md](../report_audit_review/AS06_REPORT.md) | ETF sector rotation rejection and gross/net/SPY reconciliation |
| [AS06_SUMMARY.csv](../report_audit_review/AS06_SUMMARY.csv) | Compact AS06 account-by-cost metrics |
| [AS07_REPORT.md](../report_audit_review/AS07_REPORT.md) | Six-rule stock-ranking screen, stress sensitivity and missing-exit case study |
| [AS07_SUMMARY.csv](../report_audit_review/AS07_SUMMARY.csv) | Compact all-rule AS07 monthly excess, uncertainty and utilization metrics |
| [AS07_CASES.csv](../report_audit_review/AS07_CASES.csv) | Missing-entry/missing-exit case file by rule and interval |
| [AS05_REPORT.md](../report_audit_review/AS05_REPORT.md) | Frozen AS05 decision, first-screen evidence and verification record |
| [AS05_AUDIT.md](../report_audit_review/AS05_AUDIT.md) | Independent review that motivated AS05R |
| [AS05R_PLAN.md](../plan_design/AS05R_PLAN.md) | Reconciled settlement/identity assignment |
| [AS06_PLAN.md](../plan_design/AS06_PLAN.md) | Frozen sector-rotation assignment |
| [AS07_PLAN.md](../plan_design/AS07_PLAN.md) | Frozen stock-ranking opportunity-screen assignment |
| [AS_REVIEW_01.md](../report_audit_review/AS_REVIEW_01.md) | Historical findings, corrections and decisions |
| [Original trend report](../alphasearch03_canonical_trend_report.md) | Historical comparison only |
| [Strategy extraction](../trend_strategy_extraction_report.md) | Evidence on exposure reduction and timing |

## Filing convention

Use `plan_design` for pre-coding specifications, `report_audit_review` for completed work and independent reviews, and `others` for working references and the decision index. Keep earlier documents in place to preserve links and the original protocol. Keep large run artifacts outside Git. Record future decisions here with date, evidence link, disposition and reopening condition.

## What carries forward

| Observation | Status | What could change the decision |
|---|---|---|
| Twelve-month strength excluding the last month | AS05 primary — AS05R DATA_LIMITED (Stage A ARCHIVE_EARLY) | Documented merger/delisting consideration and continuity evidence for the 59 corrected-primary unresolved ending cases ($65,537.20; 53.37M locked dollar-days), then rerun AS05R without changing frozen rules; the 2021-01-04 to 2026-12-14 continuous top-100 implementation did not pass the funded SPY screen (carry net CAGR 8.25% vs SPY 11.96%, G −3.71 pp, D +15.02 pp; corrected primary 6.58% CAGR, G −5.38 pp, D +18.80 pp) |
| Top-3 US sector rotation | AS06 — NO_ADVANCE | A new predeclared allocation/timing design with genuinely new evidence; the frozen rotation failed the 10 bp archive-early gate (net CAGR 7.81%, G −4.15 pp) and trailed equal-weight sectors (11.75%) and SPY (11.96%) |
| Monthly stock-ranking alternatives (M6, REV, LOWVOL, PULLBACK, LIQUID) | AS07 — DATA_SENSITIVE (no qualifying lead) | Settlement-aware validation of missing exits plus a funded replay with actual position changes, settlement, utilization and drawdown; none qualified under both exit valuations, and M6's apparent base advantage flipped sign under stress |
| Short-term reversal and low volatility | Exploratory only — AS07 failed the screen | Independent portfolio evidence with verified exit treatment and turnover control beyond the return from simply reducing risk |
| Large recent gain with rough path | Possible warning sign | On a viable base, avoided losses outweigh skipped winners and replacement costs after controlling for volatility |
| Volatility scaling and monthly SPY timing | Retired implementations | New evidence of selection or timing skill at comparable exposure |
| Formula search and GPU ranking | Deferred | A defined incremental economic question and credible baseline |

The AS05 evidence is historical even for dates the old AlphaSearch03 runner never scored. Preserve the original stop decision. Version any later change to the new rules before examining additional outcomes. AS05 evidence summary (run `as05_v1_20261216` on NAS under `output/as05/`): verification passed, including independent ledger NAV reconciliation within $0.01 and raw-source rank recomputation on the first/middle/last signal dates; Stage B was not run because Stage A archived early under both unresolved-value assumptions, with unresolved merger/delisting consideration the largest uncertainty.
