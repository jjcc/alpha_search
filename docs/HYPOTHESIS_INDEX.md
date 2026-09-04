# Alpha Hypothesis Index

Updated: 2026-09-04

## Executive Summary

- **Continue one signal, not one finished strategy.** Canonical 12-minus-1
  momentum has the strongest evidence: positive IC, a positive whole-date
  interval, and performance above SPY and all matched controls. Its exact
  portfolio failed drawdown and execution-quality gates, so continuation means
  prospective risk management—not trading.
- **Keep two random-search effects only as research watchlist items.** Low
  volatility and the low-range/weak-winner composite showed nontrivial raw
  structure, but failed multiple-testing defenses. Multi-horizon momentum is
  also parked because choosing it after viewing 2024 would be biased.
- **Reject six implementations as tested.** The generic momentum grammar,
  short reversal, relative-volume participation, stock-level SMA200 filter,
  six-minus-1 momentum, and 126-session breakout did not establish the claimed
  edge or solve the stated portfolio problem.
- **Do not confuse untested with rejected.** RSI, market-index trend timing,
  emergence/sector relative strength, diversified futures trend, and options/GEX
  have no valid local test. Options/GEX and several point-in-time features are
  data-blocked.

## Status Definitions

- **Continue signal research:** evidence justifies a new frozen study, but not
  deployment of the tested portfolio.
- **Priority next, implementation ready / outcome untested:** the next protocol
  is frozen and its accounting guards are implemented, but it has no outcome
  evidence yet.
- **Research-only watchlist:** interesting structure exists, but proof failed or
  the result is selection-contaminated.
- **Rejected as tested:** do not rerun or promote this implementation on the
  same data. A materially new mechanism, target, or point-in-time dataset is
  required to reopen it.
- **Untested or blocked:** the project cannot yet make a positive or negative
  empirical claim.

## Valuable Directions to Continue or Preserve

| ID | Hypothesis | Status | Evidence | Permissible next action |
|---|---|---|---|---|
| HYP-001 | Canonical 12-minus-1 cross-sectional stock momentum | Continue signal research | Mean 21-session IC 0.0746 with whole-date 95% interval [0.0060, 0.1448]; net return 35.5% versus SPY 23.2%; exceeded all 200 matched random controls. | Keep the rank fixed and continue only through the prospective AlphaSearch04 risk-managed shadow study. Do not trade or reopen AlphaSearch03's 2025 stage. |
| HYP-002 | 15% volatility-scaled 12-minus-1 momentum | Priority next, implementation ready / outcome untested | The plan directly targets AlphaSearch03's excessive 32.3% annualized volatility while preserving the successful rank signal. | Satisfy the five data prerequisites, then start the immutable prospective shadow ledger at a future complete month-end. Require at least 18 rebalances. |
| HYP-003 | Low-volatility / lower-short-term-risk ranking | Research-only watchlist | Best mean 5-session IC 0.03308 and gross decile spread 0.553%; the effect was repeatedly rediscovered across economically equivalent formulas. | Do not reuse the same tournament. Revisit only as a single fixed hypothesis with genuinely new data plus point-in-time sector, size, beta, price, liquidity, and cost controls. |
| HYP-004 | Low range plus weak recent winner composite | Research-only watchlist | Mean 5-session IC 0.02817; gross spread 0.536%; HAC 95% interval [0.234%, 0.838%], the strongest DSR among tournament representatives at 0.0812. | Secondary watchlist only. A future test must freeze the two legs separately, use new observations, and determine whether the effect is risk avoidance rather than alpha. |
| HYP-005 | Fixed multi-horizon momentum rank | Research-only watchlist | 2024 net return 25.9%, maximum drawdown -15.4%, and zero-rate Sharpe 0.98. | Park it. It may become a separately motivated prospective hypothesis, but it cannot replace the primary or be tuned on exposed 2024–2026 outcomes. |

## Already Tried and Rejected as Tested

