# AlphaStrategy02: Standalone SPY 200-Session Trend Plan

Frozen: 2026-09-04 before evaluation  
Status: retrospective fixed-rule study; 2025 remains sealed

## Decision question

Can a simple market-level trend rule produce a profitable, lower-drawdown
strategy without the identity, delisting, and cross-sectional execution issues
that affect individual-stock portfolios?

This is a separate hypothesis from filtering individual stocks by their own
moving averages. It is also separate from AlphaStrategy01's volatility scaling.

## Exact strategy

At each global month-end close, compare SPY's close with its trailing
200-session simple moving average. If close is strictly above the average, hold
SPY for the next month. Otherwise hold non-interest-bearing cash. Execute any
change at the following global session's open. Do not trade within the month.

Charge 10 basis points per traded side and repeat at 25 basis points. Compare
with SPY buy-and-hold over exactly the same first-entry and final-exit dates.

## Data and timing

Use only the saved exact-session SPY history already admitted to AlphaSearch03,
ending December 31, 2024. The strategy begins only after 200 historical sessions
exist. Do not read the conditional 2025 AlphaSearch03 stage.

## Negative controls

Create 200 fixed-seed controls by permuting the observed monthly long/cash
states across the same signal dates. Each control preserves the number of long
and cash months, uses the identical next-open schedule, and pays identical
costs. The primary rule is fixed before any result.

## Diagnostic gates

The rule is a coherent candidate only if:

1. return is positive at both 10 and 25 bps per side;
2. it retains at least 70% of buy-and-hold return when buy-and-hold is positive;
3. maximum-drawdown magnitude is at least 20% lower than buy-and-hold;
4. Sharpe is higher than buy-and-hold;
5. return exceeds the 95th percentile of the 200 permuted-state controls; and
6. at least three signals occur in both the long and cash states.

Failure does not authorize tuning the moving-average length, signal frequency,
or cost assumption. Passing remains descriptive because related market-trend
results from these dates have been inspected elsewhere.

## Deliverables

- Primary, stress, buy-and-hold, and control paths.
- Monthly signal ledger and calendar-year metrics.
- Machine-readable all-gates decision.
- Integration into the combined strategy-extraction report.
