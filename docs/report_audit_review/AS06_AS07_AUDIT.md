# AS06 and AS07 | Base strategy potential and frozen results

Reviewed revision 9f8e189 on December 16, 2026, Toronto time. AS05 and AS05R are unchanged since 16da619. All ten available compact files covered by the AS05R, AS06 and AS07 checksum manifests matched after normalizing line endings. This review uses the exports and source code. The full NAS histories were not replayed.

## AS07 — One missing exit reverses the conclusion for M6

The [case export](AS07_CASES.csv) records a $1,000 six-month momentum allocation to QMMM on September 2, 2025. The intended October 1 exit was unavailable. The [SEC suspension notice](https://www.sec.gov/enforcement-litigation/trading-suspensions/34-104113-ts) covers September 29 through October 10, including the exit. The [cohort calculation](../../experiments/as07/core.py) valued 205.979587 shares at the last $119.40 mark, carrying $24,593.96 without an exit fill.

The [summary](AS07_SUMMARY.csv) gives M6 a mean advantage of 11.418 bp per complete month over continuous SPY at 10 bp per side. The QMMM gain alone contributed (24,593.96 − 1,000) / 100,000 × 10,000 / 71 = **33.231 bp per month**. Replacing just that gain with zero profit while leaving every other mark unchanged gives **−21.813 bp**. The break-even value of this position is approximately $16,487, or $80.04 per share net of any exit costs. Neither assumption estimates eventual recovery. Neither justifies excluding QMMM retrospectively.

M6 already missed the 20 bp threshold, fell to −18.3 bp at higher costs and averaged −38.6 bp excluding 2025. Its reported positive result needs no broad zero-recovery assumption to be fragile. The other five rankings all trailed SPY in the base case. M12 beat the eligible population by 43.9 bp monthly yet trailed SPY by 4.2 bp. Relative ranking success alone would have selected an economically weak result.

The [AS07 report](AS07_REPORT.md) uses independent cohorts and full round trips. Treat the spreads as screening evidence. They cannot establish continuous funded CAGR or rule out every lower-turnover implementation. Separate complete and partial interval case counts in future reports. For example, LOWVOL has 184 missing exits overall and 181 in the 71 complete intervals used for scoring.

## AS06 — Preserve the equal-sector comparison

At 10 bp the [funded rotation](AS06_REPORT.md) earned 7.81% CAGR with −20.74% maximum drawdown. Equal sectors earned 11.75% with −19.24%, versus 11.96% and −24.12% for single-purchase SPY. Rotation also trailed equal sectors at zero costs by 3.19 percentage points annually. Sector selection reduced return and deepened drawdown relative to holding all eleven equally. Stop this rotation rule.

Equal sectors merit retention as a diversification control. Drawdown was 4.88 points shallower than SPY, but dividend-reinvested SPY earned 12.36%, widening its return advantage. This is an observed trade-off in one sample, not established outperformance.

## Base strategy potential

SPY outperformance is optional for entry into higher-order research. The original gates answered a stricter question about standalone competitiveness. Keep the historical results while assessing the following opportunities separately.

1. **Equal sectors first.** This funded account earned 11.75% net CAGR with 99.87% utilization, −19.24% drawdown and 11.63% CAGR at 25 bp. It lost 10.70% versus SPY's 17.93% in 2022, then lagged SPY in 2023–25. Investigate whether a limited adjustment to equal weights can retain diversification while reducing the lag in concentrated rallies. The observed year pattern is exploratory. Preserve the unchanged portfolio as the primary incremental comparator and report both SPY conventions.
2. **Pullback as a stock research lead.** The 10 bp screen averaged +93.0 bp per month, 17.4 bp behind SPY, with +63.5 bp under missing-exit stress. Its modest unresolved exposure and smaller worst within-month drawdown than M6 justify checking actual turnover and funded risk before considering a rough-path veto. The cohort statistic cannot establish long-term drawdown. Verify the prevalence of rough recent gainers in this population before assuming that veto applies.
3. **Lower priority.** Top-three rotation trailed equal sectors with a deeper drawdown. M6 depends on an unavailable exit for its positive mean spread. AS05R still lacks verified settlement evidence. These are independent reasons for caution even when beating SPY is optional.

## Frozen decisions

Keep AS05R DATA_LIMITED, AS06 NO_ADVANCE and AS07 DATA_SENSITIVE under their original gates. For the next stock screen, report the largest unresolved gain, its contribution to excess return and the break-even recovery. Separate suspensions from mergers and ticker changes. Keep the original selections and publish one-position sensitivities beside aggregate stress.