| ID | Hypothesis | Status | Evidence | Permissible next action |
|---|---|---|---|---|
| HYP-006 | Generic medium-horizon momentum formula search | Rejected as tested | Mean formula IC was -0.0070; the 0.0331 best result was actually the low-volatility family rather than an independent momentum expression. | Do not rerun this grammar, seed, budget, or date range. Canonical 12-minus-1 momentum is tracked separately under HYP-001. |
| HYP-007 | Short-horizon price reversal | Rejected as tested | Family mean formula IC was -0.0155. The representative had IC 0.02008 and gross spread 0.343%. | Reject the current formulation. Retry only with a new event/liquidity mechanism, explicit costs, and genuinely new point-in-time data. |
| HYP-008 | Relative-volume / price-volume participation | Rejected as tested | Family mean formula IC was -0.0033; best mean IC was 0.0191. The retained expression algebraically reduced to negative one-day return and contained no volume term. | Do not claim a relative-volume edge. Any retry must require a surviving volume term after symbolic simplification and must be a new numbered study. |
| HYP-009 | 12-minus-1 momentum restricted above each stock's SMA200 | Rejected as tested | 2024 net return 32.9%, maximum drawdown -19.0%, and Sharpe 1.06. | Reject this exact SMA200 eligibility filter as the risk solution. Do not tune the moving-average window on 2024. |
| HYP-010 | Six-minus-1 momentum | Rejected as tested | 2024 net return 16.9%, maximum drawdown -18.6%, and Sharpe 0.67. | Reject as the preferred horizon. Do not tune intermediate lookbacks on the exposed year. |
| HYP-011 | 126-session breakout rank | Rejected as tested | 2024 net return 11.5%, maximum drawdown -7.8%, and Sharpe 0.92. | Reject as a return alpha. Preserve only as evidence that a separately frozen defensive-breakout objective may be different from an alpha objective. |

These are not claims that the true population effect is mathematically zero.
They mean the tested implementation supplied no decision-grade edge or failed
the problem it was supposed to solve. Repeating the same dates, grammar,
lookbacks, or thresholds would be outcome-driven research.

## Untested or Data-Blocked Backlog

| ID | Hypothesis | Status | Evidence | Permissible next action |
|---|---|---|---|---|
| HYP-012 | Standalone market-index SMA200 long/cash timing | Untested or blocked | None in AlphaSearch01–04. | Optional future fixed study with next-open timing, SPY buy-and-hold comparison, cash return assumption, costs, and a genuinely unexposed evaluation period. |
| HYP-013 | Standalone RSI strategy | Untested or blocked | None. | Low priority. Require a specific economic mechanism, fixed RSI definition, holding horizon, costs, and new proof period before testing. |
| HYP-014 | Emergence and sector-relative-strength namespaces | Untested or blocked | None from a valid tournament in this repository. | Potentially valuable only after feature semantics and as-of data are frozen. Keep separate from canonical price momentum. |
| HYP-015 | Diversified futures / macro time-series trend | Untested or blocked | No local result. | High conceptual value but a different data project. Do not infer its validity from the stock-only results. |
| HYP-016 | Options and GEX alpha | Untested or blocked | None in this repository. | Remain blocked until timestamp-complete, point-in-time option and GEX coverage passes a source-quality audit. |

## Recommended Research Order

1. **Unblock AlphaSearch04 data quality.** Add point-in-time security type,
   listing history, delisting/cash-merger returns, adjustment semantics, and
   source-arrival timestamps.
2. **Run prospective volatility-scaled momentum.** Preserve the unscaled
   12-minus-1 portfolio and SPY as comparators; wait for at least 18 completed
   monthly rebalances and both predeclared market states.
3. **Only then consider one secondary fixed hypothesis.** The low-range/
   weak-winner composite has the best statistical evidence among the rejected
   random-search representatives, but it needs a fresh sample and leg-by-leg
   falsification.
4. **Do not spend the next budget on more formula breadth.** The current broad
   grammar produced many redundant low-volatility transforms and more
   sign-positive formulas under null controls than under real data.

## Full Audit Detail

Each record below preserves what was tested, why it is or is not valuable, and
what is allowed next.

