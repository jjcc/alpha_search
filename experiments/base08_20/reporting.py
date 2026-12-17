"""Shared summary-row, report and batch-CSV helpers for AS08-AS20."""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import PRIORS, money, num, pct, write_csv, write_json


COMMON_SUMMARY_COLUMNS = [
    "ID", "study_id", "run_id", "record_type", "strategy", "cost_bps", "window_start", "window_end",
    "ending_nav", "cagr", "annualized_volatility", "max_drawdown_signed", "max_drawdown_abs",
    "spy_cagr", "spy_max_drawdown_abs", "gap_vs_spy_pp", "drawdown_difference_vs_spy_pp",
    "ending_nav_stress_zero", "cagr_stress_zero", "max_drawdown_abs_stress_zero",
    "fees", "dividends_accrued", "terminal_receivables",
    "annualized_traded_notional_over_mean_nav", "mean_utilization", "mean_utilization_excluding_locked",
    "mean_cash_fraction", "mean_positions", "fills", "buys", "sells",
    "ending_unresolved_total", "ending_unresolved_fraction_of_nav", "mean_unresolved_exposure",
    "worst_year", "worst_year_return", "best_year_pnl_share", "evidence_status", "disposition",
    "reasons", "main_finding", "run_dir", "command",
]


def make_summary_row(
    *,
    id_: str,
    run_id: str,
    record_type: str,
    strategy: str,
    metrics: Mapping[str, Any] | None,
    evidence_status: str,
    disposition: str,
    reasons: list[str],
    main_finding: str,
    run_dir: str,
    command: str,
    cost_bps: float | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    m = dict(metrics or {})
    wy = m.get("worst_year") or {}
    row = {
        "ID": id_, "study_id": id_, "run_id": run_id, "record_type": record_type,
        "strategy": strategy, "cost_bps": cost_bps if cost_bps is not None else m.get("cost_bps"),
        "window_start": m.get("start_date", "2021-01-04"), "window_end": m.get("end_date", "2026-12-14"),
        "ending_nav": m.get("ending_nav"), "cagr": m.get("cagr"),
        "annualized_volatility": m.get("annualized_volatility"),
        "max_drawdown_signed": m.get("max_drawdown_signed"), "max_drawdown_abs": m.get("max_drawdown_abs"),
        "spy_cagr": m.get("spy_cagr"), "spy_max_drawdown_abs": m.get("spy_max_drawdown_abs"),
        "gap_vs_spy_pp": m.get("gap_vs_spy_pp"), "drawdown_difference_vs_spy_pp": m.get("drawdown_difference_vs_spy_pp"),
        "ending_nav_stress_zero": m.get("ending_nav_stress_zero"), "cagr_stress_zero": m.get("cagr_stress_zero"),
        "max_drawdown_abs_stress_zero": m.get("max_drawdown_abs_stress_zero"),
        "fees": m.get("fees"), "dividends_accrued": m.get("dividends_accrued"),
        "terminal_receivables": m.get("terminal_receivables"),
        "annualized_traded_notional_over_mean_nav": m.get("annualized_traded_notional_over_mean_nav"),
        "mean_utilization": m.get("mean_utilization"),
        "mean_utilization_excluding_locked": m.get("mean_utilization_excluding_locked"),
        "mean_cash_fraction": m.get("mean_cash_fraction"), "mean_positions": m.get("mean_positions"),
        "fills": m.get("fills"), "buys": m.get("buys"), "sells": m.get("sells"),
        "ending_unresolved_total": m.get("ending_unresolved_total"),
        "ending_unresolved_fraction_of_nav": m.get("ending_unresolved_fraction_of_nav"),
        "mean_unresolved_exposure": m.get("mean_unresolved_exposure"),
        "worst_year": wy.get("year") if isinstance(wy, dict) else None,
        "worst_year_return": wy.get("return") if isinstance(wy, dict) else None,
        "best_year_pnl_share": m.get("best_year_pnl_share"),
        "evidence_status": evidence_status, "disposition": disposition,
        "reasons": "; ".join(reasons), "main_finding": main_finding,
        "run_dir": run_dir, "command": command,
    }
    if extra:
        row.update(extra)
    return row


def summary_df(rows: list[dict[str, Any]]) -> pl.DataFrame:
    # union of columns, stable common first then extras
    keys = list(COMMON_SUMMARY_COLUMNS)
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    norm = [{k: r.get(k) for k in keys} for r in rows]
    return pl.DataFrame(norm) if norm else pl.DataFrame(schema={k: pl.Utf8 for k in keys})


def _fmt_metric_table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Spy gap (pp) | Fees | Turnover | Utilization | Unresolved end | Stress ending NAV |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r.get('strategy')} | {r.get('record_type')} | {num(r.get('cost_bps'),1)} | "
            f"{money(r.get('ending_nav'))} | {pct(r.get('cagr'))} | {pct(r.get('max_drawdown_signed'))} | "
            f"{num(r.get('gap_vs_spy_pp'),2)} | {money(r.get('fees'))} | {num(r.get('annualized_traded_notional_over_mean_nav'),3)} | "
            f"{pct(r.get('mean_utilization'))} | {pct(r.get('ending_unresolved_fraction_of_nav'))} | {money(r.get('ending_nav_stress_zero'))} |"
        )
    return lines


