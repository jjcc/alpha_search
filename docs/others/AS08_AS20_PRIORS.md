# AS08–AS20 | Original estimates and first results

Original ratings recorded 16 December 2026, Ottawa. First review based on batch `as08_20_v2_20261217` at revision `d327e1d`. Keep the two original rating columns and rationale intact. Amend this file as new results arrive, identifying the run and explaining any change in judgment.

**AS19 was the clearest good call. AS16 was the clearest miss.** I underestimated how often trading costs, unavailable exits and limited opportunities to invest would undermine a plausible idea. I withdraw my positive AS20 assessment. Its initial portfolio selected no finite earnings scores. See the [verification review](../report_audit_review/AS_BASE_VERIFY_01_AUDIT.md) for run `base_verify_01_v1_20261217` at cd43ac8.

Economic potential means a plausible path to useful net profitability with tolerable risk. Higher-order potential means scope for pre-trade information to improve a specific entry, exit, sizing or allocation decision. These are subjective ordinal judgments, without implied probabilities or return targets. High opportunity can coexist with low data readiness. AS19's broad applicability and AS20's independent information motivated their ratings despite limited prior evidence.

## What I got right and wrong

The economic judgment applies to the tested rule. A positive judgment can reflect useful downside protection even when CAGR trails SPY. “Lean high” means the original rating looks too optimistic, with material uncertainty. All higher-order effects remain **UNTESTED**. The last column reassesses how feasible it would be to test them.

| ID | Strategy | Economic potential | Higher-order potential | Economic verdict and why | Higher-order reassessment |
|---|---|---|---|---|---|
| AS08 | Sector-relative momentum | High | Very high | **Blocked.** No dated sector map. The industry proxy cannot settle the original question. | Cannot separate sector and issuer effects reliably yet. |
| AS09 | Residual momentum | High | Very high | **Blocked.** The market-only diagnostic lost 4.56% annually, but it omitted the sector factor and had 79.77% unresolved. | Need dated sector exposures before evaluating residual reliability. |
| AS10 | 52-week high proximity | High | High | **Unclear.** Only 39.92% average tradable exposure. With 86.46% unresolved at the end, shallow drawdown may reflect frozen marks. | Check whether apparent highs coincide with pending corporate events before interpreting path shape. |
| AS11 | Short-term mean reversion within long-term uptrends | High | Very high | **Too optimistic for this rule.** Net CAGR −0.07% with −41.97% drawdown. AS11R found +15.85 bp per event for uptrends versus other declines but −7.36 bp on equally weighted common dates. Settlement remains limited. | Downgrade the trend filter. Check whether clustered declines predict broad rebounds or stock-specific excess returns. |
| AS12 | Multi-horizon trend agreement | High | Very high | **Mixed.** Only 0.12 points more CAGR than 12−1, with 5.45 points less drawdown. The return ordering reversed under zero marks. | Investigate downside protection first. Agreement has little demonstrated return advantage. |
| AS13 | Volatility contraction and expansion | Medium–high | Very high | **Unclear.** AS11R repaired the event screen. Contraction led by about 5 bp with carry marks but trailed by 47 bp with zero marks. Funded ending unresolved exposure reached 91.34%. | Defer. Missing-exit treatment dominates the apparent improvement. |
| AS14 | Relative strength emergence | High | Very high | **Lean high.** Emergence beat unrestricted leaders but trailed the count-matched control by 1.14 points. I gave too much credit to novelty. | Preserve the 4.37-point drawdown improvement as a hypothesis, conditional on comparable exposure. |
| AS15 | Momentum acceleration and deceleration | Medium–high | Very high | **Lean high.** Both tails lost about 4.6% annually. The top tail also trailed simple 21-day momentum. | A nonlinear middle remains untested. Similar tail losses alone do not establish a profitable middle. |
| AS16 | Gap continuation and reversal | Medium–high | Very high | **Wrong.** Continuation and reversal lost 22.17% and 6.90% annually even before fees. Costs compounded the damage. | Overrated as a research priority. Many events cannot compensate for such a weak base. |
| AS17 | Sector leadership transition | Medium–high | High  | **Too high for entrants.** Entrants earned 5.03%. The separate all-leaders control earned 12.78%, falling to 11.10% at 25 bp and 10.56% with delayed orders. | Continuing names supplied 50.26% of net profit. They occupied more slots, so this does not prove a holding advantage. Verify on separate history. |
| AS18 | Market breadth and participation | Medium | High  | **Modest economics confirmed.** 7.06% CAGR ranked at the 36.6th percentile over all 71 nonzero monthly shifts. | Weaker timing case than first reported. Keep breadth as a possible context variable only. |
| AS19 | Trend-based exposure management | High | Very high  | **Supported for downside protection.** 11.05% CAGR and 8.85% drawdown versus 8.17% and 16.36% for a retrospective fixed SPY/cash mix. | Evidence remains sparse. Skipping the 333-session cash spell raises drawdown to 24.12%. Five spells cannot support a complex timing model. |
| AS20 | Earnings and fundamental momentum | High | Very high  | **Original evidence invalid. Rating looks too high.** All 7,200 old slots lacked finite scores. Corrected CAGR was 4.89% versus 6.54% for equal eligible names, with 36.16% drawdown. | Defer. Unresolved ending exposure rose to 25.10%. The original delay and stress results cannot validate earnings momentum. |

