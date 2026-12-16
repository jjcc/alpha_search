#!/usr/bin/env python3
"""Build the bounded MCP report artifact for the completed strategy diagnostics."""
from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path

import polars as pl


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/strategy_extraction/report"


def main() -> None:
    generated = datetime.now(UTC).isoformat()
    first = json.loads((ROOT / "artifacts/alphastrategy01/diagnostic/summary.json").read_text())
    second = json.loads((ROOT / "artifacts/alphastrategy02/diagnostic/summary.json").read_text())
    first_metrics = pl.read_parquet(ROOT / "artifacts/alphastrategy01/diagnostic/strategy_metrics.parquet")
    second_yearly = pl.read_parquet(ROOT / "artifacts/alphastrategy02/diagnostic/yearly_metrics.parquet")

    comparison = (
        first_metrics.filter(pl.col("split") == "validation")
        .select(
            pl.col("strategy").replace(
                {
                    "scaled_10bps": "Scaled momentum, 10 bps",
                    "scaled_25bps": "Scaled momentum, 25 bps",
                    "unscaled_10bps": "Unscaled momentum, 10 bps",
                    "spy_10bps": "SPY buy-and-hold",
                }
            ).alias("strategy"),
            "total_return",
            "annualized_volatility",
            "maximum_drawdown",
            "sharpe_zero_rf",
            "monthly_hit_rate",
        )
        .to_dicts()
    )
    risk_rows = []
    for row in comparison:
        for metric, value in (
            ("Annualized volatility", row["annualized_volatility"]),
            ("Maximum drawdown magnitude", abs(row["maximum_drawdown"])),
        ):
            risk_rows.append(
                {
                    "strategy": row["strategy"],
                    "metric": metric,
                    "value": value,
                    "total_return": row["total_return"],
                    "sharpe_zero_rf": row["sharpe_zero_rf"],
                }
            )
    yearly_rows = (
        second_yearly.select(
            pl.col("strategy").replace(
                {
                    "spy_sma200": "SPY/SMA200",
                    "spy_sma200_stress": "SPY/SMA200, 25 bps",
                    "spy_buy_hold": "SPY buy-and-hold",
                }
            ).alias("strategy"),
            pl.col("year").cast(pl.String),
            "total_return",
            "annualized_volatility",
            "maximum_drawdown",
            "sharpe_zero_rf",
        ).to_dicts()
    )
    control_rows = [
        {
            "study": "15% scaled momentum",
            "series": "Observed",
            "return": first["primary_validation"]["total_return"],
            "percentile": first["control_percentile"],
            "controls": first["control_count"],
        },
        {
            "study": "15% scaled momentum",
            "series": "Control p95",
            "return": first["control_validation_return_p95"],
            "percentile": first["control_percentile"],
            "controls": first["control_count"],
        },
        {
            "study": "SPY/SMA200 timing",
            "series": "Observed",
            "return": second["primary"]["total_return"],
            "percentile": second["control_percentile"],
            "controls": second["control_count"],
        },
        {
            "study": "SPY/SMA200 timing",
            "series": "Control p95",
            "return": second["control_return_p95"],
            "percentile": second["control_percentile"],
            "controls": second["control_count"],
        },
    ]
    gate_rows = []
    for study, summary in (("AlphaStrategy01", first), ("AlphaStrategy02", second)):
        for gate, passed in summary["gates"].items():
            if gate == "passed":
                continue
            gate_rows.append(
                {
                    "study": study,
                    "gate": gate.replace("_", " "),
                    "status": "Pass" if passed else "Fail",
                    "passed": int(passed),
                }
            )

    sources = [
        {
            "id": "strategy01",
            "label": "AlphaStrategy01 corrected machine summary",
            "path": "artifacts/alphastrategy01/diagnostic/summary.json",
            "query": {
                "language": "sql",
                "engine": "duckdb",
                "sql": "SELECT strategy, total_return, annualized_volatility, maximum_drawdown, sharpe_zero_rf, monthly_hit_rate FROM read_parquet('artifacts/alphastrategy01/diagnostic/strategy_metrics.parquet') WHERE split = 'validation' ORDER BY strategy",
                "description": "Loads the four validation implementations used in the 2024 return and risk comparisons.",
                "tables_used": ["artifacts/alphastrategy01/diagnostic/strategy_metrics.parquet"],
                "filters": ["split = validation"],
                "metric_definitions": ["total_return = ending capital / starting capital - 1", "annualized_volatility = daily return standard deviation times square root of 252", "maximum_drawdown = minimum capital / prior peak - 1"],
            },
        },
        {
            "id": "strategy02",
            "label": "AlphaStrategy02 machine summary",
            "path": "artifacts/alphastrategy02/diagnostic/summary.json",
            "query": {
                "language": "sql",
                "engine": "duckdb",
                "sql": "SELECT strategy, CAST(year AS VARCHAR) AS year, total_return, annualized_volatility, maximum_drawdown, sharpe_zero_rf FROM read_parquet('artifacts/alphastrategy02/diagnostic/yearly_metrics.parquet') ORDER BY year, strategy",
                "description": "Loads annual SPY timing and buy-and-hold metrics from the fixed diagnostic.",
                "tables_used": ["artifacts/alphastrategy02/diagnostic/yearly_metrics.parquet"],
                "metric_definitions": ["total_return = ending capital / starting capital - 1", "2022 begins on 2022-06-01"],
            },
        },
        {
            "id": "alpha03",
            "label": "AlphaSearch03 canonical momentum report",
            "path": "docs/alphasearch03_canonical_trend_report.md",
        },
        {
            "id": "combined",
            "label": "Reviewed combined trend-strategy extraction report",
            "path": "docs/trend_strategy_extraction_report.md",
        },
        {
            "id": "controls",
            "label": "Cross-study matched-control comparison",
            "path": "artifacts/strategy_extraction/report/control_comparison.parquet",
            "query": {
                "language": "sql",
                "engine": "duckdb",
                "sql": "SELECT study, series, return, percentile, controls FROM read_parquet('artifacts/strategy_extraction/report/control_comparison.parquet') ORDER BY study, series",
                "description": "Loads observed returns and the matched-control 95th percentile for each study's own fixed window.",
                "tables_used": ["artifacts/strategy_extraction/report/control_comparison.parquet"],
                "metric_definitions": ["percentile = fraction of 200 matched controls whose return did not exceed the observed strategy"],
            },
        },
        {
            "id": "gates",
            "label": "Cross-study predeclared gate outcomes",
            "path": "artifacts/strategy_extraction/report/gates.parquet",
            "query": {
                "language": "sql",
                "engine": "duckdb",
                "sql": "SELECT study, gate, status FROM read_parquet('artifacts/strategy_extraction/report/gates.parquet') ORDER BY status, study, gate",
                "description": "Loads every predeclared component gate and its pass/fail result.",
                "tables_used": ["artifacts/strategy_extraction/report/gates.parquet"],
            },
        },
    ]
    artifact = {
        "surface": "report",
        "manifest": {
            "version": 1,
            "surface": "report",
            "title": "Trend Strategy Extraction",
            "description": "Two fixed risk overlays reduced drawdown but failed complete strategy gates.",
            "generatedAt": generated,
            "charts": [
                {
                    "id": "return_comparison",
                    "title": "2024 return by momentum implementation",
                    "subtitle": "Calendar 2024 net return after stated one-way costs.",
                    "type": "bar",
                    "dataset": "momentum_comparison",
                    "sourceId": "strategy01",
                    "valueFormat": "percent",
                    "encodings": {
                        "x": {"field": "strategy", "type": "nominal", "label": "Implementation"},
                        "y": {"field": "total_return", "type": "quantitative", "label": "Net return"},
                        "tooltip": [
                            {"field": "annualized_volatility", "type": "quantitative", "label": "Annualized volatility", "format": "percent"},
                            {"field": "maximum_drawdown", "type": "quantitative", "label": "Maximum drawdown", "format": "percent"},
                            {"field": "sharpe_zero_rf", "type": "quantitative", "label": "Sharpe"},
                        ],
                    },
                },
                {
                    "id": "risk_comparison",
                    "title": "2024 volatility and drawdown magnitude",
                    "subtitle": "Both are fractional magnitudes; volatility is annualized and drawdown is peak-to-trough.",
                    "type": "bar",
                    "dataset": "risk_comparison",
                    "sourceId": "strategy01",
                    "valueFormat": "percent",
                    "encodings": {
                        "x": {"field": "metric", "type": "nominal", "label": "Risk measure"},
                        "y": {"field": "value", "type": "quantitative", "label": "Magnitude"},
                        "color": {"field": "strategy", "type": "nominal", "label": "Implementation"},
                        "tooltip": [
                            {"field": "total_return", "type": "quantitative", "label": "Net return", "format": "percent"},
                            {"field": "sharpe_zero_rf", "type": "quantitative", "label": "Sharpe"},
                        ],
                    },
                },
                {
                    "id": "timing_yearly",
                    "title": "Annual return for SPY/SMA200 timing and buy-and-hold",
                    "subtitle": "The 2022 row begins June 1 after 200 source sessions became available.",
                    "type": "bar",
                    "dataset": "timing_yearly",
                    "sourceId": "strategy02",
                    "valueFormat": "percent",
                    "encodings": {
                        "x": {"field": "year", "type": "nominal", "label": "Year"},
                        "y": {"field": "total_return", "type": "quantitative", "label": "Net return"},
                        "color": {"field": "strategy", "type": "nominal", "label": "Implementation"},
                        "tooltip": [
                            {"field": "annualized_volatility", "type": "quantitative", "label": "Annualized volatility", "format": "percent"},
                            {"field": "maximum_drawdown", "type": "quantitative", "label": "Maximum drawdown", "format": "percent"},
                        ],
                    },
                },
                {
                    "id": "control_comparison",
                    "title": "Observed return and matched-control 95th percentile",
                    "subtitle": "Each study uses its own fixed window and 200 controls with matched in-study schedules and costs.",
                    "type": "bar",
                    "dataset": "control_comparison",
                    "sourceId": "controls",
                    "valueFormat": "percent",
                    "encodings": {
                        "x": {"field": "study", "type": "nominal", "label": "Study"},
                        "y": {"field": "return", "type": "quantitative", "label": "Net return"},
                        "color": {"field": "series", "type": "nominal", "label": "Series"},
                        "tooltip": [
                            {"field": "percentile", "type": "quantitative", "label": "Observed percentile", "format": "percent"},
                            {"field": "controls", "type": "quantitative", "label": "Controls", "format": "integer"},
                        ],
                    },
                },
            ],
            "tables": [
                {
                    "id": "gate_table",
                    "title": "Predeclared diagnostic gates",
                    "subtitle": "A strategy passes only when every row for its study passes.",
                    "dataset": "gates",
                    "sourceId": "gates",
                    "defaultSort": {"field": "status", "direction": "asc"},
                    "columns": [
                        {"field": "study", "label": "Study", "type": "text"},
                        {"field": "gate", "label": "Gate", "type": "text"},
                        {"field": "status", "label": "Status", "type": "text"},
                    ],
                }
            ],
            "sources": sources,
            "blocks": [
                {"id": "title", "type": "markdown", "body": "# Trend Strategy Extraction"},
                {"id": "summary", "type": "markdown", "sourceId": "combined", "body": "## Technical Summary\n\n**No tested rule is a finished strategy.** The fixed 12-minus-1 stock rank retains positive predictive evidence, but its always-invested implementation and two consecutive risk overlays failed complete gates. The 15% volatility overlay cut 2024 drawdown by 43.4% but retained only 47.3% of unscaled return and did not improve Sharpe. Monthly SPY/SMA200 timing cut full-window drawdown by 36.3% but retained only 59.5% of buy-and-hold return and performed at the 50th percentile of timing controls."},
                {"id": "momentum_result", "type": "markdown", "sourceId": "strategy01", "body": "## Volatility scaling reduced risk but discarded too much return\n\nAt 10 bps per side, scaled momentum returned 16.4% in 2024 versus 34.7% unscaled and 23.2% for SPY. Volatility fell from 32.3% to 15.7% and drawdown from -19.1% to -10.8%. That is meaningful de-risking, but the strategy failed return-retention, Sharpe, SPY-drawdown, and missing-price gates."},
                {"id": "return_chart_block", "type": "chart", "chartId": "return_comparison"},
                {"id": "risk_context", "type": "markdown", "sourceId": "strategy01", "body": "## The risk improvement was real, not sufficient\n\nExposure averaged 47.5% during 2024, so the overlay approximately halved both risk and return. It exceeded all 200 matched scaled controls and was not concentrated in one winner, but those successes do not compensate for the four failed portfolio gates."},
                {"id": "risk_chart_block", "type": "chart", "chartId": "risk_comparison"},
                {"id": "timing_result", "type": "markdown", "sourceId": "strategy02", "body": "## Monthly SMA200 timing behaved like generic de-risking\n\nFrom June 2022 through 2024, the timing rule returned 24.3% versus 40.9% buy-and-hold. It softened the 2022 decline, missed much of the 2023 recovery, and was continuously long throughout 2024. Its lower drawdown came with lower Sharpe and no matched-control advantage."},
                {"id": "timing_chart_block", "type": "chart", "chartId": "timing_yearly"},
                {"id": "control_context", "type": "markdown", "sourceId": "combined", "body": "## Matched controls separate selection skill from reduced exposure\n\nScaled stock momentum beat its control threshold, confirming that the underlying rank contained information in 2024. SPY/SMA200 timing did not: half of the permuted state schedules did better, so the observed timing sequence was not special."},
                {"id": "control_chart_block", "type": "chart", "chartId": "control_comparison"},
                {"id": "definitions", "type": "markdown", "sourceId": "combined", "body": "## Scope, data, and metric definitions\n\nBoth studies stop at December 31, 2024 and preserve the sealed 2025 stage. Trades occur at the next session open after month-end. Return comes from daily marked capital after costs; drawdown is the worst peak-to-trough decline; return retention divides managed return by the positive comparator return; control percentile is the fraction of 200 matched controls not exceeding the strategy."},
                {"id": "method", "type": "markdown", "sourceId": "combined", "body": "## Frozen methods prevent a favorable rewrite\n\nAlphaStrategy01 used exactly 63 basket returns, a 15% annualized target, top 100 names, and 10/25-bps costs. AlphaStrategy02 used exactly a 200-session SPY average, monthly decisions, and the same costs. No threshold search followed either result. The first Strategy01 output is preserved as invalid because one reporting counter duplicated exits; the corrected capital results were unchanged."},
                {"id": "gates_intro", "type": "markdown", "body": "## Both complete decisions are failures\n\nThe table shows the predeclared decision rows. A profitable return alone is insufficient when the implementation loses too much comparator return, fails risk efficiency, or cannot clear source-quality and null defenses."},
                {"id": "gate_table_block", "type": "table", "tableId": "gate_table"},
                {"id": "limitations", "type": "markdown", "body": "## Limitations and robustness boundary\n\nThese are exposed-history diagnostics, useful for rejecting unattractive implementations but not for claiming fresh proof. The stock source still has a 1.083% execution-exception rate and incomplete historical identity semantics. Strategy01 has no below-SMA200 validation month in 2024; Strategy02 has only 31 signals and one major bear phase. Cash earns zero and taxes are excluded."},
                {"id": "next", "type": "markdown", "body": "## Recommended Next Steps\n\n1. Stop tuning these overlays on 2022-2024.\n2. Preserve 12-minus-1 momentum as a feature, not a finished portfolio.\n3. Build genuinely point-in-time features before the frozen AlphaML01 linear and GPU ranker comparison.\n4. If the goal stays pure trend, acquire a separate continuous futures/FX panel and test diversified time-series trend."},
                {"id": "questions", "type": "markdown", "body": "## Further Questions\n\n- Can filing accessions and vendor revision times support point-in-time fundamental change?\n- Is a continuous futures/FX source available with roll and collateral semantics?\n- Does momentum IC survive sector, beta, volatility, liquidity, and size neutralization on new evidence?"},
            ],
        },
        "snapshot": {
            "version": 1,
            "generatedAt": generated,
            "status": "ready",
            "accessIssues": [],
            "datasets": {
                "momentum_comparison": comparison,
                "risk_comparison": risk_rows,
                "timing_yearly": yearly_rows,
                "control_comparison": control_rows,
                "gates": gate_rows,
            },
        },
        "sources": sources,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(control_rows).write_parquet(OUT / "control_comparison.parquet", compression="zstd")
    pl.DataFrame(gate_rows).write_parquet(OUT / "gates.parquet", compression="zstd")
    (OUT / "artifact.json").write_text(json.dumps(artifact, indent=2, default=str) + "\n")
    (OUT / "source_notes.md").write_text(
        "# Strategy extraction report source notes\n\n"
        "Audience: technical. Required structure: title, technical summary, key findings, scope/definitions, methodology, limitations/robustness, next steps, and further questions.\n\n"
        "Chart map:\n"
        "- Momentum result: category return bar, implementation versus net return.\n"
        "- Risk result: grouped bar, risk metric versus implementation.\n"
        "- Timing result: grouped annual return bar, year versus implementation.\n"
        "- Null defense: grouped bar, observed versus matched-control p95.\n"
        "All chart datasets retain adjacent return, risk, percentile, or sample-size context.\n"
    )


if __name__ == "__main__":
    main()
