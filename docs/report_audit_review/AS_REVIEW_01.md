# AS Review 01 | What deserves a rerun?

16 December 2026 · Review of local revision 1aa4a47 · Historical reports and source inspection only

**Reopen the economic question behind AlphaSearch03.** The encouraging evidence is one year of unusually profitable stock selection with substantial risk. The main uncertainty is whether the gain survives across years with realistic cash, identity and exit accounting. [AS05](../plan_design/AS05_PLAN.md) is a new retrospective study. It leaves the historical decisions unchanged.

## Decisions by study

| Study | Evidence | Decision |
|---|---|---|
| [AS01](../alphasearch01_daily_price_volume_report.md) and [AS02](../alphasearch02_proof_report.md) | 800 registrations, 387 completed. The best real 5-day rank IC was 0.03308. Only 89 passed the initial screen versus 120 and 156 in controls. Best representative deflated Sharpe probability was 0.08115 and estimated overfitting probability was 24.29%. | Retain negative controls, attempt accounting and the low-volatility/reversal observations. Retire the identical search. No funded profit was established. |
| [AS03](../alphasearch03_canonical_trend_report.md) | In 2024 at 5 bp per side, 12−1 returned 35.5% versus 23.2% SPY. Drawdown was −19.1% versus −8.4%, annualized volatility 32.3% versus 12.6%, Sharpe 1.10 versus 1.72. It beat all 200 random portfolios. | Recheck the primary. Random selection controls do not isolate beta or sector effects. The single year supplies no multi-year CAGR estimate. |
| [AS04](../alphasearch04_data_readiness_and_implementation_report.md) | September readiness report documents source receipts and identity checks. Its ledger was empty then. | Reuse provenance checks. Verify machine 104 separately. Keep any prospective records isolated. |
| [Strategy01 and Strategy02](../trend_strategy_extraction_report.md) | At 10 bp in 2024, volatility targeting returned 16.4% versus 34.7% unscaled, with 47.5% average exposure. Monthly SMA200 timing returned 24.3% cumulative versus SPY 40.9% over June 2022–December 2024 and ranked at the median of exposure controls. | Retire both exact versions. Lower exposure explained much of the defensive result. The 34.7% and 35.5% figures come from different implementations, so their difference does not isolate trading costs. |
| [AlphaML01](../alphaml01_gpu_methodology_review.md) | Proposal only | Defer until incremental value can be measured against a credible funded base. |

## What changed in the process

The [original protocol](../BASELINE_PROTOCOL.md) optimized predictive evidence first. That was appropriate for formula discovery. For a predefined base portfolio, calculate net wealth and SPY together as soon as execution is trustworthy. A poor funded result ends that branch even if IC is attractive. Greater drawdown requires explicit compensation. Use the same early rejection rules across candidates and never promote a diagnostic winner after seeing the results.

The [original AS03 plan](../alphasearch03_canonical_trend_plan.md) already described 2025 as contextual. Its frozen gate stopped at 2024. AS05 uses a separate historical panel with no claim to untouched validation. Leave the old holdout and trial databases alone.

## Source audit

Findings refer to [canonical_trend.py](../../src/alpha_research/canonical_trend.py). These are mechanisms that could affect results. Their realized dollar impact remains unknown.

| Mechanism | Why it matters | Required correction |
|---|---|---|
| Ticker keys, uncertain adjustment semantics and mixed instrument types | Renames, reused symbols, funds and corporate actions can alter ranks and returns | Dated common-stock identity, raw execution and split-consistent history as known at signal time |
| `_exit_values` searches through exit day close when open is missing | A later close can enter the opening budget. A stale mark can release cash from an unsold position. AS03 recorded one missing entry and 12 missing exits in 1,200 slots. | Separate marking, execution and settlement. Lock unresolved capital and measure downside. |
| `simulate_daily` restores equal weights but charges by membership overlap | Two retained names drifting to 60/40 require selling 10% and buying 10% to regain 50/50. The old overlap formula charges zero. | Charge both legs of actual traded notional. The later [diagnostic](../../src/alpha_research/strategy_diagnostic.py) is a useful reference. |
| `_path_metrics` starts the peak at the first observed mark | A first-day loss may disappear from drawdown | Include initial cash in the peak series. |
| Historical SPY prices lack verified dividend semantics | A price-only comparison can misstate the opportunity cost | Independently reconcile a single funded purchase with distributions and identical dates. |

## Lessons from the other projects

* EMA Geometry BS04/20 verification reduced CAGR from 9.53% to 6.39% after the scheduler correction and to 1.12% with combined corrections, versus 12.08% SPY. Exposure was 96.2%. Two unresolved holdings tied up $13,921.34. Reproduce the timing and accounting checks before trusting returns.
* Momentum Burst MBR-04 V2 fell from −2.73% CAGR at 10 bp to −17.00% at 25 bp over 2022–2025. Report both cost levels on the same implementation. A favorable year cannot override continuous performance.
* SMP-01 suggested poor subsequent returns among rough recent gainers. The earlier discussion reported weak matched differences and limited overlap. The local copy contains the plan only. A large gain with low Kaufman efficiency mechanically requires a large path length relative to starting price. Volatility and jumps remain plausible explanations. Preserve this as a possible exclusion hypothesis. No threshold or veto enters AS05.

Local companion references when repositories are siblings — [BS04 verification](../../../ema_geometry/docs/BS04_VERIFICATION/REPORT.md), [MBR-04](../../../momentum_burst/docs/MBR_04/REPORT.md), [SMP-01 plan](../../../ema_geometry/docs/SMP_01_PLAN.md).

## Limits

The local checkout lacks the historical artifacts and machine 104 data. No prior figures were recomputed. The old adjusted history starts in July 2021, so its executable history begins in 2022. Any earlier AS05 start requires independently verified warmup. The highest priority is identifying whether a broad momentum portfolio earns enough after costs to justify further attention.