## Why those estimates were made

| ID | Economic rationale and risk | Later higher-order question or opportunity |
|---|---|---|
| AS08 | Industry peers help isolate leadership. Dated membership is the main constraint. | Sector agreement and stock-specific leadership can diverge. |
| AS09 | Removing common exposures may reveal persistent stock-specific gains. Estimated betas can be unstable. | Changing betas and residual shocks offer observable reliability conditions. |
| AS10 | Distance from a sustained high captures a different path than endpoint return. Breakout crowding may hurt. | Time near the high and the approach path distinguish otherwise similar ranks. |
| AS11 | A short rebound horizon may exploit temporary selling missed by monthly AS07. Turnover could erase it. | Repeated entries allow comparison by selloff speed, gaps and market state. |
| AS12 | Agreement may reduce dependence on a single horizon. Correlated windows could add little. | Disagreement and persistence provide stock-level confidence measures. |
| AS13 | A volatility change can identify movement more readily than direction. False breakouts remain costly. | Range, volume and breakout strength vary substantially across events. |
| AS14 | Improving ranks may identify new leaders earlier. Changes can be noisy. | Transitions allow comparison of new and established leadership. |
| AS15 | Changes in trend speed may matter. Late acceleration can also precede reversal. | Path shape, recent jumps and prior speed distinguish acceleration types. |
| AS16 | Opening shocks may drift or reverse. Slippage and unobserved catalysts matter. | Gap size, early response and direction create distinct observable events. |
| AS17 | New leaders may behave differently from the static top three that failed AS06. The universe is small. | Breadth and dispersion could identify meaningful rotations, with few independent episodes. |
| AS18 | Broad participation may support a market position. Missed recoveries and membership bias matter. | Breadth disagreement and deterioration can later condition other signals. |
| AS19 | Avoiding sustained declines may preserve capital. Prior SMA200 timing sacrificed too much upside. | Entry, exit and re-entry decisions apply across portfolios, though regime changes are scarce. |
| AS20 | Changes in reported performance add information beyond prices. Filing coverage may be selective. | Price response, revision direction and prior trend may separate durable improvement from noise. |

## How well did the ratings discriminate?

| Original economic rating | Studies | Blocked | Data limited | Verified replays | Retained by original batch |
|---|---:|---:|---:|---:|---|
| High | 8 | 2 | 5 | 1 | 2 |
| Medium–high | 4 | 0 | 2 | 2 | 1 |
| Medium | 1 | 0 | 0 | 1 | 1 |

Only four studies had verified replays. Of the eight rated High, only AS19 reached that standard. The other seven cannot support a reliable hit rate. The counts describe the original batch. The subsequent verification removes AS20 from the shortlist. The original batch retained AS17 for review. I now give its entrants-only rule lower priority because a delay removed much of the return. The control's success does not count as a correct prediction for AS17.

**What I would change next time.** Rate data readiness separately before judging economic potential. Estimate the turnover budget, expected idle capital and number of distinct decisions. I rated ten of thirteen families Very high for higher-order potential, which gave little guidance on priority. AS16 had abundant signals but poor economics. AS19 had good economics but few transitions. Future ratings should distinguish these two constraints.

## Evidence and next review

[AS11R review](../report_audit_review/AS11R_AUDIT.md) · Run as11r_v1_20261217. The AS11 and AS13 judgments above incorporate the repaired opportunity calculations. The AS17–AS20 judgments incorporate base verification 01. Original ratings remain unchanged.

The [batch CSV](../report_audit_review/AS08_AS20_BATCH.csv) contains the full per-ID metrics and opportunity counts. The [audit](../report_audit_review/AS08_AS20_AUDIT.md) and [comparison discoveries](../report_audit_review/AS08_AS20_DISCOVERIES.md) explain control choices and limitations. Results cover January 4, 2021 through December 14, 2026 at 10 bp per side unless specified. SPY buy-and-hold earned 11.96% CAGR with −24.12% maximum drawdown. The [AS11R plan](../plan_design/AS11R_PLAN.md) and [base verification plan](../plan_design/AS_BASE_VERIFY_01.md) address open questions. Credit higher-order value only after a future comparison with the unchanged base, including skipped opportunities and trading costs.