def write_individual_report(
    *,
    id_: str,
    report_path: Path,
    run_id: str,
    evidence_status: str,
    disposition: str,
    reasons: list[str],
    question: str,
    primary_rule: str,
    main_finding: str,
    discovery: str,
    reopening_condition: str,
    summary_rows: list[dict[str, Any]],
    data_section: list[str],
    validation_section: list[str],
    config: Mapping[str, Any],
    command: str,
    run_dir: str,
    wall_seconds: float,
    peak_rss_mb: float,
    artifacts_manifest_path: str,
    checksums_path: str | None,
    extra_sections: list[str] | None = None,
) -> str:
    title, ep, hp = PRIORS.get(id_, (id_, "", ""))
    lines = [
        f"# {id_} | {title}",
        "",
        f"**Evidence status:** {evidence_status}  ",
        f"**Economic disposition:** {disposition}",
        "",
        f"Run `{run_id}` · Window 2021-01-04 to 2026-12-14 · Original economic prior {ep}; original higher-order prior {hp} (higher-order value UNTESTED).",
        "",
        "## Decision and result first",
        "",
        main_finding,
        "",
        f"- **Primary rule.** {primary_rule}",
        f"- **Why this label.** " + ("; ".join(reasons) if reasons else "reconciliation and required invariants passed; unresolved exposure within 1% audit tolerance."),
        f"- **Reusable discovery.** {discovery}",
        f"- **Reopening condition.** {reopening_condition}",
        "",
        "## Accounts and costs",
        "",
    ]
    lines.extend(_fmt_metric_table(summary_rows))
    lines.append("")
    if extra_sections:
        for sec in extra_sections:
            lines.append(sec)
            lines.append("")
    lines.append("## Data, coverage and risk")
    lines.append("")
    lines.extend(data_section)
    lines.append("")
    lines.append("## Validation and audit")
    lines.append("")
    lines.extend(validation_section)
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    lines.append("```bash")
    lines.append(command)
    lines.append("```")
    lines.append("")
    lines.append(f"- Run directory (NAS): `{run_dir}`")
    lines.append(f"- Artifact manifest: `{artifacts_manifest_path}`")
    if checksums_path:
        lines.append(f"- Checksums: `{checksums_path}`")
    lines.append(f"- Config hash: `{config.get('_batch_manifest_hash', 'see batch manifest')}`")
    lines.append(f"- Observed study wall time: {num(wall_seconds, 2)} s; peak worker memory: {num(peak_rss_mb, 1)} MB")
    lines.append("")
    lines.append("No live use, parameter search, higher-order test or automatic promotion is authorized. This is retrospective research evidence.")
    lines.append("")
    text = "\n".join(lines)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(text)
    return text
