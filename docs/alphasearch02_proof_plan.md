# AlphaSearch02: Diversity, Null-Control, and Statistical-Defense Plan

## Purpose

Turn the AlphaSearch01 development tournament into a proof-stage result without
reopening the sealed 2025 holdout. This is still research only; no portfolio or
live-trading decision is in scope.

## Plain-language terms

- **Diversity filter:** keeps one representative when several formulas express
  the same signal or produce the same IC/return path.
- **Negative control:** data intentionally stripped of predictive alignment and
  sent through the same search process; it estimates the factory's noise-mining
  ability.
- **PBO:** the fraction of CSCV splits where the in-sample winner ranks in the
  worse half out of sample.
- **DSR:** a Sharpe-ratio hurdle adjusted for the number of searched formulas
  and non-normal daily spread returns.

## Frozen inputs and boundary

- AlphaSearch01 corrected ledger, panel, grammar, seed, and 800 attempted
  trials are immutable inputs.
- Only 2022-01-03 through 2024-12-31 may be read by selection, null-control,
  uncertainty, DSR, and CSCV/PBO code.
- The 2025 holdout may be read exactly once, only after this plan's development
  gates pass. Its result cannot cause the formula, diversity thresholds, or
  statistical procedure to change.

## Diversity selection

Eligible set: completed AlphaSearch01 formulas with finite 5-session mean IC,
at least 700 development dates, and positive mean IC and decile spread.

Rank the eligible set by mean 5-session IC. Greedily retain a formula only if
the absolute Pearson correlation versus every existing representative is below
0.85 on each of: a deterministic 80-date x 250-name cross-sectional signal
sample; full daily IC series; and daily top-minus-bottom return series. Also
require AST token Jaccard similarity below 0.80. Retain at most one formula per
direction and at most four total representatives; ties use formula hash.

This filter is frozen before its first run. Its function is representation
control, not alpha selection; all similarity decisions are written to a manifest.

## Matched negative controls

Two controls each run 800 attempts (same four directions, 200 attempts per
direction, same formula generator and development panel):

1. **Label permutation:** permute each horizon's forward returns among eligible
   names within date using seed `20260903 + 1000`.
2. **Feature permutation:** permute every primitive feature among eligible names
   within date using seed `20260903 + 2000`; labels are untouched.

The controls preserve date-level cross-sectional distributions and sample size
but remove signal/label alignment. Their output ledgers include all errors and
rejections. The real tournament must exceed each control's best mean IC and
its count of formulas with positive IC/spread; otherwise stop before holdout.

## Full-tournament defenses

Use daily 5-session top-minus-bottom returns for every completed real formula.
Report Newey-West HAC uncertainty (lag 4), skew and excess kurtosis, and a DSR
probability using the complete 800 attempted-trial count. CSCV partitions the
741 development dates into eight contiguous blocks; each of the 70 choices of
four in-sample blocks selects the highest mean-spread formula across the whole
completed tournament and ranks it on the complement. PBO is the share with
out-of-sample rank percentile at or below 0.5.

## Development gates for one-time holdout

All must pass:

1. At least one diversity representative remains.
2. Real best IC and real positive-yield count exceed both controls.
3. DSR probability >= 0.95 and PBO <= 0.20 for the selected representative set.
4. Each representative has a written mechanism and falsifier.

If any gate fails, record a shadow-only stop and do not read 2025.

If they pass, score only the manifest's representatives on 2025, without
reselection, and require the same-sign IC and decile spread plus positive
Newey-West lower confidence bound. A separate costs/capacity study remains
required even after that.
