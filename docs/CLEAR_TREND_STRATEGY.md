# Clear Trend Strategy Candidate

Updated: 2026-09-04  
Status: **fully specified, but rejected as tested after the retrospective risk diagnostic**

## Strategy in one sentence

Once a month, buy the 100 liquid US common stocks with the strongest return
from roughly 12 months ago to one month ago, hold them equally, and scale the
whole basket down when its recent volatility is high.

## Current decision

The rule is clear and reproducible, but it did **not** clear the complete
strategy gates. In 2024, the 15%-volatility-scaled version returned 16.4%,
reduced maximum drawdown from -19.1% to -10.8%, and beat all 200 matched scaled
controls. However, it retained only 47.3% of the unscaled return, had slightly
lower Sharpe (1.05 versus 1.09), still had worse drawdown than SPY (-8.4%), and
retained the source's 1.083% missing-entry/exit rate. It therefore solves part
of the risk problem but is not the extracted finished strategy.

A separately frozen monthly SPY/SMA200 long/cash strategy also failed: it
reduced drawdown by 36.3% over June 2022-December 2024, but retained only 59.5%
of buy-and-hold return, had lower Sharpe, and ranked at the 50th percentile of
200 state-permutation controls. Neither overlay should be tuned on these dates.

## Exact rules

### 1. Decision date

Run the strategy after the close of the final global trading session of each
calendar month. Use only information available by that close. Rebalance at the
next global trading session's open.

### 2. Eligible stocks

A stock is eligible only when all of the following are true on the decision
date:

- Eroya identifies it as an active US common stock with a non-null share-class
  FIGI and primary exchange;
- its closing price is at least $5;
- its trailing 20-session average dollar volume is at least $10 million;
- current-session volume is greater than 300,000 shares;
- it has observations on all 252 required global sessions;
- its ticker is not SPY, QQQ, or IWM; and
- its ticker is not an unresolved ambiguous or terminal-event case.

Do not fill missing identifiers, compress missing sessions, or replace an
ineligible selected name using later information.

### 3. Trend score

For every eligible stock, calculate:

`score = close[t-21] / close[t-252] - 1`

This measures the return from approximately 12 months ago through one month
ago. The latest month is skipped to avoid mixing slow trend with short-term
reversal. Rank from highest to lowest, break ties by ticker, and select the top
100.

### 4. Risk exposure

For the selected basket, create an equal-weight daily return series over the 63
exact sessions ending at the decision close. Estimate annualized volatility as
the sample standard deviation multiplied by the square root of 252.

Set the invested fraction for the coming month to:

`exposure = min(1.0, 0.15 / annualized_volatility)`

There is no leverage and no minimum exposure. Divide the invested fraction
equally across the 100 selected stocks; keep the rest as non-interest-bearing
cash. Freeze that fraction until the next rebalance. If volatility cannot be
calculated, hold cash for the month.

Examples:

- estimated volatility 12% -> 100% invested;
- estimated volatility 20% -> 75% invested;
- estimated volatility 30% -> 50% invested.

### 5. Holding and exit

Hold until the next scheduled rebalance and trade membership and exposure
changes at that next session's open. A missing new entry remains cash. Apply
confirmed split ratios on their execution date and confirmed cash dividends on
their pay date. An unresolved disappearing holding is provisionally worth zero,
cannot be reselected, and is settled only when confirmed consideration arrives.

### 6. Costs

Charge 10 basis points per traded risky-notional side. Also calculate a
25-basis-point stress case. Costs apply to both membership changes and changes
in total exposure.

## What the evidence currently says

The underlying unscaled rank had meaningful positive evidence in the frozen
2024 validation:

- net return: 35.5%, versus 23.2% for SPY;
- mean monthly next-month rank IC: 0.0746;
- whole-date bootstrap 95% IC interval: [0.0060, 0.1448];
- return exceeded all 200 matched random-selection controls.

However, the unscaled portfolio had 32.3% annualized volatility and a -19.1%
maximum drawdown, compared with 12.6% and -8.4% for SPY. It also narrowly failed
the missing-entry/exit ceiling. Therefore the ranking signal is promising, but
the original always-fully-invested portfolio is rejected as the final strategy.

The 15% volatility overlay was the fixed proposed solution to that specific
risk problem. Its mechanics and accounting pass, but the retrospective
implementation diagnostic above failed. The sealed 2025 AlphaSearch03 stage
was not opened to retrofit a favorable answer.

## Minimum evidence for a clear conclusion

Track the fixed strategy for at least 18 monthly rebalances and 378 sessions,
including at least three signals with SPY above its 200-session average and
three at or below it. Compare it with the unscaled rank, SPY, and 200 matched
random portfolios using the same costs and scaling.

Call the strategy successful only if it remains profitable at both cost levels,
retains at least 70% of the unscaled strategy's positive return, reduces maximum
drawdown by at least 20%, has higher Sharpe than the unscaled version, is no
worse than SPY on drawdown, beats the 95th percentile of matched controls, and
does not depend on a few names or unresolved events.

## Interpretation

This remains the clearest *candidate definition* produced by the work, not a
successful final strategy. The underlying 12-minus-1 rank retains useful
predictive evidence; the tested always-invested portfolio and both simple risk
overlays do not meet the combined return, drawdown, quality, and control
standards. The next defensible equity step needs genuinely new point-in-time
features or a new evidence period, rather than another threshold chosen on the
same outcomes.
