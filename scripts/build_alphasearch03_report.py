"""Build the durable AlphaSearch03 Markdown and portable-report input.

The script reads only persisted AlphaSearch03 stage-one artifacts. It does not
read 2025 source data and cannot alter the immutable experiment ledger.
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path

import numpy as np
import polars as pl


ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "artifacts/alphasearch03/stage_one"
REPORT_DIR = ROOT / "artifacts/alphasearch03/report"
GENERATED_AT = "2026-09-03T20:40:55Z"


def _pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def _source(source_id: str, label: str, path: str, sql: str, description: str) -> dict:
    return {
        "id": source_id,
        "query": {
            "engine": "duckdb",
            "language": "sql",
            "sql": sql,
            "description": description,
            "tables_used": [path],
            "executed_at": GENERATED_AT,
        },
    }


def _validation_paths() -> list[dict]:
    start = date(2024, 1, 2)
    primary = (
        pl.read_parquet(STAGE / "daily_capital_paths.parquet")
        .filter(pl.col("arm") == "mom_12_1")
        .select("trade_date", "equity")
        .sort("trade_date")
    )
    benchmark = pl.read_parquet(STAGE / "benchmark_path.parquet").sort("trade_date")
    rows: list[dict] = []
    for label, frame in (("12–1 momentum", primary), ("SPY", benchmark)):
        baseline_rows = frame.filter(pl.col("trade_date") < start).tail(1)
        baseline = float(baseline_rows["equity"][0]) if baseline_rows.height else 1.0
        current = frame.filter(pl.col("trade_date") >= start)
        equity = current["equity"].to_numpy() / baseline
        prior = np.r_[1.0, equity[:-1]]
        running_peak = np.maximum.accumulate(np.r_[1.0, equity])[1:]
        drawdown = equity / running_peak - 1.0
        daily_return = equity / prior - 1.0
        for observed_date, level, dd, ret in zip(
            current["trade_date"].to_list(), equity, drawdown, daily_return
        ):
            rows.append({
                "trade_date": observed_date.isoformat(),
                "strategy": label,
                "equity_index": float(level),
                "cumulative_return": float(level - 1.0),
                "drawdown": float(dd),
                "daily_return": float(ret),
                "period": "2024 validation",
            })
    return rows


def main() -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    summary = json.loads((STAGE / "stage_one_summary.json").read_text())
    metrics = pl.read_parquet(STAGE / "arm_metrics.parquet")
    validation = metrics.filter(pl.col("split") == "validation").sort(
        "total_return", descending=True
    )
    monthly_ic = pl.read_parquet(STAGE / "monthly_ic.parquet").sort("signal_date")

    labels = {
        "mom_12_1": "12–1 momentum",
        "mom_12_1_above_sma200": "12–1 + SMA200",
        "multi_horizon": "Multi-horizon",
        "mom_6_1": "6–1 momentum",
        "breakout_126": "126-session breakout",
    }
    role = {
        "mom_12_1": "Primary",
        "mom_12_1_above_sma200": "Diagnostic",
        "multi_horizon": "Diagnostic",
        "mom_6_1": "Diagnostic",
        "breakout_126": "Diagnostic",
    }
    return_rows = [
        {
            "strategy": labels[row["arm"]],
            "role": role[row["arm"]],
            "split": "2024 validation",
            "total_return": float(row["total_return"]),
            "maximum_drawdown": float(row["maximum_drawdown"]),
            "annualized_volatility": float(row["annualized_volatility"]),
            "sharpe_zero_rf": float(row["sharpe_zero_rf"]),
            "monthly_hit_rate": float(row["monthly_hit_rate"]),
            "mean_membership_turnover": float(row["mean_membership_turnover"]),
        }
        for row in validation.iter_rows(named=True)
    ]
    spy = summary["benchmark_validation"]
    return_rows.extend([
        {
            "strategy": "SPY",
            "role": "Benchmark",
            "split": "2024 validation",
            "total_return": float(spy["total_return"]),
            "maximum_drawdown": float(spy["maximum_drawdown"]),
            "annualized_volatility": float(spy["annualized_volatility"]),
            "sharpe_zero_rf": float(spy["sharpe_zero_rf"]),
            "monthly_hit_rate": float(spy["monthly_hit_rate"]),
            "mean_membership_turnover": None,
        },
        {
            "strategy": "Random controls p95",
            "role": "Control threshold",
            "split": "2024 validation",
            "total_return": float(summary["controls"]["validation_return_p95"]),
            "maximum_drawdown": None,
            "annualized_volatility": None,
            "sharpe_zero_rf": None,
            "monthly_hit_rate": None,
            "mean_membership_turnover": None,
        },
    ])
    chart_labels = {
        "12–1 momentum": "12–1",
        "12–1 + SMA200": "12–1 + SMA",
        "Multi-horizon": "Multi",
        "6–1 momentum": "6–1",
        "126-session breakout": "Breakout",
        "SPY": "SPY",
        "Random controls p95": "Control p95",
    }
    for row in return_rows:
        row["chart_label"] = chart_labels[row["strategy"]]
    return_rows.sort(key=lambda row: row["total_return"], reverse=True)

    ic_rows = [
        {
            "signal_date": row["signal_date"].isoformat(),
            "ic": float(row["ic"]),
            "eligible_names": int(row["names"]),
            "direction": "Positive" if row["ic"] > 0 else "Non-positive",
            "horizon": "21-session next-open",
        }
        for row in monthly_ic.iter_rows(named=True)
    ]

    gate_definitions = [
        ("Source quality", "Unique keys, exact SPY calendar, coverage thresholds", "quality_passed"),
        ("Eligible universe", "Mean eligible names at least 500", "mean_candidates_at_least_minimum"),
        ("Execution coverage", "Missing entry/exit slots at most 1%", "missing_entry_or_exit_fraction_at_most_maximum"),
        ("Mean rank IC", "Mean monthly IC above zero", "mean_ic_positive"),
        ("IC uncertainty", "Whole-date bootstrap lower 95% bound above zero", "ic_bootstrap_lower_positive"),
        ("Net profitability", "Net 2024 return above zero", "net_return_positive"),
        ("Return versus SPY", "Net 2024 return above SPY", "excess_return_vs_spy_positive"),
        ("Drawdown versus SPY", "Marked maximum drawdown no worse than SPY", "maximum_drawdown_no_worse_than_spy"),
        ("Matched controls", "Return at or above 95th percentile", "control_percentile_at_least_95"),
    ]
    observed = {
        "Source quality": "0 duplicate keys; exact SPY calendar",
        "Eligible universe": f"{summary['quality']['validation_mean_candidates']:.0f} names/month",
        "Execution coverage": _pct(summary["primary_validation_exception_summary"]["missing_entry_or_exit_fraction"], 3),
        "Mean rank IC": f"{summary['primary_ic']['mean_ic']:.4f}",
        "IC uncertainty": f"lower 95% = {summary['primary_ic']['bootstrap_lower_95']:.4f}",
        "Net profitability": _pct(summary["primary_validation"]["total_return"]),
        "Return versus SPY": f"{_pct(summary['primary_validation']['total_return'])} vs {_pct(spy['total_return'])}",
        "Drawdown versus SPY": f"{_pct(summary['primary_validation']['maximum_drawdown'])} vs {_pct(spy['maximum_drawdown'])}",
        "Matched controls": f"100th percentile; p95 = {_pct(summary['controls']['validation_return_p95'])}",
    }
    gate_rows = [
        {
            "gate": name,
            "criterion": criterion,
            "observed": observed[name],
            "status": "Pass" if summary["gates"][key] else "Fail",
        }
        for name, criterion, key in gate_definitions
    ]

    primary = summary["primary_validation"]
    exceptions = summary["primary_validation_exception_summary"]
    ic = summary["primary_ic"]
    executive = (
        "## Executive Summary\n\n"
        f"- **Canonical stock momentum showed a 2024 edge, but it is not ready for use.** "
        f"The frozen 12–1 momentum portfolio returned **{_pct(primary['total_return'])} net** "
        f"versus **{_pct(spy['total_return'])} for SPY** and exceeded all 200 matched random-selection controls.\n"
        f"- **Risk failed the predeclared standard.** Maximum drawdown was "
        f"**{_pct(primary['maximum_drawdown'])}**, more than twice SPY's "
        f"**{_pct(spy['maximum_drawdown'])}**; execution exceptions were "
        f"**{_pct(exceptions['missing_entry_or_exit_fraction'], 3)}**, just above the 1% ceiling.\n"
        f"- **The ranking signal was positive.** Mean monthly cross-sectional IC was "
        f"**{ic['mean_ic']:.4f}** across {ic['signal_dates']} evaluable dates, with a "
        f"whole-date bootstrap 95% interval of **[{ic['bootstrap_lower_95']:.4f}, "
        f"{ic['bootstrap_upper_95']:.4f}]**.\n"
        "- **Decision: stop before 2025.** The all-gates rule failed, so the 2025 file "
        "was not opened by this study. No live trading or production change is authorized."
    )

    sources = [
        _source(
            "stage_summary", "AlphaSearch03 stage-one decision",
            "artifacts/alphasearch03/stage_one/stage_one_summary.json",
            "SELECT * FROM read_json_auto('artifacts/alphasearch03/stage_one/stage_one_summary.json');",
            "Loads the frozen 2024 gate decision, primary metrics, control threshold, IC interval, and quality record.",
        ),
        _source(
            "arm_metrics", "AlphaSearch03 fixed-arm metrics",
            "artifacts/alphasearch03/stage_one/arm_metrics.parquet",
            "SELECT * FROM read_parquet('artifacts/alphasearch03/stage_one/arm_metrics.parquet') WHERE split = 'validation';",
            "Loads 2024 net performance and risk metrics for the five predeclared arms.",
        ),
        _source(
            "capital_paths", "AlphaSearch03 daily marked paths",
            "artifacts/alphasearch03/stage_one/daily_capital_paths.parquet",
            "SELECT trade_date, arm, equity FROM read_parquet('artifacts/alphasearch03/stage_one/daily_capital_paths.parquet') WHERE arm = 'mom_12_1' AND trade_date BETWEEN DATE '2024-01-02' AND DATE '2024-12-31';",
            "Loads the daily marked primary path; the report normalizes it and the separately persisted SPY path to the 2024 starting equity.",
        ),
        _source(
            "monthly_ic", "AlphaSearch03 monthly IC",
            "artifacts/alphasearch03/stage_one/monthly_ic.parquet",
            "SELECT * FROM read_parquet('artifacts/alphasearch03/stage_one/monthly_ic.parquet') ORDER BY signal_date;",
            "Loads each evaluable 2024 month-end Spearman IC and eligible-name count.",
        ),
        _source(
            "experiment_ledger", "AlphaSearch03 immutable experiment ledger",
            "artifacts/alphasearch03/stage_one/experiments.sqlite",
            "SELECT event_type, count(*) AS events, count(DISTINCT trial_id) AS trials FROM experiment_events GROUP BY event_type ORDER BY event_type;",
            "Audits registration and terminal-event counts for every fixed arm and matched control.",
        ),
    ]
    manifest_sources = [
        {"id": source["id"], "label": next(item[1] for item in [
            ("stage_summary", "Stage-one decision"),
            ("arm_metrics", "Fixed-arm metrics"),
            ("capital_paths", "Daily capital paths"),
            ("monthly_ic", "Monthly IC"),
            ("experiment_ledger", "Experiment ledger"),
        ] if item[0] == source["id"]), "path": source["query"]["tables_used"][0]}
        for source in sources
    ]

    artifact = {
        "surface": "report",
        "manifest": {
            "version": 1,
            "surface": "report",
            "title": "AlphaSearch03 — Canonical Trend Study",
            "description": "Frozen 2024 validation of a long-only 12–1 momentum portfolio with matched controls.",
            "generatedAt": GENERATED_AT,
            "charts": [
                {
                    "id": "return_comparison",
                    "title": "2024 net return by strategy",
                    "subtitle": "The primary arm led, while its risk profile failed the frozen drawdown gate.",
                    "type": "bar",
                    "dataset": "return_comparison",
                    "sourceId": "arm_metrics",
                    "valueFormat": "percent",
                    "encodings": {
                        "x": {"field": "chart_label", "type": "nominal", "label": "Strategy"},
                        "y": {"field": "total_return", "type": "quantitative", "label": "Net return"},
                        "color": {"field": "role", "type": "nominal", "label": "Role"},
                        "tooltip": [
                            {"field": "maximum_drawdown", "type": "quantitative", "label": "Maximum drawdown", "format": "percent"},
                            {"field": "sharpe_zero_rf", "type": "quantitative", "label": "Sharpe (0% RF)", "format": "decimal"},
                        ],
                    },
                },
                {
                    "id": "capital_path",
                    "title": "2024 cumulative return path",
                    "subtitle": "Daily marks reveal substantially deeper losses for the momentum portfolio than for SPY.",
                    "type": "line",
                    "dataset": "capital_path",
                    "sourceId": "capital_paths",
                    "valueFormat": "percent",
                    "encodings": {
                        "x": {"field": "trade_date", "type": "temporal", "label": "Date"},
                        "y": {"field": "cumulative_return", "type": "quantitative", "label": "Cumulative return"},
                        "color": {"field": "strategy", "type": "nominal", "label": "Strategy"},
                        "tooltip": [
                            {"field": "drawdown", "type": "quantitative", "label": "Drawdown", "format": "percent"},
                            {"field": "daily_return", "type": "quantitative", "label": "Daily return", "format": "percent"},
                        ],
                    },
                },
                {
                    "id": "monthly_ic_chart",
                    "title": "Monthly 21-session rank IC",
                    "subtitle": "Seven of ten evaluable month-ends were positive; the whole-date confidence bound remained above zero.",
                    "type": "bar",
                    "dataset": "monthly_ic",
                    "sourceId": "monthly_ic",
                    "valueFormat": "decimal",
                    "encodings": {
                        "x": {"field": "signal_date", "type": "temporal", "label": "Signal date"},
                        "y": {"field": "ic", "type": "quantitative", "label": "Spearman IC"},
                        "tooltip": [
                            {"field": "eligible_names", "type": "quantitative", "label": "Eligible names", "format": "integer"},
                            {"field": "direction", "type": "nominal", "label": "Direction"},
                        ],
                    },
                },
            ],
            "tables": [],
            "sources": manifest_sources,
            "blocks": [
                {"id": "title", "type": "markdown", "body": "# AlphaSearch03 — Canonical Trend Study"},
                {"id": "executive_summary", "type": "markdown", "sourceId": "stage_summary", "body": executive},
                {"id": "gate_intro", "type": "markdown", "sourceId": "stage_summary", "body": "## What passed and what failed\n\nThe return, IC, universe, and matched-control tests passed. The study nevertheless stops because its risk and execution-quality conditions were conjunctive: **one failure is enough to prevent the next stage**."},
                {"id": "return_context", "type": "markdown", "sourceId": "stage_summary", "body": "## Strong return, weak risk efficiency\n\nThe primary arm beat SPY by **12.2 percentage points**, but did so with roughly **2.6× SPY's annualized volatility** and a lower zero-rate Sharpe ratio (**1.10 versus 1.72**). Profitability alone is therefore not sufficient evidence of a better portfolio."},
                {"id": "return_chart_block", "type": "chart", "chartId": "return_comparison"},
                {"id": "path_chart_block", "type": "chart", "chartId": "capital_path"},
                {"id": "prediction_context", "type": "markdown", "sourceId": "stage_summary", "body": "## The score predicted relative returns\n\nThe positive mean IC and positive whole-date bootstrap lower bound indicate that higher 12–1 ranks tended to precede higher next-open returns in 2024. This separates signal prediction from monetization: the ranking worked, but the resulting concentrated equal-weight portfolio still had unacceptable drawdown under the frozen contract."},
                {"id": "ic_chart_block", "type": "chart", "chartId": "monthly_ic_chart"},
                {"id": "economic_review", "type": "markdown", "body": "## Economic logic and falsifiers\n\nThe mechanism remains plausible: gradual information diffusion, slow institutional repositioning, and investor underreaction can produce persistent relative trends. The one-month skip reduces contamination from short-term reversal.\n\nThe result would be weakened if the edge disappears after realistic rebalancing costs, is driven by unresolved delisting/corporate-action marks, cannot survive a market-state change, or requires choosing a diagnostic arm after seeing its result. Here, the missing-price and drawdown failures are already material falsifiers of **portfolio readiness**, even though they do not erase the positive predictive signal."},
                {"id": "limitations", "type": "markdown", "sourceId": "stage_summary", "body": "## Data quality and limitations\n\nThe panel had **12.52 million** source rows, zero duplicate ticker-date keys, an exact SPY session calendar, and about **2,265** eligible names per 2024 signal date. It excluded 180 invalid OHLCV rows. However, security type and exchange are unavailable, so the universe can include ETFs and other listed products. Adjusted-price and delisting cash-flow semantics are not independently certified; 13 of 1,200 validation position slots had a missing entry or exit. Membership-only costs understate drift rebalancing, and the available pre-contextual history covers too few regimes for deployment-grade confidence."},
                {"id": "recommendations", "type": "markdown", "body": "## Recommendation and next step\n\n1. **Do not open 2025 for this study and do not trade the result.** Preserve the failed gate as the decision.\n2. **Freeze a separate prospective risk-managed trend study.** Keep the 12–1 stock rank unchanged, add only a predeclared market-risk exposure rule, and track it beside the unmodified primary benchmark.\n3. **Begin proof on genuinely new dates.** Historical 2024–2026 outcomes are already exposed across these projects; they may be used for implementation diagnostics, not promotion.\n4. **Repair data semantics before any capital claim.** Add point-in-time security type, delisting/cash-merger treatment, and a fuller turnover/cost model.\n5. **Require a long shadow record.** Promotion should wait for at least 18 monthly rebalances with both favorable and unfavorable market conditions, plus the same IC, drawdown, control, cost, and capacity checks."},
            ],
        },
        "snapshot": {
            "version": 1,
            "generatedAt": GENERATED_AT,
            "status": "ready",
            "datasets": {
                "return_comparison": return_rows,
                "capital_path": _validation_paths(),
                "monthly_ic": ic_rows,
                "gate_results": gate_rows,
            },
        },
        "sources": sources,
    }
    (REPORT_DIR / "artifact.json").write_text(json.dumps(artifact, indent=2, ensure_ascii=False))

    arm_lines = [
        f"| {row['strategy']} | {row['role']} | {_pct(row['total_return'])} | "
        f"{_pct(row['maximum_drawdown']) if row['maximum_drawdown'] is not None else 'n/a'} | "
        f"{row['sharpe_zero_rf']:.2f}" if row["sharpe_zero_rf"] is not None else
        f"| {row['strategy']} | {row['role']} | {_pct(row['total_return'])} | n/a | n/a"
        for row in return_rows
    ]
    gate_lines = [
        f"| {row['gate']} | {row['observed']} | **{row['status']}** |" for row in gate_rows
    ]
    markdown = f"""# AlphaSearch03: Canonical Trend Portfolio Report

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

