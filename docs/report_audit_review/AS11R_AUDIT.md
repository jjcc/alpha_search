# AS11R | Why the funded comparison overstated the case for the trend filter

17 December 2026 · a9d1019 · [Report](AS11R_REPORT.md) · [Summary](AS11R_SUMMARY.csv)

**Deprioritize the five-session strategy. Preserve signal frequency by date as a research question.** The original +4.79 percentage point CAGR difference did not establish an advantage in choosing between pullbacks on the same day. The filtered portfolio earned −0.07% CAGR with −41.97% maximum drawdown against 11.96% and −24.12% for SPY. The unfiltered portfolio earned −4.86%. Ending unresolved exposure was 13.27% and 15.11% respectively. Both are DATA_LIMITED.

## The comparison that changes the interpretation

Five-session net returns at 10 bp per side. One basis point is 0.01 percentage point. The first column weights each eligible stock event equally across each group's available sample. The second averages the within-date differences on dates containing both groups. The comparison changes weighting and date coverage together.

| First group minus second group | Per event | Equal paired dates | Dates with both |
|---|---:|---:|---:|
| Uptrend minus other declines | +15.85 bp | −7.36 bp | 1,466 |
| Same comparison, missing exits marked zero | +12.49 bp | −3.54 bp | 1,466 |
| Funded minus skipped for capacity | −35.79 bp | −8.32 bp | 1,119 |

The uptrend group won on 51.77% of common dates with a median difference of +10.68 bp. Its negative mean shows that larger unfavorable differences outweighed those more frequent wins. The actual CAGR ranked at the 73.4th percentile of 500 paths that matched each day's number of signals and then selected names randomly. These paths share the same market history and differ in realized exposure and fills.

## New lead | Signal clustering may matter more than decline severity

Within-date decline quintiles among all triggers, restricted here to uptrend-qualified names. Values below come from the detailed JSON fields inside the summary CSV.

| Five-day decline group | Net bp per event | Net bp per date | Net bp per date, zero marks |
|---|---:|---:|---:|
| Deepest | 71.7 | −1.8 | −15.3 |
| Second | 52.6 | 2.4 | 0.6 |
| Middle | 46.6 | 16.9 | 7.4 |
| Fourth | 38.4 | 11.4 | 2.4 |
| Mildest | 27.9 | −3.9 | −15.9 |

The deepest group accounted for 3,442 of 5,251 fills. Its average event looks attractive but its average date does not. This is consistent with better returns on dates containing many such signals. The result alone cannot distinguish a broad rebound from a stock-specific effect. Quintiles can cover different dates. Do not select the middle quintile from these results.

If reopened, first use existing event records to compare identical dates with equal versus event weights. Relate the share of eligible stocks triggering to forward SPY returns and then to excess returns over SPY. Compare filled and skipped names within the same date and severity group. Account for overlapping five-session windows. Only pursue a funded change if the relationship survives costs, missing exits and distinct periods.

## Timing and corrections

Shifting the same 5,247 paired funded opportunities one session reduced mean net return by about 19 bp, from +17 to −2 bp. The continuous delayed account fell to −7.24% CAGR and −55.54% drawdown. Its unresolved ending exposure rose to 19.56%. These experiments measure different effects.

The report's “1,923 of 5,251” wording uses the wrong denominator. [timing.py](../../experiments/as11r/timing.py) counts changes across the union of signal records. Of 5,251 original fills, 858 lost funding (16.34%) and 4,393 remained funded. Another 613 gained funding, giving 5,006 delayed entries. The remaining 452 status changes were between skipped categories. This reconciles all 1,923 changes and the 245-entry decline.

AS13's repaired carry screen earned 0.21% net per opportunity versus 0.16% without contraction. With missing equity marked zero the respective means were −0.77% and −0.30%. Preserve the measurement fix and leave AS13 deferred.

## Review boundary

Both compact export hashes matched after line-ending normalization. I checked all 146 decimal-to-bp pairs and recomputed the status changes from the CSV. The report records 23 passing checks and five tests on 104. No raw NAS ledger or placebo simulation was rerun here.