### HYP-001 — Canonical 12-minus-1 cross-sectional stock momentum

- **Family / study:** Trend / relative strength / AlphaSearch03
- **Status:** Continue signal research
- **Tested:** Month-end top-100 rank using months 2–12, next-session-open execution, equal weight, 5 bps per side, calendar-2024 validation.
- **Evidence:** Mean 21-session IC 0.0746 with whole-date 95% interval [0.0060, 0.1448]; net return 35.5% versus SPY 23.2%; exceeded all 200 matched random controls.
- **Why not promoted:** The exact portfolio failed readiness: maximum drawdown was -19.1% versus SPY -8.4%, and missing entry/exit slots were 1.083% versus the 1% ceiling.
- **Next allowed action:** Keep the rank fixed and continue only through the prospective AlphaSearch04 risk-managed shadow study. Do not trade or reopen AlphaSearch03's 2025 stage.
- **Evidence source:** `docs/alphasearch03_canonical_trend_report.md`

### HYP-002 — 15% volatility-scaled 12-minus-1 momentum

- **Family / study:** Risk-managed trend / AlphaSearch04
- **Status:** Priority next, implementation ready / outcome untested
- **Tested:** The strict 63-return basket volatility calculation, cost-reserving no-leverage rebalance, missing-entry cash handling, missing-exit refusal, readiness guard, and append-only hash-chained signal/capital ledger pass synthetic tests. No prospective market outcome exists and the real ledger contains zero events.
- **Evidence:** The plan directly targets AlphaSearch03's excessive 32.3% annualized volatility while preserving the successful rank signal.
- **Why not promoted:** The 18.6-million-row audit passes only the session-calendar prerequisite. It remains blocked by missing point-in-time security type, listing history, delisting/cash-merger returns, adjustment semantics, and source-arrival timestamps; the newest price row is 2026-07-22.
- **Next allowed action:** Satisfy the five data prerequisites, then start the immutable prospective shadow ledger at a future complete month-end. Require at least 18 rebalances.
- **Evidence source:** `docs/alphasearch04_prospective_risk_managed_trend_plan.md`

### HYP-003 — Low-volatility / lower-short-term-risk ranking

- **Family / study:** Low volatility / AlphaSearch01–02
- **Status:** Research-only watchlist
- **Tested:** Random grammar formulas led by negative 20-session realized volatility and monotonic rank/z-score equivalents on 2022–2024 development data.
- **Evidence:** Best mean 5-session IC 0.03308 and gross decile spread 0.553%; the effect was repeatedly rediscovered across economically equivalent formulas.
- **Why not promoted:** DSR probability was 0.0091, the HAC interval barely crossed zero, the tournament PBO was 0.2429, and the real tournament produced fewer sign-positive candidates than both null searches.
- **Next allowed action:** Do not reuse the same tournament. Revisit only as a single fixed hypothesis with genuinely new data plus point-in-time sector, size, beta, price, liquidity, and cost controls.
- **Evidence source:** `docs/alphasearch02_proof_report.md`

### HYP-004 — Low range plus weak recent winner composite

- **Family / study:** Volatility / range state / AlphaSearch02
- **Status:** Research-only watchlist
- **Tested:** Fixed representative: negative intraday range minus the larger of 20-session and 5-session return.
- **Evidence:** Mean 5-session IC 0.02817; gross spread 0.536%; HAC 95% interval [0.234%, 0.838%], the strongest DSR among tournament representatives at 0.0812.
- **Why not promoted:** DSR remained far below 0.95 and the full tournament failed PBO and negative-control yield gates. No costed portfolio was permitted.
- **Next allowed action:** Secondary watchlist only. A future test must freeze the two legs separately, use new observations, and determine whether the effect is risk avoidance rather than alpha.
- **Evidence source:** `docs/alphasearch02_proof_report.md`

### HYP-005 — Fixed multi-horizon momentum rank