The primary portfolio returned **{_pct(primary['total_return'])} net** versus
**{_pct(spy['total_return'])} for SPY**. Mean monthly IC was **{ic['mean_ic']:.4f}**
and its whole-date bootstrap 95% interval was
**[{ic['bootstrap_lower_95']:.4f}, {ic['bootstrap_upper_95']:.4f}]**. The primary
return exceeded every matched random control; their 95th percentile was
**{_pct(summary['controls']['validation_return_p95'])}**.

This is genuine positive evidence for the trend ranking in 2024, not a failed
search for any edge. It is also not decision-grade portfolio evidence. Maximum
drawdown was **{_pct(primary['maximum_drawdown'])}** versus **{_pct(spy['maximum_drawdown'])}**
for SPY, annualized volatility was **{_pct(primary['annualized_volatility'])}**
versus **{_pct(spy['annualized_volatility'])}**, and the zero-rate Sharpe ratio was
**{primary['sharpe_zero_rf']:.2f}** versus **{spy['sharpe_zero_rf']:.2f}**.

## Frozen gate results

| Gate | Observed | Status |
|---|---:|:---:|
{chr(10).join(gate_lines)}

Because the gate is conjunctive, either failure is sufficient to stop. The
drawdown failure is economically large; the missing-price failure is narrow but
also warns that corporate-action/delisting handling is incomplete.

