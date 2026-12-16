# AlphaSearch04: Prospective Risk-Managed Trend Plan

## Status and decision question

This protocol is frozen on 2026-09-03 after AlphaSearch03 and before any new
monthly observation. It is research-only.

### Pre-observation data-policy amendment — 2026-09-04

No prospective signal or market outcome had been registered when this
amendment was adopted. Eroya is the single prospective source for the stock
directory, inactive-symbol directory, ticker events, splits, dividends, and
new daily aggregate files. Every response/file requires an arrival timestamp,
hash, and immutable receipt.

Only active US common-stock rows with a non-null share-class FIGI are eligible.
No CIK, ticker, or price-gap episode may substitute for a permanent security
identifier. Conflicting ticker-only daily rows are excluded in full. This is a
population-integrity rule, not a new alpha feature.

Eroya's daily flat-file OHLC is raw/unadjusted. On a split execution date,
daily return is `close[t] * (split_to / split_from) / close[t-1] - 1`, and an
existing holding's shares are multiplied by the same ratio before valuation.
Cash dividends are credited on the confirmed pay date only when their record
was already available.

Eroya does not provide complete merger/liquidation consideration or a vendor
delisting return. If a held security disappears or becomes inactive without a
confirmed settlement, new entry is forbidden and its provisional value is
zero. Confirmed later cash or successor shares are appended as a new ledger
event; no optimistic value is backfilled. No promotion decision is allowed
while any terminal event remains unresolved. This conservative treatment
replaces the original requirement that explicit terminal proceeds must exist
before observation, while preserving the original falsifier against benefiting
from unresolved events.

Can a fixed volatility-scaled version of the canonical 12-minus-1 stock
momentum portfolio retain positive trend returns while materially improving
the daily marked drawdown and risk efficiency that failed AlphaSearch03?

AlphaSearch04 is not permission to tune AlphaSearch03 on exposed 2024–2026
outcomes. Those dates may be used only for implementation diagnostics. Evidence
begins at the first complete month-end strictly after this plan and the data
prerequisites below are satisfied; the earliest possible signal is 2026-09-30.

## Plain-language definitions

- **Unscaled trend baseline:** the same top-100 12-minus-1 momentum portfolio
  used in AlphaSearch03, always targeting 100% invested.
- **Volatility scaling:** estimate how much the selected portfolio fluctuated
  over the previous 63 sessions and invest only the fraction expected to target
  15% annualized volatility. The unused fraction remains cash.
- **Prospective observation:** a signal definition and decision rule fixed
  before its market outcome exists. Missing months are not backfilled later.
- **Return retention:** the risk-managed portfolio's net gain divided by the
  unscaled baseline's net gain when both gains are positive.

## Data prerequisites

The prospective clock cannot start until the dataset provides or documents:

1. point-in-time security type and listing/exchange eligibility;
2. dated ticker/inactive events plus the conservative unresolved-terminal
   workflow in the pre-observation amendment;
3. split/dividend-adjustment semantics for open and close;
4. a complete global session calendar and immutable file hashes; and
5. daily source-arrival timestamps sufficient to prove as-of availability.

Options and GEX remain excluded. No broker or order-routing data are used.

## Fixed population and signal

- At each global month-end close, require verified US common-stock status,
  close >= $5, trailing 20-session average dollar volume >= $10 million,
  current volume > 300,000 shares, and 252 exact prior global sessions.
- Exclude SPY, QQQ, and IWM from candidates. Use SPY only as the benchmark.
- Score `close[t-21] / close[t-252] - 1` and select the top 100 with ticker as
  the deterministic tie-break.
- Trade at the next global session open. An unavailable entry remains cash.
- Rebalance monthly. No formula search, parameter sweep, MCTS, or replacement
  diagnostic winner is allowed.

## Fixed portfolio arms

### Primary: 15% volatility-scaled 12-minus-1 momentum

