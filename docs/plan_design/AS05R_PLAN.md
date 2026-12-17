# AS05R | Reconcile missing holdings before the next strategy

16 December 2026 · One offline assignment for machine 104 · Primary question — does the AS05 rejection survive verified security continuity and settlement?

Start from [the audit](../report_audit_review/AS05_AUDIT.md), [AS05 plan](AS05_PLAN.md) and frozen run `output/as05/as05_v1_20261216`. Preserve the old code, report, caches and ledgers. Build separate modules in `experiments/as05r/`, separate tests and a versioned config. Use one resumable offline command and immutable `output/as05r/<run_id>/` outputs. Freeze input hashes, revision, environment, event rules, exclusions and gates before viewing corrected returns. No ranking optimization, new filters, new external service calls or Stage B in this assignment.

## 1. Reproduce and inventory

1. Run `.venv/bin/python -m experiments.as05r.audit_fixtures` against the original engine with real dependencies. Preserve the observed failure signatures. Reconcile the frozen 10 bp carry and zero records to the report within one cent, including SPY, 60 ending claims and $72,408.62 carry value. Reuse saved ledgers where possible. If evidence is missing, regenerate in an isolated output with matching fingerprints or document the exact mismatch. Never overwrite AS05.
2. From daily positions, price coverage and actions, enumerate **every** interruption of a held security, including temporary gaps, resumed quotes and additional names reached on corrected paths. Group consecutive missing sessions into cases. Separate missing open, missing close, delisting cutoff and directory disappearance. Count unique assets, events, stale days, reserved slot-days, value-days, longest age, first missed exit and excluded replacement targets. Reconcile the original 55,467 stale-mark events to the log definition. Distinguish repeated observations from unique events.
3. For each case inspect raw bars on both sides, dated directories, inactive master, issuer, share class, stable IDs, ticker changes, merger and distribution evidence already available on 104. Check whether bars exist but were removed by episode boundaries, ambiguous dates or the delisting cutoff. Verify timezone and effective session. Compare 253-session eligibility around identity breaks. Do not treat a missing snapshot as proof of delisting.
4. Export a compact case CSV with old and successor IDs, old and new ticker, affected dates, quantity, last mark, economic value, event class, source reference, announcement/effective/available/payment dates, terms, correction, confidence, status and reason. Include all 60 ending cases, ranked by locked dollar-days. Report counts and dollars by cause. Never infer consideration from the last quote.

## 2. Correct only demonstrated problems

* Continue verified same-share-class renames with the correct share count, cost basis, event history and pending orders. Require unambiguous effective-dated continuity. A common issuer or similarity of prices alone is insufficient. Preserve ticker reuse boundaries. Separate evidence used to reconcile ownership from facts available for ranking.
* Apply verified cash or share consideration once on documented terms. Recognize a claim at effective conversion and release the stock slot only when the security actually ceases to be held. Receivables cannot fund trades. Credit cash when available. Transfer stock at the documented ratio and apply the original exit rule to successor positions, combining existing holdings without duplication. Preserve unsold suspended shares. Write off only with documented extinguishment in the evidence-based account.
* Remove final-bar knowledge from order sizing, NAV used to trade, and all decisions. For unknown events carry the split-adjusted last valid mark and keep capital unavailable. For a separate zero-value stress apply a haircut to the same recorded holdings at each missing close, restoring observed value at resumption. This is a valuation sensitivity on fixed orders. Report it separately from the old dynamic zero run. Never transfer the haircut to spendable cash.
* On splits adjust both shares and stale per-share marks reciprocally before valuation. Count historical affected held positions. Compute daily tradability from that day's evidence separately from slot reservations. Distinguish cash, receivables, tradable equities, suspended equities and unresolved claims. Reconcile their sum to NAV each day.
* Run the supplied `audit(adapter, corrected=True)` with a causal adapter. Add fixtures for same-ID rename, ticker reuse, skipped snapshot, exchange change, temporary halt, cash acquisition with delayed payment, stock acquisition, bankruptcy with verified cancellation and dividend during transition. Change future data after a cutoff and assert identical earlier ranks, orders, cash and holdings. Independently replay fills and corporate actions to one cent.

## 3. Measure the economic effect

Keep AS05 dates, capital, rank, liquidity, top 100, monthly schedule, funding convention, costs and SPY unchanged. Never drop future problem names at selection. Run a cumulative attribution table at 10 bp with these rows.

1. Frozen AS05 carry.
2. Corrected valuation and bookkeeping with original selections.
3. Add verified position continuity and settlement with original selections mapped to economic IDs. Flag duplicates and document any unavoidable unmapped orders.
4. Rebuild eligibility and ranks with verified dated history. This is the corrected primary. Also run at 0, 5 and 25 bp. Reconcile SPY unchanged or isolate any discrepancy before interpretation.

Show stepwise changes in CAGR, maximum drawdown, tradable exposure, idle cash, locked value, positions, turnover, costs, skipped targets and NAV. Compare 2024 at 5 bp on the continuous path. Separately run a January 2024 fresh start with December 2023 signals and matching SPY to quantify inherited portfolio effects. No annual reset in the primary.

If any unexplained permanent gaps remain, add **diagnostics only**. After 20 consecutive missing scheduled closes, isolate the claim outside the stock slot count while keeping its cash unavailable. Separately simulate hypothetical settlement at 100% of split-adjusted last mark after the same delay with slot release. Track synthetic cash explicitly, prevent double recovery on resumption and never label these runs executable or bounds. If no terms exist, still complete the census, causal tests and diagnostics. Do not spend further agent calls guessing terms.

## 4. Decision and handoff

Apply the [AS05 Stage A rules](AS05_PLAN.md) to the corrected primary and fixed-order valuation sensitivity. A failed reconciliation is AUDIT_FAILED. If unverified terminal claims remain and either sensitivity or diagnostic changes the Stage A decision, or unresolved ending mark exceeds 1% of NAV or mean unresolved exposure exceeds 1%, return DATA_LIMITED. These 1% limits are proposed audit tolerances. Retain AS05's minimum history requirement. If residuals are within tolerance and decisions agree, report ARCHIVE_CONFIRMED or READY_FOR_STAGE_B as applicable. Neither permits live use.

Write `docs/report_audit_review/AS05R_REPORT.md` with verdict first, before/after economics, cause table, residual uncertainty, validation, observed runtime and exact rerun command. Commit a compact `AS05R_CASES.csv` alongside it for independent review on E:. Keep full ledgers on NAS. Export machine-readable decisions and checksums. Update the research index. Stop after this assignment. If data-limited, identify the smallest missing source or event set by affected dollar-days. If archived, preserve the verified engine for a different base strategy. If competitive, the next decision is original Stage B.
