# AlphaML01 GPU Methodology Review

Updated: 2026-09-03  
Status: **recommended future discovery study; do not execute on the current exposed panel**

## Recommendation

A GPU can accelerate a valuable next methodology, but more computation is not
the current bottleneck. The best ML direction is a separately numbered,
cross-sectional learning-to-rank study combining the fixed 12-minus-1 momentum
signal with genuinely point-in-time fundamental change, residual/sector-relative
momentum, volatility, beta, liquidity, and size controls. It should predict
relative next-period returns; a separate fixed portfolio layer should decide
whether that prediction monetizes after turnover, costs, capacity, and risk.

Do not train this study on the current 2021–2026 snapshot for a promotion claim.
The history is short, most useful outcomes have already influenced research,
and the security-master/corporate-action gaps remain. A GPU would make a biased
tournament finish faster, not make it valid.

## Why boosted ranking comes before deep learning

GPU histogram gradient boosting—LightGBM or XGBoost with a ranking or robust
regression objective—is the strongest first candidate for mixed tabular signals.
It handles nonlinear thresholds and interactions, tolerates sparse fundamental
features, trains fast enough to replay negative controls, and remains auditable
through feature ablation and monotonicity checks. Deep temporal networks are a
later option only after substantially longer histories or multiple independent
asset universes are available; 1,255 market dates are not many independent
time observations even though the panel contains millions of rows.

The present environment contains LightGBM 4.7.0 but exposes neither
`nvidia-smi` nor `/dev/nvidia0`; PyTorch, XGBoost, CatBoost, CuPy, and cuDF are
not installed in the inspected environment. This describes the current Codex
runtime, not the user's physical machine. GPU setup should occur only after the
data and frozen-study gates below are satisfied.

## Proposed hypothesis and falsifiers

**Mechanism:** slow information diffusion should be stronger when filing-based
fundamental change and sector-relative price strength agree, while volatility,
beta, size, and liquidity explain risk-premium or trading-cost alternatives.

**Falsifiers:** the ML increment is rejected if it disappears after date-block
uncertainty, fails matched label/feature permutations, is explained by the fixed
momentum baseline, depends on non-point-in-time classifications, concentrates in
untradable names, or fails to improve the actual costed capital ledger.

## Frozen study shape to approve later

1. **Data gate:** permanent IDs, dated listings/security type, delisting and
   merger outcomes, adjustment documentation, arrival timestamps, and preferably
   at least ten years of history or an additional independent universe.
2. **Feature gate:** every feature declares source, availability lag, lookback,
   missing policy, and economic role. Fundamentals join on filing availability,
   never fiscal period end. Current sector labels cannot be projected backward.
3. **Discovery baseline:** run deterministic random search and fixed linear/rank
   baselines before boosted trees. Register every configuration, rejection, and
   error in the immutable full-tournament ledger.
4. **Validation:** expanding walk-forward folds with embargo appropriate to the
   21-session label, whole-date bootstrap or dependent block uncertainty, and
   strict grouping by time rather than random row splits.
5. **Statistical defense:** full-tournament DSR and CSCV/PBO, matched negative
   controls using the identical search budget, plus feature-time-shift,
   cross-sectional permutation, stale-filing, and ticker-identity controls.
6. **Diversity:** cluster prediction, IC, realized-return, and model/formula
   similarity before selecting representatives. Do not count 50 correlated
   hyperparameter variants as 50 independent discoveries.
7. **Monetization:** freeze a separate portfolio policy after prediction proof;
   compare incremental IC, decile spread, turnover, costs, capacity, drawdown,
   beta, regime stability, and profit concentration against the unmodified
   12-minus-1 rank.
8. **Compute contract:** fixed seeds, fixed search budget, captured package/GPU
   versions, deterministic settings where available, saved out-of-fold scores,
   and resumable folds so every interrupted trial receives a terminal error.

## Suggested compute phases

| Phase | Method | GPU value | Decision |
|---|---|---:|---|
| A | Linear/rank baselines and feature ablations | Low | Establish incremental value and catch leakage cheaply. |
| B | LightGBM/XGBoost ranking with bounded random search | High | Primary nonlinear discovery method after the data gate. |
| C | Seed ensemble and matched negative-control tournaments | High | Quantify stability and selection advantage under identical compute. |
| D | Temporal transformer or self-supervised encoder | Conditional | Consider only with much more independent history and a predeclared reason boosted trees are insufficient. |

## Immediate action

Keep AlphaSearch04 as the primary prospective study and use engineering effort
on data provenance first. Preserve AlphaML01 as a design candidate, not a
result. When the data gate clears, create a frozen AlphaML01 plan before fitting
the first supervised model or selecting a GPU hyperparameter range.

## Primary references

- XGBoost's official learning-to-rank documentation describes LambdaMART
  objectives, query-group IDs, and deterministic GPU computation:
  <https://xgboost.readthedocs.io/en/stable/tutorials/learning_to_rank.html>
- XGBoost's official GPU guide documents CUDA-accelerated histogram training:
  <https://xgboost.readthedocs.io/en/stable/gpu/>
- Gu, Kelly, and Xiu's published empirical asset-pricing study motivates
  nonlinear interactions while identifying momentum, liquidity, and volatility
  among dominant predictors; it does not remove the need for a clean local
  point-in-time test: <https://www.nber.org/papers/w25398>