- **Family / study:** Trend / relative strength / AlphaSearch03 diagnostic
- **Status:** Research-only watchlist
- **Tested:** Average ranks of 21-, 63-, 126-session and 12-minus-1 returns; top 100, monthly next-open portfolio.
- **Evidence:** 2024 net return 25.9%, maximum drawdown -15.4%, and zero-rate Sharpe 0.98.
- **Why not promoted:** It underperformed the frozen primary and had worse drawdown than SPY. It was a diagnostic arm; selecting it after seeing 2024 would be outcome-driven.
- **Next allowed action:** Park it. It may become a separately motivated prospective hypothesis, but it cannot replace the primary or be tuned on exposed 2024–2026 outcomes.
- **Evidence source:** `docs/alphasearch03_canonical_trend_report.md`

### HYP-006 — Generic medium-horizon momentum formula search

- **Family / study:** Momentum grammar / AlphaSearch01–02
- **Status:** Rejected as tested
- **Tested:** 106 completed five-session formulas drawn from 5-, 20-, 60-, and 126-session returns, moving transforms, and volatility.
- **Evidence:** Mean formula IC was -0.0070; the 0.0331 best result was actually the low-volatility family rather than an independent momentum expression.
- **Why not promoted:** The proof tournament failed negative-control yield, DSR, and PBO gates.
- **Next allowed action:** Do not rerun this grammar, seed, budget, or date range. Canonical 12-minus-1 momentum is tracked separately under HYP-001.
- **Evidence source:** `docs/alphasearch01_daily_price_volume_report.md`

### HYP-007 — Short-horizon price reversal

- **Family / study:** Reversal / AlphaSearch01–02
- **Status:** Rejected as tested
- **Tested:** 102 completed formulas around 1- and 5-session returns, range, and volatility; representative was negative 1-session minus 5-session return.
- **Evidence:** Family mean formula IC was -0.0155. The representative had IC 0.02008 and gross spread 0.343%.
- **Why not promoted:** Representative DSR was only 0.0076; no costed portfolio was justified, and turnover would likely be high.
- **Next allowed action:** Reject the current formulation. Retry only with a new event/liquidity mechanism, explicit costs, and genuinely new point-in-time data.
- **Evidence source:** `docs/alphasearch02_proof_report.md`

### HYP-008 — Relative-volume / price-volume participation

- **Family / study:** Participation / AlphaSearch01–02
- **Status:** Rejected as tested
- **Tested:** 96 completed formulas combining relative volume, volume change, and short returns.
- **Evidence:** Family mean formula IC was -0.0033; best mean IC was 0.0191. The retained expression algebraically reduced to negative one-day return and contained no volume term.
- **Why not promoted:** The AST itself falsified the information-arrival mechanism; representative DSR was 0.0014.
- **Next allowed action:** Do not claim a relative-volume edge. Any retry must require a surviving volume term after symbolic simplification and must be a new numbered study.
- **Evidence source:** `docs/alphasearch02_proof_report.md`

### HYP-009 — 12-minus-1 momentum restricted above each stock's SMA200

- **Family / study:** Trend filter / AlphaSearch03 diagnostic
- **Status:** Rejected as tested
- **Tested:** The primary rank applied only to names whose close exceeded their own 200-session average.
- **Evidence:** 2024 net return 32.9%, maximum drawdown -19.0%, and Sharpe 1.06.
- **Why not promoted:** It did not materially improve the primary drawdown (-19.1%) and slightly reduced return and Sharpe.
- **Next allowed action:** Reject this exact SMA200 eligibility filter as the risk solution. Do not tune the moving-average window on 2024.
- **Evidence source:** `docs/alphasearch03_canonical_trend_report.md`

### HYP-010 — Six-minus-1 momentum

- **Family / study:** Trend / relative strength / AlphaSearch03 diagnostic
- **Status:** Rejected as tested
- **Tested:** Rank from approximately six months ago to one month ago; top 100 monthly portfolio.
- **Evidence:** 2024 net return 16.9%, maximum drawdown -18.6%, and Sharpe 0.67.
- **Why not promoted:** It underperformed SPY's 23.2% with more than twice SPY's drawdown.
- **Next allowed action:** Reject as the preferred horizon. Do not tune intermediate lookbacks on the exposed year.
- **Evidence source:** `docs/alphasearch03_canonical_trend_report.md`

