# Base verification 01 | Revised decisions

Revision cd43ac8 · [Report](AS_BASE_VERIFY_01_REPORT.md) · [Summary](AS_BASE_VERIFY_01_SUMMARY.csv) · [Cash spells](AS_BASE_VERIFY_01_SPELLS.csv) · [Amended matrix](../others/AS08_AS20_PRIORS.md)

**Keep AS19 as the leading defensive base, AS06 equal sectors as a low-turnover comparison and AS17's all-leaders control as a conditional research lead. Withdraw the original AS20 interpretation.** All higher-order effects remain untested.

## AS19 | Timing versus exposure

At 10 bp the channel earned 11.05% CAGR with −8.85% drawdown. Monthly rebalancing to a fixed 65.06% SPY weight earned 8.17% with −16.36% drawdown. The channel gained 2.88 percentage points and reduced drawdown magnitude by 7.51 points. The fixed weight uses full-sample exposure. SPY buy-and-hold earned 11.96% with −24.12% drawdown.

Opening states matched holdings on all 1,494 sessions, with 979 invested and 515 in cash. The one-day count correction left returns unchanged. Over 1,493 nonzero shifts of funded states, the channel ranked at the 88.1st percentile for CAGR and had smaller drawdown than 98.7% of shifts. These are related paths through one market history.

Two exits improved ending wealth and three reduced it in one-at-a-time counterfactuals. Removing the 333-session exit beginning January 2022 raises drawdown to 24.12%. Staying invested through the 80-session 2025 cash period would have added about $13,974 and raised drawdown to 18.36%. The final cash period had the largest absolute CAGR impact and remained open at the cutoff. Do not sum removal effects or train a classifier on five exits.

## AS17 and AS18

Entrants alone earned 5.03%. Holding all three leaders earned 12.78% with −18.89% drawdown. Continuing leaders contributed 50.26% of net profit and entrants 49.74%, with 1.81 and 1.19 average slots respectively. Dollar contributions cannot establish return per dollar at risk. The control's lead over SPY reverses at 25 bp (11.10% versus 11.91%) and after a one-session delay (10.56% versus 11.96%). Removing 2022 leaves a 32.83-point cumulative deficit to SPY. Both AS17 and AS19 benefited substantially from the same decline.

AS18 earned 7.06%, ranking at the 36.6th percentile of 71 nonzero shifts versus 51.4 previously using only change-index lags. Keep breadth as a possible context variable.

## AS20 | Original evidence invalid

The [original builder](../../experiments/base08_20/sec_facts.py) filtered nulls without removing floating-point NaN. Descending sorting put missing scores first. The verifier reproduced 72 months of selections and found 0 of 7,200 slots with finite scores. The old equal-coverage control also included unscored names. Withdraw the 10.33% result, delay resilience and control spread as evidence about earnings.

The [separate verifier](../../experiments/base_verify_01/as20_verify.py) filters invalid scores and moves the filing cutoff to the previous session. Together these changes produced 4.89% CAGR and −36.16% drawdown versus 6.54% and −27.55% for equal covered names. Ending unresolved exposure of 25.10% and mean exposure of 14.76% keep the result DATA_LIMITED. No isolated estimate of the filing cutoff effect is available. The old runner still needs a finite-score guard before reuse.

Revised NAV times the exact unresolved fraction implies $33,333.25 at the endpoint. The claims table sums $34,192.41, a difference of $859.16. The summary adds all case end values. Check whether resumed interruptions explain the difference using the NAS case file before treating this total as ending exposure. Either figure exceeds tolerance.

## Audit scope and recommendation

The three compact exports and config matched their SHA-256 values after line-ending normalization. I recomputed 39 reported CAGRs from NAV and dates and summed the five cash periods to 515 sessions. The daily replays and 13 tests are reported by 104. Raw NAS histories were unavailable here. No pre-2020 common window existed locally. Prioritize longer independent history for unchanged ETF rules. Future ranking tests should check every selected score for finiteness, independently reconstruct ranks, verify control eligibility and test NaN, null and infinite values.
