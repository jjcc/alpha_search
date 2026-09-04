# AlphaSearch03: Canonical Trend Portfolio Report

## Decision

**Stop before contextual 2025.** Canonical 12-minus-1 stock momentum produced a
positive and unusually strong 2024 result, but the frozen all-gates rule failed.
No live trading or production change is authorized.

## What the study tested

- Population: liquid US-listed tickers in the linked adjusted daily OHLCV data;
  security type is unavailable, so this is not verified common-stock-only.
- Signal: month-end `close[t-21] / close[t-252] - 1`, top 100 equal weight.
- Timing: calculate after month-end close; trade at the next global session open.
- Cost: 5 bps per traded side, with membership-only turnover.
- Frozen validation: January 2–December 31, 2024.
- Controls: 200 fixed-seed random selections from each identical eligible universe.
- Prediction target: exact 21-session next-open-to-open cross-sectional return.

## Answer

The primary portfolio returned **35.5% net** versus
**23.2% for SPY**. Mean monthly IC was **0.0746**
and its whole-date bootstrap 95% interval was
**[0.0060, 0.1448]**. The primary
return exceeded every matched random control; their 95th percentile was
**13.2%**.

This is genuine positive evidence for the trend ranking in 2024, not a failed
search for any edge. It is also not decision-grade portfolio evidence. Maximum
drawdown was **-19.1%** versus **-8.4%**
for SPY, annualized volatility was **32.3%**
versus **12.6%**, and the zero-rate Sharpe ratio was
**1.10** versus **1.72**.

## Frozen gate results

| Gate | Observed | Status |
|---|---:|:---:|
| Source quality | 0 duplicate keys; exact SPY calendar | **Pass** |
| Eligible universe | 2265 names/month | **Pass** |
| Execution coverage | 1.083% | **Fail** |
| Mean rank IC | 0.0746 | **Pass** |
| IC uncertainty | lower 95% = 0.0060 | **Pass** |
| Net profitability | 35.5% | **Pass** |
| Return versus SPY | 35.5% vs 23.2% | **Pass** |
| Drawdown versus SPY | -19.1% vs -8.4% | **Fail** |
| Matched controls | 100th percentile; p95 = 13.2% | **Pass** |

Because the gate is conjunctive, either failure is sufficient to stop. The
drawdown failure is economically large; the missing-price failure is narrow but
also warns that corporate-action/delisting handling is incomplete.

## Fixed-arm diagnostics

| Strategy | Role | Net return | Max drawdown | Sharpe |
|---|---|---:|---:|---:|
| 12–1 momentum | Primary | 35.5% | -19.1% | 1.10
| 12–1 + SMA200 | Diagnostic | 32.9% | -19.0% | 1.06
| Multi-horizon | Diagnostic | 25.9% | -15.4% | 0.98
| SPY | Benchmark | 23.2% | -8.4% | 1.72
| 6–1 momentum | Diagnostic | 16.9% | -18.6% | 0.67
| Random controls p95 | Control threshold | 13.2% | n/a | n/a
| 126-session breakout | Diagnostic | 11.5% | -7.8% | 0.92

The four diagnostic arms were fixed in advance but are not alternative winners.
They cannot replace the primary after seeing 2024.

## Prediction versus monetization

The positive rank IC says higher-ranked names tended to outperform lower-ranked
names. The capital ledger asks a different question: whether top-100 ownership,
turnover, market exposure, missing exits, and daily path risk make that signal
usable. AlphaSearch03 passed the first question and failed the second under its
frozen standard.

## Data-quality assessment

- 12,521,854 source rows from 2021–2024; 180 invalid OHLCV rows excluded.
- Zero duplicate ticker-date keys and exact SPY coverage across 867 sessions.
- 66,353 eligible month-end candidate rows across 30 dates and 3,756 tickers.
- Average 2024 candidate count: 2264.6.
- Validation execution exceptions: 1 missing entry
  and 12 missing exits across 1200
  slots (1.083%).
- All four input-file SHA-256 hashes and the implementation hash are persisted.
- Immutable ledger: 205 registered trials and 205 completed terminal events
  (five fixed arms plus 200 controls), with no unrecorded trial.

The data are adequate for this diagnostic but not for deployment. Security type,
point-in-time listing status, delisting cash returns, and independent verification
of adjusted-price semantics are absent. Carrying the last observable mark when an
exit is unavailable can bias results. Costs include membership turnover but not
weight drift, taxes, borrow, or market impact.

## Economic-logic review

The hypothesis is gradual information diffusion, slow institutional capital
movement, and investor underreaction. Skipping the latest month separates the
slower mechanism from short-term reversal. Positive IC plus outperformance of
matched random controls supports that mechanism in 2024.

Falsifiers remain: disappearance after fuller cost modeling, dependence on
uncertain delisting marks, collapse in a different market state, or success only
after choosing a nearby rule using exposed outcomes. The drawdown result already
falsifies the stronger claim that this exact long-only portfolio improves on SPY.

## Statistical interpretation

This was a fixed primary hypothesis, not another formula tournament. Therefore
DSR and CSCV/PBO selection-bias defenses from AlphaSearch02 are not used to pick a
winner here. The relevant defenses are the frozen primary, matched negative
controls, whole-date bootstrap, and an all-gates decision. The diagnostic arms
remain descriptive.

## Next action

1. Keep 2025 sealed for AlphaSearch03 and preserve `stop_before_contextual_2025`.
2. Pre-register AlphaSearch04 as a **prospective, risk-managed trend** study:
   retain 12–1 ranking and compare a fixed market-risk exposure overlay with the
   unchanged baseline.
3. Treat 2024–2026 only as implementation diagnostics because those periods have
   already been exposed across the projects. Begin evidence on genuinely new
   monthly observations.
4. Add point-in-time security type and delisting/cash-merger semantics before the
   next capital-ledger judgment.
5. Require at least 18 prospective monthly rebalances, more than one market state,
   and repeat IC, drawdown, controls, cost/capacity, and economic-logic review
   before any promotion discussion.

## Reproducibility

- Frozen plan: `docs/alphasearch03_canonical_trend_plan.md`
- Frozen configuration: `config/alphasearch03_canonical_trend.json`
- Machine decision: `artifacts/alphasearch03/stage_one/stage_one_summary.json`
- Immutable ledger: `artifacts/alphasearch03/stage_one/experiments.sqlite`
- Packaged visual report: `artifacts/alphasearch03/report/report.html`
- Config hash: `330c22d7f9283d6adfd514289d9782ccb641e7df6f9e4dffd4d0b2f4b0272531`
- Implementation hash: `048e35a9031425d2e561aa14d12a62cd4656abbb1930f861bc31de5417120ae2`

Two invalidated intermediate replays are preserved under
`artifacts/alphasearch03/stage_one_invalid_*`. They exposed bookkeeping defects
during audit and are excluded from every conclusion above.
