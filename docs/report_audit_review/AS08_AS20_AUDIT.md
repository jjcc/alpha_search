# AS08–AS20 | Review after the first batch

Revision d327e1d · Run as08_20_v2_20261217 · [Results](AS08_AS20_BATCH.md) · [Frozen estimates](../others/AS08_AS20_PRIORS.md) · [Verification assignment](../plan_design/AS_BASE_VERIFY_01.md)

**Prioritize AS19 for downside protection and the AS17 persistent top-three control for profitability.** Keep AS06 equal sectors as a simple funded alternative. AS20 is the strongest individual-stock research lead subject to a filing and settlement audit. The ranking is retrospective. Higher-order value remains untested.

## Economic comparison

January 4, 2021 to December 14, 2026. Continuous accounts at 10 bp per side. Drawdown is the worst decline from a prior peak. The last column charges 25 bp per side. It differs from the batch report's stress column, which writes unresolved positions down to zero.

| Portfolio | Net CAGR | Drawdown | 25 bp CAGR | Decision |
|---|---:|---:|---:|---|
| SPY single purchase | 11.96% | −24.12% | 11.91% | Mandatory comparison |
| SPY reinvested | 12.36% | −24.47% | — | Dividend sensitivity |
| AS06 equal sectors | 11.75% | −19.24% | 11.63% | Diversified reference |
| AS17 all three current leaders, 63 sessions | 12.78% | −18.89% | Pending | Predefined control selected for review after seeing results |
| AS17 entrants only | 5.03% | −16.32% | 3.53% | Low priority |
| AS18 breadth | 7.06% | −16.93% | 6.58% | Keep as context |
| AS19 SPY channel | 11.05% | −8.85% | 10.77% | Strongest primary |
| AS20 earnings improvement | 10.33% | −19.46% | 9.92% | Provisional only |

### Why these decisions differ from a simple ranking

* [AS19](AS19_REPORT.md) enters SPY above the previous 126 closes and exits below the previous 63 closes at the next open. It gave up 0.91 points of CAGR and reduced maximum drawdown magnitude by 15.27 points. The one-session-delayed replay earned 10.88% with an 11.25% drawdown. Its longest reported cash stretch was 333 sessions, and it made just nine state changes. The best relative year was 2022. Removing that year leaves a 39.75-point cumulative deficit to SPY. Test event dependence and comparable passive exposure before attributing protection to timing skill.
* [AS17](AS17_REPORT.md) bought only entrants and used 40.04% of capital. Its count-matched control earned 4.50%. Delayed entry reduced the primary to 2.20%. The interesting control held all three 63-session leaders, including continuing names, at 99.83% utilization. It beat SPY by 0.82 points and reinvested SPY by only about 0.42. Annual traded notional was 9.94 times mean NAV. At unchanged turnover an extra 15 bp costs roughly 1.49% of mean NAV annually before compounding. Verify directly. The 126-session equivalent earned 7.81%. Do not select an optimal window from this contrast.
* [AS18](AS18_REPORT.md) barely exceeded the matched SMA200 rule by 0.06 points of CAGR. It reduced drawdown but AS19 had a better return and shallower drawdown over these dates. Preserve the breadth series for future study.
* [AS20](AS20_REPORT.md) covered 1,380 names per month on average. Its 8.48% unresolved ending exposure and 7.57% mean exposure exceed the 1% tolerances. Zero-mark CAGR was 8.70%. The equal-coverage control carried 22.70% unresolved, so the 3.75-point return difference cannot be attributed cleanly to earnings information.

## Other primary outcomes

| IDs | Interpretation |
|---|---|
| AS08, AS09 | No admissible historical sector map. Both primary hypotheses remain open. Industry and market-only diagnostics cannot replace them. |
| AS10, AS12 | Ending unresolved exposure was 86.46% and 41.69%. AS12's 8.00% CAGR was close to the matched 12−1 control's 7.88%. Avoid reading AS10's low drawdown as protection. |
| AS11 | Gross 7.50%, net −0.07%, 25 bp −9.67%. High turnover consumed the gross gain in this replay. Unresolved exposure also limits inference. |
| AS13, AS14, AS15 | Weak observed economics. AS13 had 91.34% unresolved at the end, AS14 20.46% and AS15 35.52%. Deprioritize these implementations without rejecting the families. |
| AS16 | Continuation lost 22.17% annualized before fees and 45.26% after 10 bp. The reversal comparison also lost money. Stop this implementation. |

## Prior review

| Original economic estimate | Total | Blocked | Limited | Verified replay | Retained by batch |
|---|---:|---:|---:|---:|---:|
| High | 8 | 2 | 5 | 1 | 2 |
| Medium–high | 4 | 0 | 2 | 2 | 1 |
| Medium | 1 | 0 | 0 | 1 | 1 |

My ratings were optimistic about how readily individual-stock hypotheses could support funded tests. Only AS19 had a verified replay among eight High estimates. That is insufficient to judge economic calibration. Add data readiness as a separate prospective rating next time. Do not retroactively revise the original labels. Nine switches also limit how much higher-order modeling AS19 can support even with many daily observations.

## Verification scope and exceptions

I matched all thirteen unique IDs and both original rating columns, checked all eleven numeric primary NAVs, CAGRs and drawdowns against the individual summaries and recomputed CAGR from ending wealth using the runner's inclusive calendar-day convention. The NAS histories and ledgers were not replayed here.

1. [Batch runner](../../experiments/base08_20/batch_runner.py) rotates AS19's full state vector including warmup, then scores a funded slice. The resulting 85.8th percentile does not establish equal exposure. Reported funded states use same-day closes while orders execute next open. Recompute exposure from holdings. For AS18 the runner samples only 17 change-index lags rather than all 71 nonzero monthly lags. Neither issue by itself changes the primary NAV.
2. [SEC facts](../../experiments/base08_20/sec_facts.py) uses signal-date 16:00 Eastern. The [AS20 plan](../plan_design/AS20_PLAN.md) specifies the prior regular close. Verify the previous exchange session including early closes. Quantify any change before drawing conclusions.
3. The batch CSV omits AS16's gross and 25 bp fields. Its individual summary supplies −22.17% and −67.73%. Use the individual cost grids. For AS17 the batch control column shows equal sectors, so consult the individual rows for the persistent and count-matched controls.
