# AS07 | Which stock rankings deserve a funded replay?

Read [parallel operating rules](PARALLEL_104.md). This is an economic screening study on the original AS05 panel. It estimates what each new monthly selection earned over its next holding interval without dragging earlier unresolved positions through subsequent years. It cannot validate a self-financing strategy. Do not use AS05R outputs or make claims about realized multi-year portfolio CAGR.

## Fixed inputs and candidates

Find the completed panel_cache marker for `output/as05/as05_v1_20261216`. Verify its manifest and read the cached sessions, monthly_candidates, assets, raw opens/closes, splits, dividends and corporate actions. Reuse the original eligible one-class-per-issuer set at each signal. Match the 12−1 top 100 to `stage_a/primary_selections.parquet` on every date before interpreting results. Log every mismatch. If material inputs are absent, report the missing paths. No shared cache rebuilds. This panel inherits historical identity and action limitations.

Rank descending on the same eligible population. Break ties by original AS05 ordering. Select 100 equal slots independently for each rule. No threshold search.

| Rule | Score at completed month-end t | Purpose |
|---|---|---|
| M12 | Existing mom_12_1 | Frozen AS05 reference |
| M6 | Existing mom_6_1 | Shorter persistence |
| REV | Negative return_21 | Recent losers |
| LOWVOL | Negative sample standard deviation of the last 63 split-consistent daily simple returns | Earlier low-risk lead |
| PULLBACK | Mean of same-date percentile ranks of mom_12_1 and negative return_21 | Long-term leaders with recent weakness |
| LIQUID | avg_dollar_volume_20d | Liquid-stock selection control |

Use the whole eligible equal-weight population as a separate reference. Compute the same rule scores without future outcomes. No smoothness, ML, sector filters or combinations beyond the fixed list. Disclose that the six comparisons share names and dates.

## Measure opportunity and uncertainty

1. Use the AS05 dates from 2021-01-04 to 2026-12-14. Each independent $100,000 cohort starts at the first regular open after a month-end signal. End at the following rebalance open, or final close for the partial interval. Keep all consecutive periods. Do not double count the boundary dividend. Apply splits and distributions to entitled shares only. Include known economic consideration once. No leverage or interest. Log partial periods, stale marks and unfilled slots.
2. Buy equal dollar slots including entry cost, exit every slot and charge both sides at 0, 10 and 25 bp. Missing entry leaves cash. For missing exit retain the last valid split-consistent mark available strictly before the intended opening exit, separately stress the remaining equity claim at zero, and preserve known cash flows. Do not call a mark a fill or filter names by future availability. Report counts, dollars, contribution to spreads, and a case file. No compounding of fictional exit proceeds. Monthly reset can overcharge retained positions, so show observed membership overlap alongside the gross and net screens.
3. Calculate paired SPY returns over each identical interval, both as a matched round trip and from the continuous AS05 single-purchase SPY account using opening boundary NAVs before any new trades, initial cash and final liquidated NAV. Reconstruct the latter from raw data if necessary. Reconcile the continuous SPY account against reported $195,733.18 at 10 bp within $0.01. Report its actual CAGR and drawdown. Use continuous SPY interval returns for decisions. Never charge it monthly in the decision comparison.
4. For each rule show arithmetic mean and median monthly net excess in bp against SPY, M12 and the population, positive-month fraction, 5th percentile, worst interval, mean filled exposure, unresolved exposure and costs. Show average daily marked utilization and worst within-cohort drawdown, clearly distinguished from portfolio drawdown. Report yearly means, 2021–23 and 2024–26 means, and complete-month results separately. For the partial last month report outcomes separately and exclude it from ranking. For all rules compute 2,000 paired six-month circular block resamples, seed 20263903, using identical date draws. Report descriptive 95% intervals and disclose selection uncertainty.

## Decision and handoff

Use complete months. First flag any signal whose apparent advantage changes sign under missing-exit stress as DATA_SENSITIVE. For each alternative require mean excess over continuous SPY ≥20 bp/month at 10 bp, positive excess in both subperiods and at 25 bp, positive mean versus M12 at 10 bp and positive excess over SPY after removing the best year by mean monthly excess. Require these under both exit valuations. For M12 omit the self-comparison. Distinguish a negative gross spread from failure driven by repeated full liquidation. Report any positive gross lead lost only to turnover as an observation.

Return at most one FUNDED_REPLAY_LEAD by highest lower-of-two-policy mean 10 bp excess among qualifiers, otherwise NONE or DATA_SENSITIVE. Include every rule in the summary, including failures. Treat even the winner as exploratory. Any funded replay waits for AS05R and must use actual position changes, settlement, utilization and drawdown. Stop here.
