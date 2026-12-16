"""Build the evidence-backed alpha hypothesis index report artifact."""
from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/hypothesis_index"
GENERATED_AT = datetime.now(UTC).replace(microsecond=0).isoformat()


STATUS_LABELS = {
    "continue_signal_only": "Continue signal research",
    "priority_next_untested": "Priority next, implementation ready / outcome untested",
    "research_only": "Research-only watchlist",
    "rejected_as_tested": "Rejected as tested",
    "untested_or_blocked": "Untested or blocked",
}


HYPOTHESES = [
    {
        "id": "HYP-001",
        "hypothesis": "Canonical 12-minus-1 cross-sectional stock momentum",
        "family": "Trend / relative strength",
        "study": "AlphaSearch03",
        "status": "continue_signal_only",
        "what_was_tested": "Month-end top-100 rank using months 2–12, next-session-open execution, equal weight, 5 bps per side, calendar-2024 validation.",
        "evidence": "Mean 21-session IC 0.0746 with whole-date 95% interval [0.0060, 0.1448]; net return 35.5% versus SPY 23.2%; exceeded all 200 matched random controls.",
        "limitation_or_rejection": "The exact portfolio failed readiness: maximum drawdown was -19.1% versus SPY -8.4%, and missing entry/exit slots were 1.083% versus the 1% ceiling.",
        "next_action": "Keep the rank fixed as a feature for a genuinely point-in-time multivariate study. Keep AlphaSearch04 dormant; do not trade or reopen AlphaSearch03's 2025 stage.",
        "value_rank": 1,
        "source": "docs/alphasearch03_canonical_trend_report.md",
    },
    {
        "id": "HYP-002",
        "hypothesis": "15% volatility-scaled 12-minus-1 momentum",
        "family": "Risk-managed trend",
        "study": "AlphaStrategy01 / AlphaSearch04",
        "status": "rejected_as_tested",
        "what_was_tested": "Retrospective 2022-2024 implementation diagnostic of the fixed 15% target, 63-session basket volatility, top-100 12-minus-1 rank, 10/25-bps costs, and all 200 matched scaled controls. The prospective ledger remains empty and 2025 stayed sealed.",
        "evidence": "In 2024 it returned 16.4% at 10 bps and cut drawdown 43.4% to -10.8%, but retained only 47.3% of unscaled return, had lower Sharpe (1.05 versus 1.09), and still had worse drawdown than SPY (-8.4%).",
        "limitation_or_rejection": "It failed return-retention, Sharpe-improvement, SPY-drawdown, and missing-price gates. The diagnostic used exposed history, so it is evidence against this exact overlay rather than independent proof of no effect.",
        "next_action": "Do not tune the target or lookback on 2024. Keep the prospective engine dormant unless genuinely new economic evidence justifies the cost of the 18-month observation.",
        "value_rank": 2,
        "source": "artifacts/alphastrategy01/diagnostic/summary.json",
    },
    {
        "id": "HYP-003",
        "hypothesis": "Low-volatility / lower-short-term-risk ranking",
        "family": "Low volatility",
        "study": "AlphaSearch01–02",
        "status": "research_only",
        "what_was_tested": "Random grammar formulas led by negative 20-session realized volatility and monotonic rank/z-score equivalents on 2022–2024 development data.",
        "evidence": "Best mean 5-session IC 0.03308 and gross decile spread 0.553%; the effect was repeatedly rediscovered across economically equivalent formulas.",
        "limitation_or_rejection": "DSR probability was 0.0091, the HAC interval barely crossed zero, the tournament PBO was 0.2429, and the real tournament produced fewer sign-positive candidates than both null searches.",
        "next_action": "Do not reuse the same tournament. Revisit only as a single fixed hypothesis with genuinely new data plus point-in-time sector, size, beta, price, liquidity, and cost controls.",
        "value_rank": 3,
        "source": "docs/alphasearch02_proof_report.md",
    },
    {
        "id": "HYP-004",
        "hypothesis": "Low range plus weak recent winner composite",
        "family": "Volatility / range state",
        "study": "AlphaSearch02",
        "status": "research_only",
        "what_was_tested": "Fixed representative: negative intraday range minus the larger of 20-session and 5-session return.",
        "evidence": "Mean 5-session IC 0.02817; gross spread 0.536%; HAC 95% interval [0.234%, 0.838%], the strongest DSR among tournament representatives at 0.0812.",
        "limitation_or_rejection": "DSR remained far below 0.95 and the full tournament failed PBO and negative-control yield gates. No costed portfolio was permitted.",
        "next_action": "Secondary watchlist only. A future test must freeze the two legs separately, use new observations, and determine whether the effect is risk avoidance rather than alpha.",
        "value_rank": 4,
        "source": "docs/alphasearch02_proof_report.md",
    },
    {
        "id": "HYP-005",
        "hypothesis": "Fixed multi-horizon momentum rank",
        "family": "Trend / relative strength",
        "study": "AlphaSearch03 diagnostic",
        "status": "research_only",
        "what_was_tested": "Average ranks of 21-, 63-, 126-session and 12-minus-1 returns; top 100, monthly next-open portfolio.",
        "evidence": "2024 net return 25.9%, maximum drawdown -15.4%, and zero-rate Sharpe 0.98.",
        "limitation_or_rejection": "It underperformed the frozen primary and had worse drawdown than SPY. It was a diagnostic arm; selecting it after seeing 2024 would be outcome-driven.",
        "next_action": "Park it. It may become a separately motivated prospective hypothesis, but it cannot replace the primary or be tuned on exposed 2024–2026 outcomes.",
        "value_rank": 5,
        "source": "docs/alphasearch03_canonical_trend_report.md",
    },
    {
        "id": "HYP-006",
        "hypothesis": "Generic medium-horizon momentum formula search",
        "family": "Momentum grammar",
        "study": "AlphaSearch01–02",
        "status": "rejected_as_tested",
        "what_was_tested": "106 completed five-session formulas drawn from 5-, 20-, 60-, and 126-session returns, moving transforms, and volatility.",
        "evidence": "Mean formula IC was -0.0070; the 0.0331 best result was actually the low-volatility family rather than an independent momentum expression.",
        "limitation_or_rejection": "The proof tournament failed negative-control yield, DSR, and PBO gates.",
        "next_action": "Do not rerun this grammar, seed, budget, or date range. Canonical 12-minus-1 momentum is tracked separately under HYP-001.",
        "value_rank": 6,
        "source": "docs/alphasearch01_daily_price_volume_report.md",
    },
    {
        "id": "HYP-007",
        "hypothesis": "Short-horizon price reversal",
        "family": "Reversal",
        "study": "AlphaSearch01–02",
        "status": "rejected_as_tested",
        "what_was_tested": "102 completed formulas around 1- and 5-session returns, range, and volatility; representative was negative 1-session minus 5-session return.",
        "evidence": "Family mean formula IC was -0.0155. The representative had IC 0.02008 and gross spread 0.343%.",
        "limitation_or_rejection": "Representative DSR was only 0.0076; no costed portfolio was justified, and turnover would likely be high.",
        "next_action": "Reject the current formulation. Retry only with a new event/liquidity mechanism, explicit costs, and genuinely new point-in-time data.",
        "value_rank": 7,
        "source": "docs/alphasearch02_proof_report.md",
    },
    {
        "id": "HYP-008",
        "hypothesis": "Relative-volume / price-volume participation",
        "family": "Participation",
        "study": "AlphaSearch01–02",
        "status": "rejected_as_tested",
        "what_was_tested": "96 completed formulas combining relative volume, volume change, and short returns.",
        "evidence": "Family mean formula IC was -0.0033; best mean IC was 0.0191. The retained expression algebraically reduced to negative one-day return and contained no volume term.",
        "limitation_or_rejection": "The AST itself falsified the information-arrival mechanism; representative DSR was 0.0014.",
        "next_action": "Do not claim a relative-volume edge. Any retry must require a surviving volume term after symbolic simplification and must be a new numbered study.",
        "value_rank": 8,
        "source": "docs/alphasearch02_proof_report.md",
    },
    {
        "id": "HYP-009",
        "hypothesis": "12-minus-1 momentum restricted above each stock's SMA200",
        "family": "Trend filter",
        "study": "AlphaSearch03 diagnostic",
        "status": "rejected_as_tested",
        "what_was_tested": "The primary rank applied only to names whose close exceeded their own 200-session average.",
        "evidence": "2024 net return 32.9%, maximum drawdown -19.0%, and Sharpe 1.06.",
        "limitation_or_rejection": "It did not materially improve the primary drawdown (-19.1%) and slightly reduced return and Sharpe.",
        "next_action": "Reject this exact SMA200 eligibility filter as the risk solution. Do not tune the moving-average window on 2024.",
        "value_rank": 9,
        "source": "docs/alphasearch03_canonical_trend_report.md",
    },
    {
        "id": "HYP-010",
        "hypothesis": "Six-minus-1 momentum",
        "family": "Trend / relative strength",
        "study": "AlphaSearch03 diagnostic",
        "status": "rejected_as_tested",
        "what_was_tested": "Rank from approximately six months ago to one month ago; top 100 monthly portfolio.",
        "evidence": "2024 net return 16.9%, maximum drawdown -18.6%, and Sharpe 0.67.",
        "limitation_or_rejection": "It underperformed SPY's 23.2% with more than twice SPY's drawdown.",
        "next_action": "Reject as the preferred horizon. Do not tune intermediate lookbacks on the exposed year.",
        "value_rank": 10,
        "source": "docs/alphasearch03_canonical_trend_report.md",
    },
    {
        "id": "HYP-011",
        "hypothesis": "126-session breakout rank",
        "family": "Breakout",
        "study": "AlphaSearch03 diagnostic",
        "status": "rejected_as_tested",
        "what_was_tested": "Rank close relative to the prior 126-session high; top 100 monthly portfolio.",
        "evidence": "2024 net return 11.5%, maximum drawdown -7.8%, and Sharpe 0.92.",
        "limitation_or_rejection": "It underperformed SPY by 11.7 percentage points. Its lower drawdown is descriptive but cannot be selected after observing the outcome.",
        "next_action": "Reject as a return alpha. Preserve only as evidence that a separately frozen defensive-breakout objective may be different from an alpha objective.",
        "value_rank": 11,
        "source": "docs/alphasearch03_canonical_trend_report.md",
    },
    {
        "id": "HYP-012",
        "hypothesis": "Standalone market-index SMA200 long/cash timing",
        "family": "Time-series trend",
        "study": "AlphaStrategy02",
        "status": "rejected_as_tested",
        "what_was_tested": "Month-end SPY close above its trailing 200-session average, next-open long/cash execution, 10/25-bps costs, June 2022-December 2024, and 200 state-permutation controls.",
        "evidence": "The rule returned 24.3% with -10.8% drawdown versus buy-and-hold's 40.9% and -17.0%; it retained 59.5% of return and ranked at only the 50th percentile of matched timing controls.",
        "limitation_or_rejection": "It reduced drawdown but failed return retention, Sharpe improvement, and the matched-control gate. All 2024 signals were long, so that year supplied no defensive-state evidence.",
        "next_action": "Do not tune the moving-average length or signal frequency on these dates. Reopen only on a new asset class or genuinely unexposed period.",
        "value_rank": 12,
        "source": "artifacts/alphastrategy02/diagnostic/summary.json",
    },
    {
        "id": "HYP-013",
        "hypothesis": "Standalone RSI strategy",
        "family": "Oscillator / reversal",
        "study": "Backlog",
        "status": "untested_or_blocked",
        "what_was_tested": "No RSI feature or strategy was evaluated in AlphaSearch01–04.",
        "evidence": "None.",
        "limitation_or_rejection": "The existing short-reversal grammar does not establish an RSI conclusion.",
        "next_action": "Low priority. Require a specific economic mechanism, fixed RSI definition, holding horizon, costs, and new proof period before testing.",
        "value_rank": 13,
        "source": "docs/ARCHITECTURE.md",
    },
    {
        "id": "HYP-014",
        "hypothesis": "Emergence and sector-relative-strength namespaces",
        "family": "Relative strength / emergence",
        "study": "Backlog",
        "status": "untested_or_blocked",
        "what_was_tested": "Namespaces exist in the formula architecture, but AlphaSearch01's real adapter did not provide emergence or sector-relative-strength inputs.",
        "evidence": "None from a valid tournament in this repository.",
        "limitation_or_rejection": "A namespace is not evidence; point-in-time sector membership and an emergence definition are missing.",
        "next_action": "Potentially valuable only after feature semantics and as-of data are frozen. Keep separate from canonical price momentum.",
        "value_rank": 14,
        "source": "docs/ARCHITECTURE.md",
    },
    {
        "id": "HYP-015",
        "hypothesis": "Diversified futures / macro time-series trend",
        "family": "Time-series trend",
        "study": "Backlog",
        "status": "untested_or_blocked",
        "what_was_tested": "Not tested; the repository contains US-listed daily ticker history rather than a continuous futures and FX panel.",
        "evidence": "No local result.",
        "limitation_or_rejection": "Required futures rolls, contract histories, collateral returns, and cross-asset execution data are absent.",
        "next_action": "High conceptual value but a different data project. Do not infer its validity from the stock-only results.",
        "value_rank": 15,
        "source": "session_0903.md",
    },
    {
        "id": "HYP-016",
        "hypothesis": "Options and GEX alpha",
        "family": "Derivatives",
        "study": "Backlog",
        "status": "untested_or_blocked",
        "what_was_tested": "Explicitly excluded from all valid AlphaSearch studies.",
        "evidence": "None in this repository.",
        "limitation_or_rejection": "Historical options/GEX coverage is incomplete.",
        "next_action": "Remain blocked until timestamp-complete, point-in-time option and GEX coverage passes a source-quality audit.",
        "value_rank": 16,
        "source": "docs/ARCHITECTURE.md",
    },
]