### HYP-011 — 126-session breakout rank

- **Family / study:** Breakout / AlphaSearch03 diagnostic
- **Status:** Rejected as tested
- **Tested:** Rank close relative to the prior 126-session high; top 100 monthly portfolio.
- **Evidence:** 2024 net return 11.5%, maximum drawdown -7.8%, and Sharpe 0.92.
- **Why not promoted:** It underperformed SPY by 11.7 percentage points. Its lower drawdown is descriptive but cannot be selected after observing the outcome.
- **Next allowed action:** Reject as a return alpha. Preserve only as evidence that a separately frozen defensive-breakout objective may be different from an alpha objective.
- **Evidence source:** `docs/alphasearch03_canonical_trend_report.md`

### HYP-012 — Standalone market-index SMA200 long/cash timing

- **Family / study:** Time-series trend / Backlog
- **Status:** Untested or blocked
- **Tested:** Not tested as a standalone strategy in this repository. A stock-level SMA eligibility filter is not the same hypothesis.
- **Evidence:** None in AlphaSearch01–04.
- **Why not promoted:** No valid local conclusion exists.
- **Next allowed action:** Optional future fixed study with next-open timing, SPY buy-and-hold comparison, cash return assumption, costs, and a genuinely unexposed evaluation period.
- **Evidence source:** `docs/alphasearch03_canonical_trend_plan.md`

### HYP-013 — Standalone RSI strategy

- **Family / study:** Oscillator / reversal / Backlog
- **Status:** Untested or blocked
- **Tested:** No RSI feature or strategy was evaluated in AlphaSearch01–04.
- **Evidence:** None.
- **Why not promoted:** The existing short-reversal grammar does not establish an RSI conclusion.
- **Next allowed action:** Low priority. Require a specific economic mechanism, fixed RSI definition, holding horizon, costs, and new proof period before testing.
- **Evidence source:** `docs/ARCHITECTURE.md`

### HYP-014 — Emergence and sector-relative-strength namespaces

- **Family / study:** Relative strength / emergence / Backlog
- **Status:** Untested or blocked
- **Tested:** Namespaces exist in the formula architecture, but AlphaSearch01's real adapter did not provide emergence or sector-relative-strength inputs.
- **Evidence:** None from a valid tournament in this repository.
- **Why not promoted:** A namespace is not evidence; point-in-time sector membership and an emergence definition are missing.
- **Next allowed action:** Potentially valuable only after feature semantics and as-of data are frozen. Keep separate from canonical price momentum.
- **Evidence source:** `docs/ARCHITECTURE.md`

### HYP-015 — Diversified futures / macro time-series trend

- **Family / study:** Time-series trend / Backlog
- **Status:** Untested or blocked
- **Tested:** Not tested; the repository contains US-listed daily ticker history rather than a continuous futures and FX panel.
- **Evidence:** No local result.
- **Why not promoted:** Required futures rolls, contract histories, collateral returns, and cross-asset execution data are absent.
- **Next allowed action:** High conceptual value but a different data project. Do not infer its validity from the stock-only results.
- **Evidence source:** `session_0903.md`

### HYP-016 — Options and GEX alpha

- **Family / study:** Derivatives / Backlog
- **Status:** Untested or blocked
- **Tested:** Explicitly excluded from all valid AlphaSearch studies.
- **Evidence:** None in this repository.
- **Why not promoted:** Historical options/GEX coverage is incomplete.
- **Next allowed action:** Remain blocked until timestamp-complete, point-in-time option and GEX coverage passes a source-quality audit.
- **Evidence source:** `docs/ARCHITECTURE.md`

## Governance Rule

This index records decision status, not marketing labels. A failed gate cannot
be overridden by a good return, and an untested namespace cannot be described
as an edge. Any reopened item needs a new numbered plan, a frozen mechanism and
falsifiers, a non-overlapping evidence period or genuinely new point-in-time
information, matched controls where search is involved, and a capital-ledger
test before deployment discussion. No live trading is authorized.
