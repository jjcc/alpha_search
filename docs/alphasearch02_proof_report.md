# AlphaSearch02: Diversity, Null-Control, and Statistical-Defense Report

## Decision

**STOP — AlphaSearch02 fails its frozen development gates. The 2025 holdout
remains sealed.** No formula is advanced to forward testing, portfolio
monetisation, a scanner, or live trading.

This is not a conclusion that every observed price/volume effect is zero. It
is the narrower and decision-relevant conclusion that this 800-attempt search
did not prove a candidate strongly enough to justify opening the holdout. Raw
development spreads cannot override the multiple-search and null-control
failures.

| Frozen development gate | Threshold | Result | Decision |
|---|---:|---:|---|
| Diversity representatives | at least 1 | 4 from 89 eligible | pass |
| Real best IC exceeds both controls | strict | 0.03308 vs 0.00110 / 0.00148 | pass |
| Real positive-yield count exceeds both controls | strict | 89 vs 120 / 156 | **fail** |
| DSR probability | at least 0.95 for every representative | best 0.08115 | **fail** |
| Full-tournament CSCV PBO | at most 0.20 | 0.24286 | **fail** |

The machine-readable decision is
`artifacts/alphasearch02/proof_summary.json` with value
`stop_holdout_sealed`.

## Frozen population and integrity

All selection and proof calculations use only 2022-01-03 through 2024-12-31:
3,713,819 exact-session eligible ticker-date rows across 741 dates. The source,
eligibility rules, timing, horizon labels, grammar, search directions, and
budgets are those frozen in the AlphaSearch01 plan. Options and GEX are absent.

Each valid ledger has exactly the same accounting:

| Tournament | Registered | Completed | Duplicate-rejected | Errored |
|---|---:|---:|---:|---:|
| Real | 800 | 387 | 400 | 13 |
| Within-date label permutation | 800 | 387 | 400 | 13 |
| Within-date feature permutation | 800 | 387 | 400 | 13 |

Every trial has one registration and one terminal event. Both controls match
the real tournament's complete `(seed, ordinal) -> formula hash` map with zero
differences, so the comparison uses the same search path rather than merely
the same nominal budget. All three metric files contain development records
only; no AlphaSearch02 holdout artifact exists.

An earlier label-control attempt was invalidated after two managed processes
wrote concurrently and exceeded the budget. It is retained, clearly marked,
under `artifacts/alphasearch02/label_permutation/invalid_concurrent_run/` and is
excluded from every result here. The clean replacement run was single-writer,
started from an empty ledger, and completed without resume.

## Diversity result

The frozen positive-IC/positive-spread/date-coverage screen admitted 89 of 385
finite five-session formulas. Greedy filtering on sampled signal correlation,
full daily IC correlation, full daily spread correlation, AST-token Jaccard,
direction, and the four-representative cap retained:

| Proposal direction | Formula (plain form) | Mean 5d IC | Mean 5d spread | HAC 95% interval | DSR |
|---|---|---:|---:|---:|---:|
| Momentum | `-cs_zscore(volatility_20d)` | 0.03308 | 0.00553 | [-0.00001, 0.01107] | 0.00908 |
| Volatility state | `-range_pct - max(return_20d, return_5d)` | 0.02817 | 0.00536 | [0.00234, 0.00838] | 0.08115 |
| Reversal | `-return_1d - return_5d` | 0.02008 | 0.00343 | [0.00091, 0.00596] | 0.00760 |
| Participation | `safe_div(return_1d^2, -return_1d)` | 0.01445 | 0.00230 | [0.00044, 0.00416] | 0.00135 |

The full hashes and all accept/reject decisions are in
`artifacts/alphasearch02/diversity_manifest.json`. A reporting defect that
labeled direction-cap exclusions as retained was corrected and the entire
manifest was regenerated; the representative set and metrics did not change.

## Matched negative controls

The comparison uses formulas with finite five-session IC and spread on at
least 700 development dates.

| Tournament | Eligible formulas | Best mean IC | Positive IC and spread |
|---|---:|---:|---:|
| Real | 385 | 0.033078 | 89 |
| Label permutation | 385 | 0.001099 | 120 |
| Feature permutation | 385 | 0.001480 | 156 |

The real best formula clearly exceeds either null's best IC, but the frozen
gate also requires real data to yield more jointly positive formulas than each
control. It does not. The null searches' high positive counts demonstrate why
sign screens over a broad correlated grammar are not sufficient evidence.

## Full-tournament statistical defense

The defense matrix contains all 385 finite completed real formulas and all 741
development dates. CSCV uses eight contiguous date blocks and all 70 four-block
in-sample choices. The in-sample winner changes across 13 formulas; PBO is
0.24286 and therefore misses the maximum 0.20 threshold. Its median
out-of-sample percentile is 0.88312, useful evidence of some shared structure
but not enough to pass the predeclared overfitting gate.

Lag-4 Newey-West intervals are positive for three representatives and barely
cross zero for the low-volatility representative. DSR nevertheless fails all
four after accounting for the 800 attempted trials, non-normality, and an
effective sample of 148 non-overlapping five-session observations. The
expected maximum daily Sharpe under the search adjustment is 0.32263; the best
representative's daily Sharpe is 0.20802. These spread statistics describe a
signal sort, not a costed, investable portfolio Sharpe.

## Economic-logic review and falsifiers

- The low-volatility formula is consistent with a low-risk or speculative-
  preference effect. It would be weakened by disappearance after point-in-time
  sector, size, beta, and price controls; concentration in distressed or
  untradeable names; or comparable performance from a matched null.
- The range/trend composite could express avoidance of high-range recent
  winners or a risk-appetite state. It is falsified if its legs do not retain
  the predicted signs separately, if the result is confined to a few market
  episodes, or if neutralisation removes it.
- The short-reversal formula is consistent with temporary liquidity pressure
  or overreaction. It is falsified by failure to decay at longer horizons,
  concentration around unmodeled gaps or corporate events, or turnover and
  trading costs larger than the gross spread.
- The nominal participation representative contains no volume term and
  algebraically reduces to `-return_1d` whenever its denominator is valid. Its
  own AST therefore falsifies a participation/information-arrival mechanism.
  The direction is a generator label, not an economic classification.

The last item also exposes a factory improvement: canonicalization removes
commutative AST duplicates but not algebraic equivalents. Symbolic
simplification and semantic feature-family checks should be frozen before a
future tournament, not retrofitted to change this result.

## Limitations and next safe action

Because a pre-holdout gate failed, AlphaSearch02 intentionally does not add
holdout regime analysis, signal turnover, transaction costs, liquidity/capacity
simulation, or a capital ledger. Those are downstream proof/monetisation tasks,
not reasons to open the holdout after failure. The daily adjusted source also
does not by itself prove live corporate-action, classification, or execution
parity.

Archive this result as a failed, shadow-only proof. Do not tune thresholds,
grammar, or seeds on the same development tournament and do not proceed to
MCTS. A future AlphaSearch03 should begin only with genuinely new point-in-time
information, a materially different target, or a separately motivated
economic hypothesis, and must freeze algebraic simplification and semantic
family rules before observing outcomes.

No production, scanner, broker, or capital-allocation behavior changed.
