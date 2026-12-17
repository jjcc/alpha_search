# AS08–AS20 | Discoveries inside the comparisons

Source revision d327e1d. These are retrospective hypotheses from the individual reports. The [original audit](AS08_AS20_AUDIT.md) covers the primary verdicts. All figures are after 10 bp per side unless specified. Percentage-point differences use rounded published results. No new backtest was run.

## 1. AS11 | A filter can change the portfolio much more than the average signal

The [uptrend pullback](AS11_REPORT.md) earned −0.07% CAGR versus −4.86% for the same crossing without the trend condition. Mean invested exposure was close at 77.66% versus 77.06%. Gross CAGR was 7.50% versus 1.81%. Yet the reported independent five-session net means were 0.27% and 0.25%, a difference of just 2 bp. The funded account filled 5,251 of 48,303 logged signals. Capacity blocked 41,796. A one-session delay reduced CAGR to −7.24%.

**Open question.** Does the uptrend condition improve which trades get scarce slots, or did it happen to change the portfolio's timing? An annual compounded difference cannot be equated to a per-event mean. Timing, repeated compounding, missing exits and selection all matter. The 13.27% unresolved ending exposure limits the inference. This is the most useful new selection question.

## 2. AS20 | The earnings result may survive modest execution delay

[Fundamental momentum](AS20_REPORT.md) earned 10.33% versus 10.32% delayed, and 9.92% at 25 bp. Its 8.70% fixed-order zero-mark CAGR exceeded the liquid control's corresponding 7.02%. The 1.68-point stress spread is worth retaining. It does not isolate earnings information because stock coverage, sector composition and settlement exposure differ. Verify the planned filing cutoff first. Then compare same-date, same-coverage portfolios matched on size or liquidity, with matched unresolved exposure reported. Keep any unmatched comparisons descriptive.

## 3. AS17 | Buying a new leader and continuing to hold a leader are different decisions

[Entrants](AS17_REPORT.md) beat the count-matched strongest names by only 0.53 points of CAGR at approximately 40% utilization, with 1.01 points deeper drawdown. The all-leaders control used 99.83% of capital. Its 12.78% versus 5.03% cannot establish a continuing-leader premium. Decompose each date into entrants and incumbents using equal dollars per occupied slot and compare dates with both groups. Then reconcile both contributions, cash and rebalance costs to the funded result. This complements the [existing verification](../plan_design/AS_BASE_VERIFY_01.md).

## 4. AS12 and AS14 | Rank changes may be more useful for downside than return

* [AS12](AS12_REPORT.md) versus 12−1 had nearly equal tradable utilization (68.56% versus 67.47%). The CAGR difference was only +0.12 points, but drawdown was 5.45 points shallower. Under zero marks the return ordering reverses. Settlement must be resolved before treating this as risk reduction.
* [AS14](AS14_REPORT.md) earned −0.96% versus −2.13% for current leaders. Against the count-matched leaders at +0.18% the apparent advantage reverses. Compare like-sized opportunity sets before attributing value to emergence. Drawdown was still 4.37 points shallower than the count-matched control.

## 5. Negative discoveries that prevent waste

* [AS13](AS13_REPORT.md) contraction improved carry CAGR by 5.22 points versus no contraction, yet the zero-mark comparison reversed (−35.07% versus −31.73%). At 91.34% unresolved ending exposure this is a data issue before a signal discovery.
* [AS15](AS15_REPORT.md) produced −4.56% for the top acceleration tail and −4.68% for the bottom. Neither tail offers evidence for simply reversing the rank. This long-only comparison is not a test of a short portfolio.
* [AS16](AS16_REPORT.md) delaying positive-gap buys by three minutes improved CAGR by 7.42 points, still leaving −37.84%. Both long arms lost money before fees. No evidence yet that shorting would work.
* [AS18](AS18_REPORT.md) breadth reduced drawdown by 9.05 points versus SMA200 while improving CAGR only 0.06 points and using 9.60 points less capital. Match exposure before crediting the signal.
* AS08 and AS09 lack dated sectors. [AS10](AS10_REPORT.md) proximity to highs had 86.46% ending unresolved compared with 39.38% for raw annual momentum. Neither the low drawdown nor the difference between the strategies is reliable. [AS19](AS19_REPORT.md) remains the leading timing candidate subject to the scheduled spell audit.

## Reporting correction to make before using event-level results

In [batch_runner.py](../../experiments/base08_20/batch_runner.py), the AS11/13 opportunity tables multiply decimal excess returns by 100 and label them bp. Multiply by 10,000 for bp. Printed −0.2 and −1.4 correspond to approximately −20 and −140 bp given the rounded displays. Recompute from raw records for exact values. The helper also uses the split-consistent close matrix for entry and exit, treats missing exits as flat gross and total loss net, and omits dividend cash flows. Use a consistent open-to-open convention and separate missing-value assumptions before interpreting the means. This finding concerns the opportunity screen only. It does not rescale the separate funded returns.
