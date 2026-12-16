# AlphaStrategy01: Retrospective Risk-Managed Trend Diagnostic

Frozen: 2026-09-04 before running this diagnostic  
Status: research-only; 2025 remains sealed

## Decision question

When the already-selected 15% volatility overlay is applied mechanically to
the fixed 12-minus-1 top-100 momentum rank, does it plausibly repair the
unscaled portfolio's excessive volatility and drawdown without destroying most
of its return?

This is an implementation diagnostic, not an independent proof. Both the rank
and the risk overlay were chosen after seeing related 2024 results. The purpose
is to decide whether the rules describe a coherent strategy worth future
testing, not to manufacture a clean holdout.

## Frozen data boundary

- Reuse only the saved AlphaSearch03 panel, selections, prices, sessions, and
  controls through December 31, 2024.
- Do not build, inspect, or evaluate AlphaSearch03's conditional 2025 stage.
- Development description covers August 2022 through December 2023; the main
  diagnostic comparison covers calendar 2024.
- Historical identifiers and corporate-action semantics retain the limitations
  documented by AlphaSearch03. Missing exits are visible and cannot be erased.

## Frozen strategy

At each month-end, retain AlphaSearch03's eligible population and select the top
100 by `close[t-21] / close[t-252] - 1`. Trade at the next global session open.
Estimate the selected basket's volatility from 63 equal-weight close-to-close
returns ending at the signal close and set exposure to
`min(1, 0.15 / annualized_volatility)`. There is no leverage or exposure floor;
unused capital remains cash. Exposure is fixed until the next rebalance.

Base cost is 10 basis points per traded risky-notional side, with a 25-basis-
point stress case. Costs apply to membership and exposure changes. A missing
new entry stays cash. Historical missing exits use the same explicit last-mark
exception convention as AlphaSearch03 so the overlay is compared on the same
imperfect source; counts and sensitivity remain visible.

## Required comparisons

1. Primary 15%-volatility-scaled momentum at 10 bps per side.
2. The same scaled strategy at 25 bps per side.
3. Unscaled top-100 momentum at the same 10-bps implementation.
4. SPY buy-and-hold over identical dates.
5. All 200 saved fixed-seed random top-100 controls, each using identical
   volatility scaling and 10-bps costs.

## Next-next robustness layer

Run automatically after the main comparison:

- daily marked maximum drawdown and drawdown reduction;
- return retention and risk-adjusted return;
- monthly exposure distribution and turnover;
- SPY-above versus SPY-at-or-below SMA200 signal states;
- base versus stress costs;
- matched-control percentile;
- missing-entry/exit rate; and
- single-name share of total positive gross contribution.

## Diagnostic gates

All gates must pass to label the strategy `coherent_candidate`; otherwise label
it `diagnostic_failure` and state exactly why:

1. 2024 net return is positive at both 10 and 25 bps per side.
2. Drawdown magnitude is reduced by at least 20% versus unscaled momentum.
3. Sharpe exceeds the unscaled strategy.
4. At least 70% of the unscaled positive net return is retained.
5. Maximum drawdown is no worse than SPY.
6. Net return exceeds the 95th percentile of the 200 matched scaled controls.
7. Combined missing entry/exit fraction is no more than 0.5%.
8. No single stock supplies more than 20% of total positive gross contribution.

Passing means the extracted rules are internally coherent enough for the
already-frozen prospective test. It does not convert exposed history into proof.
Failure does not authorize tuning the 15% target, 63-session lookback, top-100
size, or momentum horizon.

## Deliverables

- Immutable configuration and source hashes.
- Daily capital paths, monthly ledger, exposures, controls, regimes, and
  contribution artifacts.
- Machine-readable summary with every gate.
- Answer-first technical report and an updated clear-strategy decision.