## Fixed-arm diagnostics

| Strategy | Role | Net return | Max drawdown | Sharpe |
|---|---|---:|---:|---:|
{chr(10).join(arm_lines)}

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
- Average 2024 candidate count: {summary['quality']['validation_mean_candidates']:.1f}.
- Validation execution exceptions: {exceptions['missing_entries']} missing entry
  and {exceptions['missing_exits']} missing exits across {exceptions['position_slots']}
  slots ({_pct(exceptions['missing_entry_or_exit_fraction'], 3)}).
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
- Config hash: `{summary['config_hash']}`
- Implementation hash: `{summary['implementation_hash']}`

Two invalidated intermediate replays are preserved under
`artifacts/alphasearch03/stage_one_invalid_*`. They exposed bookkeeping defects
during audit and are excluded from every conclusion above.
"""
    (ROOT / "docs/alphasearch03_canonical_trend_report.md").write_text(markdown)

    source_notes = """# AlphaSearch03 report source notes

## Chart map

- `return_comparison`: 2024 validation metrics from `arm_metrics.parquet`, plus
  SPY and the matched-control p95 carried from `stage_one_summary.json`.
- `capital_path`: daily primary and SPY equity normalized to their last mark
  before 2024; cumulative return, drawdown, and daily return are retained.
- `monthly_ic`: every evaluable 2024 month-end IC from `monthly_ic.parquet`, with
  eligible-name count and direction retained.

## Trust and boundaries

- The report uses only the persisted stage-one outputs built from 2021–2024.
- The 2025 source file was not opened or used by AlphaSearch03.
- The output is research-only and contains no broker or live-trading path.
- Source paths in `artifact.json` are repository-relative for safe portability.
"""
    (REPORT_DIR / "source_notes.md").write_text(source_notes)


if __name__ == "__main__":
    main()
