"""AS05R reproduction audit, corrected fixture audit and frozen-record reconciliation."""
from __future__ import annotations

from datetime import date
import json
import re
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .audit_fixtures import audit as supplied_audit
from .portfolio import simulate_portfolio as corrected_simulate_portfolio


ORIGINAL_EXPECTED = {
    "carry_end": 100000.0,
    "tradable_end": 150000.0,
    "cash_if_no_future_bar": 25000.0,
    "cash_if_later_resumption": 0.0,
    "split_day_nav": 150000.0,
}
CORRECTED_EXPECTED = {
    "carry_end": 100000.0,
    "tradable_end": 150000.0,
    "cash_if_no_future_bar": 0.0,
    "cash_if_later_resumption": 0.0,
    "split_day_nav": 100000.0,
}


def run_audit_fixtures() -> dict[str, Any]:
    original = supplied_audit()
    corrected = supplied_audit(corrected_simulate_portfolio, corrected=True)
    issues = []
    for k, v in ORIGINAL_EXPECTED.items():
        if abs(float(original.get(k, float("nan"))) - v) > 0.01:
            issues.append(f"original fixture {k}={original.get(k)} expected {v}")
    for k, v in CORRECTED_EXPECTED.items():
        if abs(float(corrected.get(k, float("nan"))) - v) > 0.01:
            issues.append(f"corrected fixture {k}={corrected.get(k)} expected {v}")
    return {
        "passed": not issues,
        "original_signature": original,
        "corrected_signature": corrected,
        "expected_original": ORIGINAL_EXPECTED,
        "expected_corrected": CORRECTED_EXPECTED,
        "issues": issues,
    }


def _last_nav_from_daily(path: Path, series: str) -> float:
    df = pl.read_parquet(path).filter(pl.col("series") == series).sort("trade_date")
    return float(df["nav"][-1])


def reconcile_frozen_as05(
    config: Mapping[str, Any],
    frozen_data: Mapping[str, Any],
    inventory_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    run_dir: Path = frozen_data["run_dir"]
    summary = json.loads((run_dir / "summary.json").read_text())
    report_text = (run_dir / "AS05_REPORT.md").read_text()
    stage_a = run_dir / "stage_a"
    carry_primary = _last_nav_from_daily(stage_a / "daily_carry_10bp.parquet", "primary")
    carry_spy = _last_nav_from_daily(stage_a / "daily_carry_10bp.parquet", "spy")
    zero_primary = _last_nav_from_daily(stage_a / "daily_zero_10bp.parquet", "primary")
    zero_spy = _last_nav_from_daily(stage_a / "daily_zero_10bp.parquet", "spy")
    attr = json.loads((run_dir / "attribution_carry.json").read_text())
    ending = attr.get("ending_unresolved_positions", [])
    ending_count = len(ending)
    ending_sum = float(sum(float(x["carry_value"]) for x in ending))
    # Report table values (markdown).
    m = re.search(
        r"\| Ending NAV \| \$([0-9,\.]+) \| \$([0-9,\.]+) \| \$([0-9,\.]+) \| \$([0-9,\.]+) \|",
        report_text,
    )
    report_navs = [float(x.replace(",", "")) for x in m.groups()] if m else [None, None, None, None]
    m_unres = re.search(r"\| Ending unresolved dollars \| \$([0-9,\.]+) \|", report_text)
    report_unres = float(m_unres.group(1).replace(",", "")) if m_unres else None
    issues: list[str] = []
    tol = float(config["inventory"].get("report_reconciliation_tolerance_usd", 0.01))
    def check(name: str, actual: float | None, expected: float | None) -> None:
        if actual is None or expected is None or abs(float(actual) - float(expected)) > tol:
            issues.append(f"{name}: actual={actual} expected={expected}")
    check("carry_primary_vs_summary", carry_primary, float(summary["stage_a"]["policies"]["carry"]["10bp"]["primary"]["ending_nav"]))
    check("carry_spy_vs_summary", carry_spy, float(summary["stage_a"]["policies"]["carry"]["10bp"]["spy"]["ending_nav"]))
    check("zero_primary_vs_summary", zero_primary, float(summary["stage_a"]["policies"]["zero"]["10bp"]["primary"]["ending_nav"]))
    check("zero_spy_vs_summary", zero_spy, float(summary["stage_a"]["policies"]["zero"]["10bp"]["spy"]["ending_nav"]))
    check("carry_primary_vs_report", carry_primary, report_navs[0])
    check("carry_spy_vs_report", carry_spy, report_navs[1])
    check("zero_primary_vs_report", zero_primary, report_navs[2])
    check("zero_spy_vs_report", zero_spy, report_navs[3])
    check("ending_count", float(ending_count), 60.0)
    check("ending_sum_vs_report", ending_sum, report_unres if report_unres is not None else 72408.62)
    check("ending_sum_vs_required", ending_sum, float(config["inventory"]["ending_claims_required_carry_value"]))
    check("spy_zero_equals_carry", zero_spy, carry_spy)
    # Reconcile stale-mark log definition against exceptions and inventory.
    exc_path = stage_a / "primary_exceptions_carry_10bp.parquet"
    exc = pl.read_parquet(exc_path)
    stale_rows = int(exc.filter(pl.col("exception_type") == "stale_mark").height)
    stale_unique = int(exc.filter(pl.col("exception_type") == "stale_mark").select(["asset_id", "session_index"]).unique().height)
    expected_stale = 55467
    check("stale_mark_rows_55467", float(stale_rows), float(expected_stale))
    check("stale_mark_rows_vs_summary", float(stale_rows), float(summary["stage_a"]["policies"]["carry"]["10bp"]["primary"]["stale_mark_events"]))
    if inventory_result is not None:
        check("inventory_daily_missing_close_days", float(inventory_result["daily_missing_close_days"]), float(stale_rows))
        frozen_cases = inventory_result["cases"]
        ending_cases = [c for c in frozen_cases if c.get("ending_case")]
        check("inventory_ending_case_count", float(len(ending_cases)), 60.0)
        check("inventory_ending_sum", float(sum(c.get("end_value", 0.0) for c in ending_cases)), float(round(ending_sum, 2)))
    return {
        "passed": not issues,
        "issues": issues,
        "carry_primary_10bp": carry_primary,
        "carry_spy_10bp": carry_spy,
        "zero_primary_10bp": zero_primary,
        "zero_spy_10bp": zero_spy,
        "report_navs": report_navs,
        "ending_claim_count": ending_count,
        "ending_claim_carry_value": ending_sum,
        "report_ending_unresolved": report_unres,
        "stale_mark_log_rows": stale_rows,
        "stale_mark_unique_asset_sessions": stale_unique,
        "stale_mark_expected": expected_stale,
        "tolerance_usd": tol,
    }