For the newly selected 100 names, form an equal-weight historical daily-return
series over the 63 exact sessions ending at the signal close. Estimate
annualized volatility as the sample standard deviation times square root of
252. Set next-month risky exposure to:

`min(1.0, 0.15 / estimated_annualized_volatility)`

There is no leverage and no exposure floor. Freeze the exposure for the month;
the remainder stays in non-interest-bearing cash. If the estimate is missing or
non-positive, hold cash and record the exception.

### Required comparators

1. Unscaled AlphaSearch03 12-minus-1 portfolio under the same prospective data.
2. SPY buy-and-hold on identical dates.
3. Two hundred fixed-seed random top-100 selections, each passed through the
   identical volatility-scaling and cost procedure.

Comparators cannot replace the primary strategy.

## Capital, costs, and daily ledger

- Start a shadow $100,000 ledger; no real orders.
- Charge 10 bps per traded risky notional side as the base case and 25 bps per
  side as a sensitivity. Changes in both membership and target exposure trade.
- Mark holdings daily at adjusted close and cash at par with zero interest.
- Record membership turnover, exposure turnover, missing entries/exits,
  delisting/corporate-action treatment, holdings, cash, and every daily equity
  value.
- Report net return, CAGR, annualized volatility, zero-rate Sharpe, daily marked
  maximum drawdown, monthly hit rate, turnover, exposure, capacity, and SPY
  beta. Prediction IC remains separate from portfolio performance.

## Observation length and regimes

Do not evaluate promotion until both conditions hold:

1. at least 18 completed monthly rebalances and 378 trading sessions; and
2. at least three monthly signals in each of two market states, defined before
   observation as SPY above versus at-or-below its 200-session moving average.

If the regime condition is not met, continue shadow observation without
changing the rule.

## Frozen gates

Every gate must pass on the full prospective record:

1. **Integrity:** all required point-in-time fields pass; duplicate keys are
   zero; combined missing entry/exit fraction <= 0.5%; all trials have exactly
   one registered and one terminal ledger event.
2. **Prediction:** mean monthly 21-session next-open Spearman IC > 0 and the
   whole-date bootstrap 95% lower bound > 0.
3. **Profitability:** primary net return > 0 at both 10 and 25 bps per side.
4. **Risk objective:** primary maximum-drawdown magnitude is at least 20% lower
   than the unscaled baseline and no worse than SPY.
5. **Risk efficiency:** primary zero-rate Sharpe exceeds the unscaled baseline.
6. **Return retention:** if the unscaled baseline is profitable, the primary
   retains at least 70% of its net return; if the baseline is unprofitable, the
   primary must beat it and remain profitable.
7. **Null defense:** primary net return exceeds the 95th percentile of all 200
   matched volatility-scaled random controls.
8. **Concentration and capacity:** no single name contributes more than 20% of
   total profit, and modeled participation at $100,000 remains below 1% of
   trailing 20-session average dollar volume for every entry and exit.

Failure stops promotion and does not trigger threshold changes. DSR and
CSCV/PBO are not used to select this fixed primary; if any search is later
introduced, it must be a separately numbered discovery study with full
tournament provenance and controls.

## Economic mechanism and falsifiers

The alpha mechanism remains slow diffusion and underreaction. Volatility
scaling is not an added return forecast; it is a portfolio-risk mechanism that
reduces capital allocated when the selected basket's recent realized risk is
high.

The combined hypothesis is falsified if scaling fails to reduce drawdown,
destroys most positive return, merely times general equity beta, loses its IC,
fails matched controls, or depends on unresolved corporate-action records. A
quiet market period that never exercises scaling is insufficient evidence.

## Deliverables

- Immutable prospective signal and daily capital ledgers.
- Monthly as-of source manifest with file hashes and arrival timestamps.
- Primary, baseline, SPY, and matched-control artifacts under one fixed budget.
- IC, return, drawdown, regime, cost, capacity, and contribution analysis.
- A final report with an explicit pass/fail decision and no live action.