def _source(source_id: str, label: str, path: str) -> dict:
    return {
        "id": source_id,
        "query": {
            "engine": "file",
            "language": "json",
            "sql": f"SELECT * FROM read_json_auto('{path}');",
            "description": label,
            "tables_used": [path],
            "executed_at": GENERATED_AT,
        },
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    counts = Counter(item["status"] for item in HYPOTHESES)
    payload = {
        "generated_at": GENERATED_AT,
        "taxonomy": STATUS_LABELS,
        "counts": dict(counts),
        "hypotheses": HYPOTHESES,
        "scope_note": "Failed proof means not justified for promotion or repetition as tested; it does not prove the population effect is exactly zero.",
    }
    (OUT / "hypothesis_index.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False))

    continuing = [item for item in HYPOTHESES if item["status"] in {"continue_signal_only", "priority_next_untested", "research_only"}]
    rejected = [item for item in HYPOTHESES if item["status"] == "rejected_as_tested"]
    backlog = [item for item in HYPOTHESES if item["status"] == "untested_or_blocked"]

    def table_rows(items: list[dict]) -> str:
        return "\n".join(
            f"| {item['id']} | {item['hypothesis']} | {STATUS_LABELS[item['status']]} | {item['evidence']} | {item['next_action']} |"
            for item in items
        )

    markdown = f"""# Alpha Hypothesis Index

Updated: {GENERATED_AT[:10]}

## Executive Summary

- **Continue one signal, not one finished strategy.** Canonical 12-minus-1
  momentum has the strongest evidence: positive IC, a positive whole-date
  interval, and performance above SPY and all matched controls. Its exact
  portfolio and both tested risk overlays failed complete strategy gates.
- **Keep two random-search effects only as research watchlist items.** Low
  volatility and the low-range/weak-winner composite showed nontrivial raw
  structure, but failed multiple-testing defenses. Multi-horizon momentum is
  also parked because choosing it after viewing 2024 would be biased.
- **Reject eight implementations as tested.** The 15% volatility overlay and
  standalone SPY/SMA200 timing now join the six earlier implementations that
  did not establish their claimed edge or solve the stated portfolio problem.
- **Do not confuse untested with rejected.** RSI, emergence/sector relative
  strength, diversified futures trend, and options/GEX have no valid local
  test. Options/GEX and several point-in-time features are data-blocked.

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
{table_rows(continuing)}

## Already Tried and Rejected as Tested

| ID | Hypothesis | Status | Evidence | Permissible next action |
|---|---|---|---|---|
{table_rows(rejected)}

These are not claims that the true population effect is mathematically zero.
They mean the tested implementation supplied no decision-grade edge or failed
the problem it was supposed to solve. Repeating the same dates, grammar,
lookbacks, or thresholds would be outcome-driven research.

## Untested or Data-Blocked Backlog

| ID | Hypothesis | Status | Evidence | Permissible next action |
|---|---|---|---|---|
{table_rows(backlog)}

## Recommended Research Order

1. **Preserve 12-minus-1 momentum as a signal, not a finished strategy.** Both
   tested risk overlays reduced drawdown but sacrificed too much return and did
   not improve risk efficiency.
2. **Do not tune the failed overlays on exposed 2022-2024 data.** Keep the
   prospective engine dormant unless new evidence changes its expected value.
3. **If funding one new equity study, use genuinely point-in-time features.** The low-range/
   weak-winner composite has the best statistical evidence among the rejected
   random-search representatives, but it needs a fresh sample and leg-by-leg
   falsification.
4. **Do not spend the next budget on more formula breadth.** The current broad
   grammar produced many redundant low-volatility transforms and more
   sign-positive formulas under null controls than under real data.

## Full Audit Detail

Each record below preserves what was tested, why it is or is not valuable, and
what is allowed next.

"""
    for item in HYPOTHESES:
        markdown += f"""### {item['id']} — {item['hypothesis']}

- **Family / study:** {item['family']} / {item['study']}
- **Status:** {STATUS_LABELS[item['status']]}
- **Tested:** {item['what_was_tested']}
- **Evidence:** {item['evidence']}
- **Why not promoted:** {item['limitation_or_rejection']}
- **Next allowed action:** {item['next_action']}
- **Evidence source:** `{item['source']}`

"""
    markdown += """## Governance Rule

This index records decision status, not marketing labels. A failed gate cannot
be overridden by a good return, and an untested namespace cannot be described
as an edge. Any reopened item needs a new numbered plan, a frozen mechanism and
falsifiers, a non-overlapping evidence period or genuinely new point-in-time
information, matched controls where search is involved, and a capital-ledger
test before deployment discussion. No live trading is authorized.
"""
    (ROOT / "docs/HYPOTHESIS_INDEX.md").write_text(markdown)

    status_rows = [
        {
            "status": STATUS_LABELS[key],
            "hypothesis_count": counts.get(key, 0),
            "meaning": {
                "continue_signal_only": "Positive evidence; new point-in-time feature study allowed",
                "priority_next_untested": "Frozen next protocol; no outcome yet",
                "research_only": "Interesting but not promotion-grade",
                "rejected_as_tested": "Do not repeat or promote unchanged",
                "untested_or_blocked": "No valid local conclusion",
            }[key],
        }
        for key in STATUS_LABELS
    ]
    index_rows = [
        {
            "id": item["id"],
            "hypothesis": item["hypothesis"],
            "family": item["family"],
            "status": STATUS_LABELS[item["status"]],
            "evidence": item["evidence"],
            "next_action": item["next_action"],
            "value_rank": item["value_rank"],
            "study": item["study"],
            "source_path": item["source"],
        }
        for item in HYPOTHESES
    ]
    source_path = "artifacts/hypothesis_index/hypothesis_index.json"
    source = _source("hypothesis_registry", "Loads the reviewed hypothesis registry compiled from AlphaSearch01–04 and AlphaStrategy01–02 plans, reports, and machine decisions.", source_path)
    artifact = {
        "surface": "report",
        "manifest": {
            "version": 1,
            "surface": "report",
            "title": "Alpha Hypothesis Index",
            "description": "What has value, what was rejected, and what remains untested.",
            "generatedAt": GENERATED_AT,
            "charts": [{
                "id": "status_chart",
                "title": "Hypotheses by current disposition",
                "subtitle": "Only one signal has positive continuation evidence; most items are rejected as tested or remain untested.",
                "type": "bar",
                "dataset": "status_counts",
                "sourceId": "hypothesis_registry",
                "valueFormat": "integer",
                "encodings": {
                    "x": {"field": "status", "type": "nominal", "label": "Disposition"},
                    "y": {"field": "hypothesis_count", "type": "quantitative", "label": "Hypotheses"},
                    "tooltip": [{"field": "meaning", "type": "nominal", "label": "Meaning"}],
                },
            }],
            "tables": [
                {
                    "id": "priority_table",
                    "title": "Highest-value research directions",
                    "subtitle": "Rank reflects actionability and evidence, not permission to trade.",
                    "dataset": "priority_hypotheses",
                    "sourceId": "hypothesis_registry",
                    "columns": [
                        {"field": "id", "label": "ID", "type": "text"},
                        {"field": "hypothesis", "label": "Hypothesis", "type": "text"},
                        {"field": "status", "label": "Status", "type": "text"},
                        {"field": "next_action", "label": "Next allowed action", "type": "text"},
                    ],
                },
                {
                    "id": "rejected_table",
                    "title": "Rejected implementations",
                    "subtitle": "These should not be repeated unchanged on the same evidence period.",
                    "dataset": "rejected_hypotheses",
                    "sourceId": "hypothesis_registry",
                    "columns": [
                        {"field": "id", "label": "ID", "type": "text"},
                        {"field": "hypothesis", "label": "Hypothesis", "type": "text"},
                        {"field": "evidence", "label": "Evidence", "type": "text"},
                    ],
                },
            ],
            "sources": [{"id": "hypothesis_registry", "label": "Reviewed AlphaSearch hypothesis registry", "path": source_path}],
            "blocks": [
                {"id": "title", "type": "markdown", "body": "# Alpha Hypothesis Index"},
                {"id": "executive_summary", "type": "markdown", "sourceId": "hypothesis_registry", "body": "## Executive Summary\n\n- **Continue canonical 12–1 momentum only as a signal.** It has positive IC and control evidence, but the original portfolio and both tested risk overlays failed complete strategy gates.\n- **The 15% volatility overlay is rejected as tested.** It cut drawdown materially but retained only 47.3% of 2024 unscaled return and did not improve Sharpe.\n- **Standalone monthly SPY/SMA200 timing is also rejected as tested.** It reduced drawdown but retained only 59.5% of buy-and-hold return and ranked at the 50th percentile of timing controls.\n- **Eight implementations are now rejected as tested; four directions remain untested or data-blocked.**"},
                {"id": "classification", "type": "markdown", "body": "## Current research portfolio\n\nThe registry separates evidence from action. A positive raw IC can remain research-only after multiple-testing failure; a profitable portfolio can still fail risk gates; and an untested namespace has no empirical status."},
                {"id": "status_chart_block", "type": "chart", "chartId": "status_chart"},
                {"id": "priority_intro", "type": "markdown", "body": "## What has value to continue\n\nPreserve the successful 12–1 rank as predictive evidence, not a finished portfolio. The failed overlays should not be tuned on the same dates. Low-volatility, volatility/range, and multi-horizon results remain watchlist material only."},
                {"id": "priority_table_block", "type": "table", "tableId": "priority_table"},
                {"id": "rejected_intro", "type": "markdown", "body": "## What is closed as tested\n\nThese implementations did not establish their claimed edge or did not solve the stated problem. They may be reopened only with a materially different mechanism, target, or point-in-time dataset—not a new seed or tuned lookback."},
                {"id": "rejected_table_block", "type": "table", "tableId": "rejected_table"},
                {"id": "next_steps", "type": "markdown", "body": "## Recommended next steps\n\n1. Stop tuning the 15% volatility and SPY/SMA200 overlays on exposed dates.\n2. Preserve 12–1 momentum as a feature for a future point-in-time multivariate ranker, not as a standalone strategy claim.\n3. Build the next evidence period or genuinely new feature layer before further equity search.\n4. Keep diversified futures trend as the strongest conceptually different trend direction when its data become available."},
                {"id": "questions", "type": "markdown", "body": "## Further questions\n\n- Can listing and delisting histories be sourced point-in-time from the existing data provider?\n- Should the next data expansion prioritize security-master quality or a separate diversified-futures trend panel?\n- What prospective observation duration is acceptable if the required below-SMA200 market state is slow to occur?"},
                {"id": "caveats", "type": "markdown", "body": "## Caveats and assumptions\n\n‘Rejected as tested’ means no decision-grade edge was established under the frozen implementation; it does not prove the true effect is exactly zero. ‘Research-only’ cannot be promoted. ‘Untested’ cannot be inferred from adjacent strategies. All results remain offline and shadow-only, with no live trading authorization."},
            ],
        },
        "snapshot": {
            "version": 1,
            "generatedAt": GENERATED_AT,
            "status": "ready",
            "datasets": {
                "status_counts": status_rows,
                "priority_hypotheses": [
                    row
                    for row in index_rows
                    if row["status"]
                    in {
                        STATUS_LABELS["continue_signal_only"],
                        STATUS_LABELS["research_only"],
                    }
                ][:5],
                "rejected_hypotheses": [row for row in index_rows if row["status"] == STATUS_LABELS["rejected_as_tested"]],
            },
        },
        "sources": [source],
    }
    (OUT / "artifact.json").write_text(json.dumps(artifact, indent=2, ensure_ascii=False))
    (OUT / "source_notes.md").write_text(
        "# Hypothesis index source notes\n\n"
        "The registry was compiled from the AlphaSearch01–04 and AlphaStrategy01–02 "
        "frozen plans, final reports, "
        "and machine decisions. The status chart counts the five mutually exclusive "
        "dispositions. Tables retain evidence source paths for audit. The full detailed "
        "record is in `docs/HYPOTHESIS_INDEX.md`; `artifact.json` is the bounded visual report.\n"
    )


if __name__ == "__main__":
    main()
