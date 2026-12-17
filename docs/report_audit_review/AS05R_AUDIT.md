# AS05R review | Stop strategy work and preserve the accounting fixes

16 December 2026 (Toronto) · 16da619 · Final run as05r_v1_20261217

Rechecked against the final export. Relative to baa5bc7, one case quantity changed by 0.000001 share and the frozen unresolved subtotal changed by less than one cent. The corrected account, scenario decisions and 59-case evidence queue remain unchanged. All three final compact exports passed the normalized checksum check. The merged CSV limitation below persists.

**Keep DATA_LIMITED. Deprioritize top-100 monthly 12−1 momentum.** The missing settlements prevent a definitive economic estimate. All four scenarios fail the original screen, so further work on this portfolio has low priority. Continue AS06 independently and use AS07 only as a candidate screen.

## What changed

At 10 bp the corrected carry account earned 6.58% CAGR against SPY's 11.96%, with drawdowns of −42.93% and −24.12%. Removing costs raised CAGR to 7.29%. Hypothetical payment at the last mark after 20 missed closes raised CAGR to 8.94% with −44.90% drawdown. That assumption is neither a verified settlement nor an upper bound.

Bookkeeping corrections alone had no effect on carry wealth. Verified continuity with frozen selections added $825.55. Rebuilding eligibility and ranks then reduced wealth by $14,952.08. The run applied zero verified settlements. The synthetic split defect had no observed held-position events. The causal and split fixture results in the report pass.

At 5 bp in 2024, starting fresh produced 28.75% versus SPY 25.50%, while the continuous account earned 13.69% versus 23.85%. Relative performance changed by about 13.41 percentage points. The comparison changes the starting holdings, cash and benchmark basis together. It cannot isolate the effect of settlements. Do not substitute annual restarts for funded performance.

## Independent checks on the compact export

All three local SHA-256 hashes match [the checksum manifest](AS05R_CHECKSUMS.json) after CRLF normalization. [The CSV](AS05R_CASES.csv) yields 69 frozen interruptions, 55,467 stale days, 60 frozen ending cases, 64 corrected interruptions and 59 corrected ending cases. [The decisions](AS05R_DECISIONS.json) give 52 delisting-cutoff cases worth $58,610.67 and seven identity cases worth $6,926.53. Together these explain $65,537.20, or 44.87% of ending NAV. Cash $80,511.01 plus receivables $5.61 plus these marks gives $146,053.82, within one cent of the reported NAV.

**Export limitation.** Filtering the merged CSV to row4 ending cases produces $69,496.24, exceeding the corrected account by $3,959.04. In [inventory.py](../../experiments/as05r/inventory.py), merge_classified_cases retains the first run's economic fields when subsequent runs share the same interruption. Membership is useful, but monetary values and dollar-days cannot be attributed to row4 by filtering. This does not demonstrate an error in the portfolio ledger.

## Next evidence request for 104

Export one record per run and interruption from classified_by_run before merging. Include run, case key, dated identity, quantity, mark, economic value and locked dollar-days at full precision. Reconcile the corrected 59 ending rows to $65,537.20 and $53,374,576.78 locked dollar-days. Do not rerun the strategy solely for formatting if the underlying records exist.

The [evidence queue](AS05R_EVIDENCE_QUEUE.csv) retains membership and the top 15 priorities from the decision JSON. Blank ranks are unranked. Dates identify quote gaps, not verified transaction dates. Use dated successor and settlement evidence for future funded studies. Do not infer cash from disappearance. Prioritize reusable coverage across new candidates over manual repair of this single backtest.

The [full report](AS05R_REPORT.md) contains the remote verification results. The NAS daily ledgers and source panels were unavailable for independent replay here.
