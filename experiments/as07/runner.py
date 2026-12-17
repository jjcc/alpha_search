"""One-command offline AS07 stock-ranking opportunity screen on the frozen AS05 panel."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
import json
import math
from pathlib import Path
import resource
import subprocess
import sys
import time
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import (
    dependency_versions,
    file_hash,
    git_state,
    implementation_hash,
    load_config,
    object_hash,
    public_config,
    resolve_path,
    write_csv,
    write_json,
)
from .core import (
    build_rule_selections,
    compute_interval_slot_returns,
    continuous_spy_account,
    load_panel,
    matched_spy_interval_returns,
)


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, np.ndarray):
        return [_jsonable(x) for x in v.tolist()]
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def _mean_bp(x: np.ndarray) -> float:
    return float(np.mean(x) * 10000.0)


def _median_bp(x: np.ndarray) -> float:
    return float(np.median(x) * 10000.0)


def _bootstrap_indices(n: int, draws: int, block: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n_blocks = int(math.ceil(n / block))
    out = np.empty((draws, n), dtype=np.int64)
    offsets = np.arange(block, dtype=np.int64)
    for d in range(draws):
        starts = rng.integers(0, n, size=n_blocks)
        idx = ((starts[:, None] + offsets[None, :]) % n).ravel()[:n]
        out[d] = idx
    return out


def _mean_ex_best_year(returns: np.ndarray, spy: np.ndarray, years: np.ndarray) -> dict[str, Any]:
    excess = returns - spy
    years_u = sorted(set(int(y) for y in years))
    year_means = {}
    for y in years_u:
        mask = years == y
        year_means[y] = float(np.mean(excess[mask])) if mask.any() else None
    valid = {y: v for y, v in year_means.items() if v is not None}
    best = max(valid, key=lambda y: valid[y]) if valid else None
    mask_keep = years != best if best is not None else np.ones(len(years), dtype=bool)
    return {
        "year_means_bp": {str(k): v * 10000.0 for k, v in valid.items()},
        "best_year": int(best) if best is not None else None,
        "excluded_best_year_mean_bp": float(np.mean(excess[mask_keep]) * 10000.0) if mask_keep.any() else None,
        "excluded_best_year_mean": float(np.mean(excess[mask_keep])) if mask_keep.any() else None,
    }


def run_study(config_path: str, run_id: str, output_root_override: str | None = None) -> int:
    wall = time.monotonic()
    config = load_config(config_path)
    output_root = Path(output_root_override).resolve() if output_root_override else resolve_path(config, "output_root")
    run_dir = output_root / run_id
    if run_dir.exists():
        raise FileExistsError(f"refusing to overwrite existing AS07 run: {run_dir}")
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=False)
    command = (
        f".venv/bin/python -m experiments.as07.runner --config {config_path} --run-id {run_id}"
        + (f" --output-root {output_root_override}" if output_root_override else "")
    )
    config_hash = object_hash(public_config(config))
    impl_hash = implementation_hash()
    base_hash = object_hash(config["_base_config"])
    base_path = config["_base_config_path"]
    freeze = {
        "study_id": config["study_id"], "run_id": run_id,
        "created_at": datetime.now(UTC).isoformat(),
        "config_path": config["_config_path"], "config": public_config(config),
        "config_hash": config_hash, "implementation_hash": impl_hash,
        "base_config_path": base_path, "base_config_sha256": file_hash(base_path),
        "base_config_hash": base_hash, "git": git_state(),
        "dependencies": dependency_versions(), "seed": config["seed"],
        "bootstrap_seed": config["bootstrap_seed"], "dates": config["dates"],
        "rules": config["rules"], "signal": config["signal"],
        "portfolio": config["portfolio"], "costs_bps_per_side": config["costs_bps_per_side"],
        "decision": config["decision"],
    }
    write_json(run_dir / "freeze_manifest.json", freeze)
    write_json(run_dir / "config_snapshot.json", public_config(config))
    try:
        test_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/test_as07.py"],
            cwd=Path(config.get("_repo_root", ".")), capture_output=True, text=True,
        )
        test_lines = [x for x in test_proc.stdout.strip().splitlines() if x.strip()]
        pytest_result = {
            "returncode": int(test_proc.returncode),
            "summary": test_lines[-1] if test_lines else "",
            "stdout_tail": test_proc.stdout[-2000:], "stderr_tail": test_proc.stderr[-1000:],
        }
        write_json(run_dir / "pytest.json", pytest_result)
        panel = load_panel(config)
        if panel.get("blockers"):
            blockers = panel["blockers"]
            write_json(run_dir / "blockers.json", {"blockers": blockers})
            raise RuntimeError(f"AS07 panel blockers: {blockers}")
        panel_validation = {
            "run_dir": str(panel["run_dir"]), "cache_dir": str(panel["cache_dir"]),
            "passed": panel["passed"], "material_inputs_match_manifest": panel["material_inputs_match_manifest"],
            "manifest_issues": panel["issues"], "panel_manifest_hash": panel["panel_manifest_hash"],
            "file_checks": panel["file_checks"], "root_manifest_fingerprint": panel["root_manifest"].get("fingerprint"),
            "cache_manifest_fingerprint": panel["manifest"].get("fingerprint"),
            "stage_marker_fingerprint": panel["stage_marker"].get("fingerprint"),
            "sessions": panel["T"], "assets": panel["A"],
            "first_session": str(panel["sessions"][0]), "last_session": str(panel["sessions"][-1]),
            "spinoffs_events": int(panel["spinoffs_clean"].height),
            "splits_rows": int(panel["splits_clean"].height),
            "dividends_rows": int(panel["dividends_clean"].height),
            "dividend_types": {str(k): int(v) for k, v in panel["dividends_clean"].group_by("dividend_type").len().iter_rows()},
        }
        selections = build_rule_selections(panel, config)
        write_json(run_dir / "panel_validation.json", _jsonable(panel_validation))
        selection_rows_df = pl.DataFrame(selections["selection_rows"])
        selection_rows_df.write_parquet(run_dir / "rule_selections.parquet", compression="zstd")
        write_json(run_dir / "selection_audit.json", _jsonable({
            "signals": len(selections["signals"]),
            "intervals": len(selections["intervals"]),
            "m12_mismatch_count": len(selections["m12_mismatches"]),
            "m12_mismatches": selections["m12_mismatches"],
            "lowvol_missing_scores": selections["lowvol_missing"],
            "first_selection_date": str(selections["signals"][0]["signal_date"]),
            "last_selection_date": str(selections["signals"][-1]["signal_date"]),
            "partial_periods": [x for x in selections["intervals"] if x["partial"]],
            "complete_period_count": sum(1 for x in selections["intervals"] if not x["partial"]),
        }))
        slot_out = compute_interval_slot_returns(panel, config, selections, diagnostics=True)
        intervals = selections["intervals"]
        entry_dates = [x["entry_date"] for x in intervals]
        complete_mask = np.array([not bool(x["partial"]) for x in intervals], dtype=bool)
        partial_mask = ~complete_mask
        years = np.array([d.year for d in entry_dates])
        complete_idx = np.flatnonzero(complete_mask)
        # Continuous SPY accounts and matched SPY intervals at all three costs.
        spy_accounts = {}
        matched_spy = {}
        for cname, c in (("0bp", float(config["costs_bps_per_side"]["zero"])),
                         ("10bp", float(config["costs_bps_per_side"]["primary"])),
                         ("25bp", float(config["costs_bps_per_side"]["stress"]))):
            spy_accounts[cname] = continuous_spy_account(panel, config, c)
            matched_spy[cname] = matched_spy_interval_returns(panel, config, c)
        spy10 = spy_accounts["10bp"]
        spy_reconciliation = {
            "reported_as05_end_nav_10bp": 195733.18,
            "reconstructed_end_nav_10bp": spy10["ending_nav"],
            "absolute_difference": abs(float(spy10["ending_nav"]) - 195733.18),
            "within_one_cent": bool(abs(float(spy10["ending_nav"]) - 195733.18) <= 0.01),
            "reconstructed_cagr": spy10["cagr"],
            "reconstructed_max_drawdown_signed": spy10["max_drawdown_signed"],
            "reconstructed_terminal_dividends_accrued": spy10["dividends_accrued"],
            "final_liquidation_fee": spy10["final_liquidation_fee"],
            "matched_interval_returns_10bp": matched_spy["10bp"].tolist(),
            "continuous_interval_returns_10bp": [x["return"] for x in spy10["interval_returns"]],
        }
        # Bootstrap indices on complete months, shared across all rules/policies.
        n_complete = len(complete_idx)
        boot_idx = _bootstrap_indices(
            n_complete, int(config["bootstrap_draws"]), int(config["bootstrap_block_months"]),
            int(config["bootstrap_seed"]),
        )
        rules = list(config["rules"])
        rule_results: dict[str, dict[str, Any]] = {}
        for r in rules:
            rr = slot_out["rules"][r]
            base10 = rr["base_10bp"][complete_mask]
            stress10 = rr["stress_10bp"][complete_mask]
            base25 = rr["base_25bp"][complete_mask]
            stress25 = rr["stress_25bp"][complete_mask]
            base0 = rr["base_0bp"][complete_mask]
            stress0 = rr["stress_0bp"][complete_mask]
            pop10 = slot_out["population"]["base_10bp"][complete_mask]
            spy_c10 = matched_spy["10bp"][complete_mask]  # replaced below by continuous interval returns for decisions
            spy_cont10 = np.array([x["return"] for x in spy10["interval_returns"]], dtype=float)[complete_mask]
            spy_cont0 = np.array([x["return"] for x in spy_accounts["0bp"]["interval_returns"]], dtype=float)[complete_mask]
            spy_cont25 = np.array([x["return"] for x in spy_accounts["25bp"]["interval_returns"]], dtype=float)[complete_mask]
            # Decision use continuous SPY interval returns; matched round trip reported separately.
            ex_spy_base10 = base10 - spy_cont10
            ex_spy_stress10 = stress10 - spy_cont10
            ex_spy_base25 = base25 - spy_cont25
            ex_spy_stress25 = stress25 - spy_cont25
            ex_spy_base0 = base0 - spy_cont0
            ex_spy_stress0 = stress0 - spy_cont0
            m12_base = slot_out["rules"]["M12"]["base_10bp"][complete_mask]
            m12_stress = slot_out["rules"]["M12"]["stress_10bp"][complete_mask]
            ex_m12_base = base10 - m12_base
            ex_m12_stress = stress10 - m12_stress
            ex_pop_base = base10 - pop10
            pop_median_base = _median_bp(ex_pop_base)
            # Subperiods and yearly means by entry year.
            years_complete = years[complete_mask]
            early = years_complete <= 2023
            late = years_complete >= 2024
            yearly_base = {}
            yearly_stress = {}
            for y in sorted(set(int(x) for x in years_complete)):
                ym = years_complete == y
                yearly_base[str(y)] = _mean_bp(ex_spy_base10[ym])
                yearly_stress[str(y)] = _mean_bp(ex_spy_stress10[ym])
            # Partial final interval, reported separately and excluded from ranking.
            partial_base = slot_out["rules"][r]["base_10bp"][partial_mask]
            partial_stress = slot_out["rules"][r]["stress_10bp"][partial_mask]
            spy_partial = np.array([x["return"] for x in spy10["interval_returns"]], dtype=float)[partial_mask]
            partial_metrics = {
                "base_return_10bp_bp": _mean_bp(partial_base),
                "stress_return_10bp_bp": _mean_bp(partial_stress),
                "spy_continuous_return_10bp_bp": _mean_bp(spy_partial),
                "base_excess_spy_10bp_bp": _mean_bp(partial_base - spy_partial),
                "stress_excess_spy_10bp_bp": _mean_bp(partial_stress - spy_partial),
            }
            best_base = _mean_ex_best_year(base10, spy_cont10, years_complete)
            best_stress = _mean_ex_best_year(stress10, spy_cont10, years_complete)
            # Bootstrap paired draws (identical date draws).
            boot_base = np.mean(ex_spy_base10[boot_idx], axis=1) * 10000.0
            boot_stress = np.mean(ex_spy_stress10[boot_idx], axis=1) * 10000.0
            # Metrics.
            mean_filled = float(np.mean(rr["filled_count"][complete_mask]) / 100.0)
            mean_unres_base = float(np.mean(rr["unresolved_base_value"][complete_mask] / np.maximum(rr["ending_value_base_10bp"][complete_mask], 1e-9)))
            mean_cost10 = float(np.mean(rr["cost_dollars_10bp"][complete_mask]))
            mean_cost25 = float(np.mean(rr["cost_dollars_25bp"][complete_mask]))
            mean_cost_bp10 = mean_cost10 / 100000.0 * 10000.0
            daily = slot_out["daily_stats"][r]
            avg_util = daily["utilization_sum"] / daily["day_count"] if daily["day_count"] else None
            # Data sensitivity sign change vs continuous SPY at 10 bp.
            sign_base = float(np.mean(ex_spy_base10))
            sign_stress = float(np.mean(ex_spy_stress10))
            data_sensitive = bool((sign_base > 0 > sign_stress) or (sign_stress > 0 > sign_base))
            # Qualification under both exit valuations.
            criteria = {
                "mean_excess_spy_ge_20bp_10bp_base": bool(float(np.mean(ex_spy_base10) * 10000.0) >= float(config["decision"]["min_mean_excess_vs_continuous_spy_bp_10bp"])),
                "mean_excess_spy_ge_20bp_10bp_stress": bool(float(np.mean(ex_spy_stress10) * 10000.0) >= float(config["decision"]["min_mean_excess_vs_continuous_spy_bp_10bp"])),
                "positive_excess_2021_23_base": bool(float(np.mean(ex_spy_base10[early])) > 0),
                "positive_excess_2021_23_stress": bool(float(np.mean(ex_spy_stress10[early])) > 0),
                "positive_excess_2024_26_base": bool(float(np.mean(ex_spy_base10[late])) > 0),
                "positive_excess_2024_26_stress": bool(float(np.mean(ex_spy_stress10[late])) > 0),
                "positive_excess_25bp_base": bool(float(np.mean(ex_spy_base25)) > 0),
                "positive_excess_25bp_stress": bool(float(np.mean(ex_spy_stress25)) > 0),
                "positive_mean_vs_m12_10bp_base": True if r == "M12" else bool(float(np.mean(ex_m12_base)) > 0),
                "positive_mean_vs_m12_10bp_stress": True if r == "M12" else bool(float(np.mean(ex_m12_stress)) > 0),
                "positive_best_year_excluded_base": bool((best_base["excluded_best_year_mean"] or 0) > 0),
                "positive_best_year_excluded_stress": bool((best_stress["excluded_best_year_mean"] or 0) > 0),
            }
            failures = []
            if data_sensitive:
                failures.append(f"DATA_SENSITIVE: mean excess vs SPY changes sign under missing-exit stress ({_mean_bp(ex_spy_base10):.1f} bp base vs {_mean_bp(ex_spy_stress10):.1f} bp stress)")
            for k, v in criteria.items():
                if not v:
                    failures.append(k)
            if data_sensitive:
                status = "DATA_SENSITIVE"
            elif all(criteria.values()):
                status = "QUALIFIES"
            else:
                status = "FAIL"
            lower_of_two = min(float(np.mean(ex_spy_base10)), float(np.mean(ex_spy_stress10)))
            rule_results[r] = {
                "rule": r, "status": status, "data_sensitive": data_sensitive,
                "criteria": criteria, "failures": failures,
                "lower_of_two_policy_mean_excess_10bp_bp": lower_of_two * 10000.0,
                "mean_monthly_return_base_10bp_bp": _mean_bp(base10),
                "mean_monthly_return_stress_10bp_bp": _mean_bp(stress10),
                "mean_monthly_return_base_25bp_bp": _mean_bp(base25),
                "mean_monthly_return_stress_25bp_bp": _mean_bp(stress25),
                "mean_monthly_return_base_0bp_bp": _mean_bp(base0),
                "mean_monthly_return_stress_0bp_bp": _mean_bp(stress0),
                "mean_excess_spy_base_10bp_bp": _mean_bp(ex_spy_base10),
                "median_excess_spy_base_10bp_bp": _median_bp(ex_spy_base10),
                "mean_excess_spy_stress_10bp_bp": _mean_bp(ex_spy_stress10),
                "median_excess_spy_stress_10bp_bp": _median_bp(ex_spy_stress10),
                "mean_excess_m12_base_10bp_bp": _mean_bp(ex_m12_base),
                "median_excess_m12_base_10bp_bp": _median_bp(ex_m12_base),
                "mean_excess_m12_stress_10bp_bp": _mean_bp(ex_m12_stress),
                "median_excess_m12_stress_10bp_bp": _median_bp(ex_m12_stress),
                "mean_excess_population_base_10bp_bp": _mean_bp(ex_pop_base),
                "median_excess_population_base_10bp_bp": pop_median_base,
                "yearly_mean_excess_spy_base_10bp_bp": yearly_base,
                "yearly_mean_excess_spy_stress_10bp_bp": yearly_stress,
                "partial_last_interval": partial_metrics,
                "positive_month_fraction_base_10bp": float(np.mean(ex_spy_base10 > 0)),
                "positive_month_fraction_stress_10bp": float(np.mean(ex_spy_stress10 > 0)),
                "p5_excess_spy_base_10bp_bp": float(np.percentile(ex_spy_base10, 5) * 10000.0),
                "p5_excess_spy_stress_10bp_bp": float(np.percentile(ex_spy_stress10, 5) * 10000.0),
                "worst_interval_excess_spy_base_10bp_bp": float(np.min(ex_spy_base10) * 10000.0),
                "worst_interval_excess_spy_stress_10bp_bp": float(np.min(ex_spy_stress10) * 10000.0),
                "mean_excess_spy_base_25bp_bp": _mean_bp(ex_spy_base25),
                "mean_excess_spy_stress_25bp_bp": _mean_bp(ex_spy_stress25),
                "mean_excess_spy_base_0bp_bp": _mean_bp(ex_spy_base0),
                "mean_excess_spy_stress_0bp_bp": _mean_bp(ex_spy_stress0),
                "mean_excess_spy_2021_23_base_10bp_bp": _mean_bp(ex_spy_base10[early]),
                "mean_excess_spy_2021_23_stress_10bp_bp": _mean_bp(ex_spy_stress10[early]),
                "mean_excess_spy_2024_26_base_10bp_bp": _mean_bp(ex_spy_base10[late]),
                "mean_excess_spy_2024_26_stress_10bp_bp": _mean_bp(ex_spy_stress10[late]),
                "best_year_base": best_base, "best_year_stress": best_stress,
                "mean_filled_exposure": mean_filled,
                "mean_unresolved_exposure_base": mean_unres_base,
                "mean_unresolved_exposure_stress": 0.0,
                "mean_cost_dollars_10bp": mean_cost10,
                "mean_cost_bp_10bp": mean_cost_bp10,
                "mean_cost_dollars_25bp": mean_cost25,
                "average_daily_marked_utilization": avg_util,
                "worst_within_cohort_drawdown": daily["worst_cohort_dd"],
                "bootstrap_draws": int(config["bootstrap_draws"]),
                "bootstrap_seed": int(config["bootstrap_seed"]),
                "bootstrap_block_months": int(config["bootstrap_block_months"]),
                "bootstrap_mean_excess_spy_base_10bp_ci95_bp": [
                    float(np.percentile(boot_base, 2.5)), float(np.percentile(boot_base, 97.5))
                ],
                "bootstrap_mean_excess_spy_stress_10bp_ci95_bp": [
                    float(np.percentile(boot_stress, 2.5)), float(np.percentile(boot_stress, 97.5))
                ],
                "matched_spy_mean_interval_return_10bp_bp": _mean_bp(
                    np.array([x for x in matched_spy["10bp"][complete_mask]], dtype=float)
                ),
            }
        # Population reference row metrics (same policy base/stress).
        pop_base10 = slot_out["population"]["base_10bp"][complete_mask]
        pop_stress10 = slot_out["population"]["stress_10bp"][complete_mask]
        spy_cont10 = np.array([x["return"] for x in spy10["interval_returns"]], dtype=float)[complete_mask]
        pop_metrics = {
            "rule": "POPULATION_REFERENCE",
            "status": "REFERENCE_ONLY",
            "mean_monthly_return_base_10bp_bp": _mean_bp(pop_base10),
            "mean_monthly_return_stress_10bp_bp": _mean_bp(pop_stress10),
            "mean_excess_spy_base_10bp_bp": _mean_bp(pop_base10 - spy_cont10),
            "mean_excess_spy_stress_10bp_bp": _mean_bp(pop_stress10 - spy_cont10),
            "median_excess_spy_base_10bp_bp": _median_bp(pop_base10 - spy_cont10),
            "median_excess_population_base_10bp_bp": 0.0,
            "positive_month_fraction_base_10bp": float(np.mean((pop_base10 - spy_cont10) > 0)),
            "p5_excess_spy_base_10bp_bp": float(np.percentile(pop_base10 - spy_cont10, 5) * 10000.0),
            "worst_interval_excess_spy_base_10bp_bp": float(np.min(pop_base10 - spy_cont10) * 10000.0),
            "mean_filled_exposure": float(np.mean(slot_out["population"]["filled_count"][complete_mask] / np.maximum(slot_out["population"]["size"][complete_mask], 1))),
        }
        # Decision selection.
        qualifiers = [r for r in rules if rule_results[r]["status"] == "QUALIFIES"]
        data_sensitive_rules = [r for r in rules if rule_results[r]["data_sensitive"]]
        if qualifiers:
            winner = max(qualifiers, key=lambda r: rule_results[r]["lower_of_two_policy_mean_excess_10bp_bp"])
            decision = "FUNDED_REPLAY_LEAD"
            lead = winner
        elif data_sensitive_rules:
            decision = "DATA_SENSITIVE"
            lead = None
        else:
            decision = "NONE"
            lead = None
        # Case file and aggregate case spread contribution.
        cases_df = pl.DataFrame(slot_out["cases"]) if slot_out["cases"] else pl.DataFrame(
            schema={"period_index": pl.Int64, "signal_date": pl.Utf8, "rule": pl.Utf8, "asset_id": pl.Int64,
                    "ticker": pl.Utf8, "issue": pl.Utf8, "entry_date": pl.Utf8, "exit_date": pl.Utf8,
                    "quantity": pl.Float64, "last_mark": pl.Float64, "base_value": pl.Float64,
                    "stress_value": pl.Float64, "dividends_cash": pl.Float64, "base_return": pl.Float64,
                    "stress_return": pl.Float64}
        )
        cases_csv_path = resolve_path(config, "cases_csv_path")
        write_csv(cases_csv_path, cases_df)
        cases_df.write_parquet(run_dir / "AS07_CASES.parquet", compression="zstd")
        write_csv(run_dir / "AS07_CASES.csv", cases_df)
        case_summary: dict[str, Any] = {
            "total_rule_case_rows": int(cases_df.height),
            "missing_entry_case_rows": int(cases_df.filter(pl.col("issue") == "missing_entry").height) if cases_df.height else 0,
            "missing_exit_case_rows": int(cases_df.filter(pl.col("issue") == "missing_exit").height) if cases_df.height else 0,
            "unique_issue_asset_period_cases": int(cases_df.select(["signal_date", "asset_id", "issue"]).unique().height) if cases_df.height else 0,
            "by_rule": {},
        }
        for r in rules:
            sub = cases_df.filter(pl.col("rule") == r) if cases_df.height else cases_df
            me = sub.filter(pl.col("issue") == "missing_entry") if sub.height else sub
            mx = sub.filter(pl.col("issue") == "missing_exit") if sub.height else sub
            base_val = float(mx["base_value"].sum()) if mx.height else 0.0
            stress_val = float(mx["stress_value"].sum()) if mx.height else 0.0
            div_cash = float(mx["dividends_cash"].sum()) if mx.height else 0.0
            case_summary["by_rule"][r] = {
                "missing_entry_cases": int(me.height),
                "missing_entry_cash_dollars": float(me.height * 1000.0),
                "missing_exit_cases": int(mx.height),
                "missing_exit_base_value_sum": base_val,
                "missing_exit_stress_value_sum": stress_val,
                "missing_exit_difference_sum": base_val - stress_val,
                "missing_exit_dividends_cash_sum": div_cash,
                "stress_contribution_to_mean_monthly_return_bp": (
                    rule_results[r]["mean_monthly_return_base_10bp_bp"] - rule_results[r]["mean_monthly_return_stress_10bp_bp"]
                ),
            }
        # Summary CSV one row per rule plus population reference.
        rows = []
        for r in rules:
            rr = rule_results[r]
            rows.append({
                "study_id": config["study_id"], "run_id": run_id, "rule": r,
                "status": rr["status"], "data_sensitive": rr["data_sensitive"],
                "decision": decision, "funded_replay_lead": lead,
                "mean_monthly_return_base_10bp_bp": rr["mean_monthly_return_base_10bp_bp"],
                "mean_monthly_return_stress_10bp_bp": rr["mean_monthly_return_stress_10bp_bp"],
                "mean_monthly_return_base_25bp_bp": rr["mean_monthly_return_base_25bp_bp"],
                "mean_monthly_return_stress_25bp_bp": rr["mean_monthly_return_stress_25bp_bp"],
                "mean_excess_spy_base_10bp_bp": rr["mean_excess_spy_base_10bp_bp"],
                "median_excess_spy_base_10bp_bp": rr["median_excess_spy_base_10bp_bp"],
                "mean_excess_spy_stress_10bp_bp": rr["mean_excess_spy_stress_10bp_bp"],
                "median_excess_spy_stress_10bp_bp": rr["median_excess_spy_stress_10bp_bp"],
                "mean_excess_m12_base_10bp_bp": rr["mean_excess_m12_base_10bp_bp"],
                "median_excess_m12_base_10bp_bp": rr["median_excess_m12_base_10bp_bp"],
                "mean_excess_m12_stress_10bp_bp": rr["mean_excess_m12_stress_10bp_bp"],
                "mean_excess_population_base_10bp_bp": rr["mean_excess_population_base_10bp_bp"],
                "median_excess_population_base_10bp_bp": rr["median_excess_population_base_10bp_bp"],
                **{f"year_{y}_base_10bp_bp": rr["yearly_mean_excess_spy_base_10bp_bp"].get(str(y)) for y in (2021, 2022, 2023, 2024, 2025, 2026)},
                **{f"year_{y}_stress_10bp_bp": rr["yearly_mean_excess_spy_stress_10bp_bp"].get(str(y)) for y in (2021, 2022, 2023, 2024, 2025, 2026)},
                "partial_last_base_excess_spy_10bp_bp": rr["partial_last_interval"]["base_excess_spy_10bp_bp"],
                "partial_last_stress_excess_spy_10bp_bp": rr["partial_last_interval"]["stress_excess_spy_10bp_bp"],
                "positive_month_fraction_base_10bp": rr["positive_month_fraction_base_10bp"],
                "positive_month_fraction_stress_10bp": rr["positive_month_fraction_stress_10bp"],
                "p5_excess_spy_base_10bp_bp": rr["p5_excess_spy_base_10bp_bp"],
                "p5_excess_spy_stress_10bp_bp": rr["p5_excess_spy_stress_10bp_bp"],
                "worst_interval_excess_spy_base_10bp_bp": rr["worst_interval_excess_spy_base_10bp_bp"],
                "worst_interval_excess_spy_stress_10bp_bp": rr["worst_interval_excess_spy_stress_10bp_bp"],
                "mean_excess_spy_base_25bp_bp": rr["mean_excess_spy_base_25bp_bp"],
                "mean_excess_spy_stress_25bp_bp": rr["mean_excess_spy_stress_25bp_bp"],
                "mean_excess_spy_base_0bp_bp": rr["mean_excess_spy_base_0bp_bp"],
                "mean_excess_spy_stress_0bp_bp": rr["mean_excess_spy_stress_0bp_bp"],
                "mean_excess_spy_2021_23_base_10bp_bp": rr["mean_excess_spy_2021_23_base_10bp_bp"],
                "mean_excess_spy_2021_23_stress_10bp_bp": rr["mean_excess_spy_2021_23_stress_10bp_bp"],
                "mean_excess_spy_2024_26_base_10bp_bp": rr["mean_excess_spy_2024_26_base_10bp_bp"],
                "mean_excess_spy_2024_26_stress_10bp_bp": rr["mean_excess_spy_2024_26_stress_10bp_bp"],
                "best_year_base": rr["best_year_base"]["best_year"],
                "ex_best_year_mean_base_10bp_bp": rr["best_year_base"]["excluded_best_year_mean_bp"],
                "best_year_stress": rr["best_year_stress"]["best_year"],
                "ex_best_year_mean_stress_10bp_bp": rr["best_year_stress"]["excluded_best_year_mean_bp"],
                "mean_filled_exposure": rr["mean_filled_exposure"],
                "mean_unresolved_exposure_base": rr["mean_unresolved_exposure_base"],
                "mean_unresolved_exposure_stress": rr["mean_unresolved_exposure_stress"],
                "mean_cost_dollars_10bp": rr["mean_cost_dollars_10bp"],
                "mean_cost_bp_10bp": rr["mean_cost_bp_10bp"],
                "average_daily_marked_utilization": rr["average_daily_marked_utilization"],
                "worst_within_cohort_drawdown": rr["worst_within_cohort_drawdown"],
                "bootstrap_ci95_low_base_bp": rr["bootstrap_mean_excess_spy_base_10bp_ci95_bp"][0],
                "bootstrap_ci95_high_base_bp": rr["bootstrap_mean_excess_spy_base_10bp_ci95_bp"][1],
                "bootstrap_ci95_low_stress_bp": rr["bootstrap_mean_excess_spy_stress_10bp_ci95_bp"][0],
                "bootstrap_ci95_high_stress_bp": rr["bootstrap_mean_excess_spy_stress_10bp_ci95_bp"][1],
                "lower_of_two_policy_mean_excess_10bp_bp": rr["lower_of_two_policy_mean_excess_10bp_bp"],
                "failures": "; ".join(rr["failures"]),
            })
        rows.append({
            "study_id": config["study_id"], "run_id": run_id, "rule": "POPULATION_REFERENCE",
            "status": "REFERENCE_ONLY", "data_sensitive": None, "decision": decision,
            "funded_replay_lead": lead,
            "mean_monthly_return_base_10bp_bp": pop_metrics["mean_monthly_return_base_10bp_bp"],
            "mean_monthly_return_stress_10bp_bp": pop_metrics["mean_monthly_return_stress_10bp_bp"],
            "mean_excess_spy_base_10bp_bp": pop_metrics["mean_excess_spy_base_10bp_bp"],
            "median_excess_spy_base_10bp_bp": pop_metrics["median_excess_spy_base_10bp_bp"],
            "mean_excess_spy_stress_10bp_bp": pop_metrics["mean_excess_spy_stress_10bp_bp"],
            "positive_month_fraction_base_10bp": pop_metrics["positive_month_fraction_base_10bp"],
            "p5_excess_spy_base_10bp_bp": pop_metrics["p5_excess_spy_base_10bp_bp"],
            "worst_interval_excess_spy_base_10bp_bp": pop_metrics["worst_interval_excess_spy_base_10bp_bp"],
            "mean_filled_exposure": pop_metrics["mean_filled_exposure"],
        })
        summary_df = pl.DataFrame(rows)
        summary_csv_path = resolve_path(config, "summary_csv_path")
        write_csv(summary_csv_path, summary_df)
        write_csv(run_dir / "AS07_SUMMARY.csv", summary_df)
        timing = {
            "wall_seconds": float(time.monotonic() - wall),
            "peak_rss_mb": float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0),
        }
        if pytest_result["returncode"] != 0:
            decision = "AUDIT_FAILED"
            lead = None
        decisions = {
            "study_id": config["study_id"], "run_id": run_id,
            "decision": decision, "funded_replay_lead": lead,
            "data_sensitive_rules": data_sensitive_rules,
            "qualifying_rules": qualifiers,
            "rule_results": rule_results,
            "population_reference": pop_metrics,
            "spy_reconciliation": spy_reconciliation,
            "panel_validation": panel_validation,
            "selection_audit": {
                "signals": len(selections["signals"]),
                "intervals": len(intervals),
                "first_selection_date": str(selections["signals"][0]["signal_date"]),
                "last_selection_date": str(selections["signals"][-1]["signal_date"]),
                "m12_mismatch_count": len(selections["m12_mismatches"]),
                "m12_mismatches": selections["m12_mismatches"],
                "lowvol_missing_scores": selections["lowvol_missing"],
                "complete_periods": int(n_complete),
                "complete_period_count": int(n_complete),
                "partial_periods": [x for x in intervals if x["partial"]],
            },
            "case_summary": case_summary,
            "pytest": pytest_result,
            "timing": timing,
        }
        write_json(run_dir / "decisions.json", _jsonable(decisions))
        decisions_doc_path = resolve_path(config, "decisions_path")
        write_json(decisions_doc_path, _jsonable(decisions))
        # Save detailed rule-period return matrix and SPY interval paths on NAS.
        period_rows = []
        for j, period in enumerate(intervals):
            row = {
                **{k: period[k] for k in ("period_index", "signal_date", "entry_date", "exit_date", "exit_type", "partial")},
                "spy_cont_base_0bp": spy_accounts["0bp"]["interval_returns"][j]["return"],
                "spy_cont_base_10bp": spy10["interval_returns"][j]["return"],
                "spy_cont_base_25bp": spy_accounts["25bp"]["interval_returns"][j]["return"],
                "spy_matched_0bp": matched_spy["0bp"][j],
                "spy_matched_10bp": matched_spy["10bp"][j],
                "spy_matched_25bp": matched_spy["25bp"][j],
            }
            for r in rules:
                for pol in ("base", "stress"):
                    for c in ("0bp", "10bp", "25bp"):
                        row[f"{r}_{pol}_{c}"] = slot_out["rules"][r][f"{pol}_{c}"][j]
                row[f"{r}_filled_count"] = int(slot_out["rules"][r]["filled_count"][j])
                row[f"{r}_unresolved_base_value_10bp"] = slot_out["rules"][r]["unresolved_base_value"][j]
            for c in ("0bp", "10bp", "25bp"):
                row[f"population_base_{c}"] = slot_out["population"][f"base_{c}"][j]
                row[f"population_stress_{c}"] = slot_out["population"][f"stress_{c}"][j]
            period_rows.append(row)
        pl.DataFrame(period_rows).write_parquet(run_dir / "period_returns.parquet", compression="zstd")
        pl.DataFrame({"trade_date": spy10["daily_dates"], "nav": spy10["daily_nav"]}).write_parquet(
            run_dir / "continuous_spy_10bp_daily.parquet", compression="zstd"
        )
        summary = {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": datetime.now(UTC).isoformat(), "decision": decision, "lead": lead,
            "run_dir": str(run_dir), "command": command,
            "manifest": {
                "config_hash": config_hash, "implementation_hash": impl_hash,
                "base_config_sha256": file_hash(base_path), "base_config_hash": base_hash,
                "panel_manifest_hash": panel["panel_manifest_hash"],
                "freeze_manifest_sha256": file_hash(run_dir / "freeze_manifest.json"),
                "git": git_state(), "dependencies": dependency_versions(),
            },
            "panel_validation": panel_validation, "selection_audit": decisions["selection_audit"],
            "spy_reconciliation": spy_reconciliation, "rule_results": _jsonable(rule_results),
            "population_reference": _jsonable(pop_metrics), "case_summary": _jsonable(case_summary),
            "decisions": _jsonable(decisions), "timing": timing, "pytest": pytest_result,
            "summary_csv_path": str(summary_csv_path),
            "cases_csv_path": str(cases_csv_path),
            "decisions_json_path": str(decisions_doc_path),
            "checksums_json_path": str(resolve_path(config, "checksums_path")),
            "artifacts_manifest_path": str(run_dir / "artifacts_manifest.json"),
        }
        write_json(run_dir / "summary.json", _jsonable(summary))
        report_text = _build_report(summary, config)
        report_path = resolve_path(config, "report_path")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_text)
        (run_dir / "AS07_REPORT.md").write_text(report_text)
        artifacts = []
        for p in sorted(run_dir.rglob("*")):
            if p.is_file() and p.name != "artifacts_manifest.json":
                artifacts.append({"path": str(p.relative_to(run_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
        for p in (report_path, summary_csv_path, cases_csv_path, decisions_doc_path):
            artifacts.append({"path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
        artifact_manifest = {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": datetime.now(UTC).isoformat(),
            "wall_seconds": timing["wall_seconds"], "peak_rss_mb": timing["peak_rss_mb"],
            "artifacts": artifacts,
        }
        write_json(run_dir / "artifacts_manifest.json", artifact_manifest)
        write_json(resolve_path(config, "checksums_path"), {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": artifact_manifest["generated_at"],
            "files": {
                str(p): {"bytes": p.stat().st_size, "sha256": file_hash(p)}
                for p in (report_path, summary_csv_path, cases_csv_path, decisions_doc_path,
                          run_dir / "summary.json", run_dir / "decisions.json", run_dir / "artifacts_manifest.json")
            },
        })
        print(json.dumps({
            "run_id": run_id, "decision": decision, "lead": lead,
            "data_sensitive_rules": data_sensitive_rules, "qualifying_rules": qualifiers,
            "run_dir": str(run_dir), "report": str(report_path), "summary_csv": str(summary_csv_path),
            "cases_csv": str(cases_csv_path), "spy_diff": spy_reconciliation["absolute_difference"],
            "pytest": pytest_result["summary"],
        }, sort_keys=True, default=str))
        return 0
    except Exception as exc:
        write_json(run_dir / "failure.json", {
            "error_type": type(exc).__name__, "message": str(exc),
            "logged_at": datetime.now(UTC).isoformat(),
        })
        raise


def _pct(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None else f"{100.0 * float(v):.{digits}f}%"


def _money(v: float | None) -> str:
    return "n/a" if v is None else f"${float(v):,.2f}"


def _num(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None else f"{float(v):.{digits}f}"


def _build_report(summary: Mapping[str, Any], config: Mapping[str, Any]) -> str:
    dec = summary["decisions"]
    rules = config["rules"]
    rr = summary["rule_results"]
    lines = []
    lines.append("# AlphaSearch07: Which Stock Rankings Merit a Funded Replay?")
    lines.append("")
    lines.append(f"Verdict: **{summary['decision']}**" + (f" — lead `{summary['lead']}`" if summary.get("lead") else ""))
    lines.append("")
    lines.append(f"Run `{summary['run_id']}` · Generated {summary['generated_at']} · Economic screen on the frozen AS05 panel · 2021-01-04 to 2026-12-14")
    lines.append("")
    lines.append("## Decision first")
    lines.append("")
    if summary["decision"] == "FUNDED_REPLAY_LEAD":
        lines.append(f"At most one exploratory lead is nominated: **{summary['lead']}**. Every funded replay still requires actual position changes, settlement, utilization and drawdown and waits for AS05R; this screen cannot validate a self-financing strategy.")
    elif summary["decision"] == "DATA_SENSITIVE":
        lines.append("The screen returned **DATA_SENSITIVE**: one or more signals had an apparent advantage that changed sign under the missing-exit zero-value stress, and no rule qualified under both exit valuations. " + ("Flagged rules: " + ", ".join(dec["data_sensitive_rules"]) + "." if dec.get("data_sensitive_rules") else ""))
    elif summary["decision"] == "NONE":
        lines.append("The screen returned **NONE**: no rule qualified under both missing-exit valuations. Every rule, including failures, is shown below.")
    else:
        lines.append(f"Decision: **{summary['decision']}**.")
    lines.append("")
    lines.append("**No live use is authorized.** This is an opportunity screen of independent one-month cohorts, not realized multi-year portfolio CAGR or a self-financing strategy.")
    lines.append("")
    lines.append("## All rules: complete-month economics (monthly excess in bp)")
    lines.append("")
    lines.append("| Rule | Status | Mean net 10bp base | Mean net 10bp stress | Mean excess SPY base 10bp | Median excess SPY base | Mean excess SPY stress | Median excess SPY stress | Mean excess M12 base | Median excess M12 base | Mean excess M12 stress | Mean excess pop. base | Median excess pop. base | Mean excess SPY 25bp base | Mean excess SPY 0bp base |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in rules:
        x = rr[r]
        lines.append(
            f"| {r} | {x['status']} | {x['mean_monthly_return_base_10bp_bp']:.1f} | {x['mean_monthly_return_stress_10bp_bp']:.1f} | "
            f"{x['mean_excess_spy_base_10bp_bp']:.1f} | {x['median_excess_spy_base_10bp_bp']:.1f} | {x['mean_excess_spy_stress_10bp_bp']:.1f} | "
            f"{x['median_excess_spy_stress_10bp_bp']:.1f} | {x['mean_excess_m12_base_10bp_bp']:.1f} | {x['median_excess_m12_base_10bp_bp']:.1f} | "
            f"{x['mean_excess_m12_stress_10bp_bp']:.1f} | {x['mean_excess_population_base_10bp_bp']:.1f} | {x['median_excess_population_base_10bp_bp']:.1f} | "
            f"{x['mean_excess_spy_base_25bp_bp']:.1f} | {x['mean_excess_spy_base_0bp_bp']:.1f} |"
        )
    pop = summary["population_reference"]
    lines.append(f"| POPULATION | reference | {pop['mean_monthly_return_base_10bp_bp']:.1f} | {pop['mean_monthly_return_stress_10bp_bp']:.1f} | {pop['mean_excess_spy_base_10bp_bp']:.1f} | {pop['median_excess_spy_base_10bp_bp']:.1f} | {pop['mean_excess_spy_stress_10bp_bp']:.1f} | — | — | — | — | — | — | — | — |")
    lines.append("")
    lines.append("**Biggest caveat:** the six comparisons share names and dates, use the historical AS05 identity/action panel without a settlement repair, and an apparent positive base advantage can change sign when missing exits are stressed to zero. The panel manifest also has a non-material checksum mismatch for the diagnostic sidecar `validation.json` (all material scoring inputs match their manifest hashes).")
    lines.append("")
    lines.append(f"**Reusable discovery:** the continuous single-purchase 10 bp SPY account reconstructed from raw cached SPY bars and ex-date distributions ended at {_money(summary['spy_reconciliation']['reconstructed_end_nav_10bp'])} versus the reported {_money(summary['spy_reconciliation']['reported_as05_end_nav_10bp'])} (difference ${summary['spy_reconciliation']['absolute_difference']:.4f}); CAGR {_pct(summary['spy_reconciliation']['reconstructed_cagr'])}, max drawdown {_pct(summary['spy_reconciliation']['reconstructed_max_drawdown_signed'])}.")
    lines.append("")
    lines.append("## Missing exits, stress sensitivity and case file")
    lines.append("")
    cs = summary["case_summary"]
    lines.append(f"Case file rows: {cs['total_rule_case_rows']} rule-level rows ({cs['missing_entry_case_rows']} missing-entry, {cs['missing_exit_case_rows']} missing-exit; {cs['unique_issue_asset_period_cases']} unique asset-period issues). Cases are in `{summary['cases_csv_path']}`; counts, dollars and stress contribution to mean monthly return:")
    lines.append("")
    lines.append("| Rule | Missing entries | Missing exits | Missing-exit base value | Missing-exit stress value | Difference | Dividends cash | Stress contribution to mean monthly return (bp) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for r in rules:
        c = cs["by_rule"][r]
        lines.append(f"| {r} | {c['missing_entry_cases']} | {c['missing_exit_cases']} | {_money(c['missing_exit_base_value_sum'])} | {_money(c['missing_exit_stress_value_sum'])} | {_money(c['missing_exit_difference_sum'])} | {_money(c['missing_exit_dividends_cash_sum'])} | {c['stress_contribution_to_mean_monthly_return_bp']:.1f} |")
    lines.append("")
    lines.append("Base retains the last valid split-consistent close strictly before the intended opening exit (no fill fee); stress values the remaining equity claim at zero while preserving known cash flows. Missing entries leave cash uninvested.")
    lines.append("")
    lines.append("## Uncertainty, utilization, costs and subperiods")
    lines.append("")
    lines.append("| Rule | Pos. month base | Pos. month stress | 5th pct base (bp) | Worst interval base (bp) | 2021-23 base (bp) | 2021-23 stress (bp) | 2024-26 base (bp) | 2024-26 stress (bp) | Ex-best-year base (bp) | Ex-best-year stress (bp) | Filled exposure | Unresolved exposure base | Mean cost 10bp ($) | Avg daily utilization | Worst cohort DD | Bootstrap 95% base (bp) | Bootstrap 95% stress (bp) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|")
    for r in rules:
        x = rr[r]
        ci_b = x["bootstrap_mean_excess_spy_base_10bp_ci95_bp"]
        ci_s = x["bootstrap_mean_excess_spy_stress_10bp_ci95_bp"]
        bb = x["best_year_base"]
        bs = x["best_year_stress"]
        lines.append(
            f"| {r} | {_pct(x['positive_month_fraction_base_10bp'])} | {_pct(x['positive_month_fraction_stress_10bp'])} | "
            f"{x['p5_excess_spy_base_10bp_bp']:.1f} | {x['worst_interval_excess_spy_base_10bp_bp']:.1f} | "
            f"{x['mean_excess_spy_2021_23_base_10bp_bp']:.1f} | {x['mean_excess_spy_2021_23_stress_10bp_bp']:.1f} | "
            f"{x['mean_excess_spy_2024_26_base_10bp_bp']:.1f} | {x['mean_excess_spy_2024_26_stress_10bp_bp']:.1f} | "
            f"{bb['excluded_best_year_mean_bp']:.1f} (excl {bb['best_year']}) | {bs['excluded_best_year_mean_bp']:.1f} (excl {bs['best_year']}) | "
            f"{_pct(x['mean_filled_exposure'])} | {_pct(x['mean_unresolved_exposure_base'])} | {_money(x['mean_cost_dollars_10bp'])} | "
            f"{_pct(x['average_daily_marked_utilization'])} | {_pct(x['worst_within_cohort_drawdown'])} | "
            f"[{ci_b[0]:.1f}, {ci_b[1]:.1f}] | [{ci_s[0]:.1f}, {ci_s[1]:.1f}] |"
        )
    lines.append("")
    lines.append(f"Complete-month results cover {summary['selection_audit']['complete_period_count']} intervals; the partial final interval is excluded from ranking and reported separately below.")
    lines.append("")
    lines.append("### Yearly mean monthly excess vs continuous SPY (bp; complete months, base / stress)")
    lines.append("")
    lines.append("| Rule | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (11 complete months) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for r in rules:
        x = rr[r]
        cells = []
        for y in (2021, 2022, 2023, 2024, 2025, 2026):
            b = x["yearly_mean_excess_spy_base_10bp_bp"].get(str(y))
            s = x["yearly_mean_excess_spy_stress_10bp_bp"].get(str(y))
            cells.append(f"{b:.1f} / {s:.1f}" if b is not None else "n/a")
        lines.append(f"| {r} | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("### Partial final interval only (2026-11-30 signal to final close; excluded from decision)")
    lines.append("")
    lines.append("| Rule | Base return 10bp (bp) | Stress return 10bp (bp) | Continuous SPY return 10bp (bp) | Base excess (bp) | Stress excess (bp) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for r in rules:
        p = rr[r]["partial_last_interval"]
        lines.append(f"| {r} | {p['base_return_10bp_bp']:.1f} | {p['stress_return_10bp_bp']:.1f} | {p['spy_continuous_return_10bp_bp']:.1f} | {p['base_excess_spy_10bp_bp']:.1f} | {p['stress_excess_spy_10bp_bp']:.1f} |")
    lines.append("")
    lines.append(f"Bootstrap: {config['bootstrap_draws']} paired {config['bootstrap_block_months']}-month circular block resamples, seed {config['bootstrap_seed']}, identical date draws across all rules and policies; intervals are descriptive and selection uncertainty remains.")
    lines.append("")
    lines.append("## Decision detail and exact failures")
    lines.append("")
    for r in rules:
        x = rr[r]
        lines.append(f"- **{r}** — {x['status']}: " + ("; ".join(x["failures"]) if x["failures"] else "all qualification gates met under both exit valuations."))
    lines.append("")
    lines.append("Gross spread (0 bp) is shown in the first table as `Mean excess SPY 0bp base`; a negative gross spread is distinguished from turnover-driven net failure. Rules are shown even when failing.")
    lines.append("")
    lines.append("## Panel validation and audit")
    lines.append("")
    pv = summary["panel_validation"]
    lines.append(f"- Panel: `{pv['run_dir']}` cache `{pv['cache_dir']}`; {pv['sessions']} sessions, {pv['assets']} assets; manifest fingerprint {pv['cache_manifest_fingerprint']}; material scoring inputs match manifest: {pv['material_inputs_match_manifest']}; manifest issues: {pv['manifest_issues']}.")
    lines.append(f"- Action/data inputs: splits rows {pv['splits_rows']}; dividend rows {pv['dividends_rows']} ({pv['dividend_types']}); confirmed spinoff/corporate-action events {pv['spinoffs_events']}; no shared cache rebuild was performed.")
    sa = summary["selection_audit"]
    lines.append(f"- Selection audit: {sa['signals']} signals; {sa['m12_mismatch_count']} M12 top-100 mismatches against `stage_a/primary_selections.parquet` (logged in run directory); LOWVOL missing scores {sa['lowvol_missing_scores']}; complete periods {sa['complete_period_count']} plus {len(sa['partial_periods'])} partial final interval.")
    sr = summary["spy_reconciliation"]
    matched = sr.get("matched_interval_returns_10bp") or []
    cont = sr.get("continuous_interval_returns_10bp") or []
    matched_mean_bp = float(np.mean(np.array(matched, dtype=float)) * 10000.0) if matched else None
    cont_mean_bp = float(np.mean(np.array(cont, dtype=float)) * 10000.0) if cont else None
    lines.append(f"- Continuous SPY reconciliation: reconstructed 10 bp ending NAV {_money(sr['reconstructed_end_nav_10bp'])} vs reported {_money(sr['reported_as05_end_nav_10bp'])}; absolute difference ${sr['absolute_difference']:.4f}; within $0.01 {sr['within_one_cent']}; CAGR {_pct(sr['reconstructed_cagr'])}; max drawdown {_pct(sr['reconstructed_max_drawdown_signed'])}. Mean monthly SPY return over the 72 intervals: matched round-trip {matched_mean_bp:.1f} bp vs continuous single-purchase interval {cont_mean_bp:.1f} bp at 10 bp. Decisions use continuous SPY interval returns; matched round-trip returns are also saved in the run artifacts.")
    pt = summary["pytest"]
    lines.append(f"- Tests: `tests/test_as07.py` return code {pt['returncode']}; summary {pt['summary']}.")
    lines.append(f"- Data limitations: this panel inherits original AS05 historical identity/action limitations; monthly cohorts reset and do not compound fictional exit proceeds; utilization and worst within-cohort drawdown are descriptive cohort measures, not portfolio CAGR or portfolio drawdown.")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    lines.append("```bash")
    lines.append(summary["command"])
    lines.append("```")
    lines.append("")
    lines.append(f"- Run directory: `{summary['run_dir']}`")
    lines.append(f"- Summary CSV: `{summary['summary_csv_path']}`")
    lines.append(f"- Case CSV: `{summary['cases_csv_path']}`")
    lines.append(f"- Decisions JSON: `{summary['decisions_json_path']}`")
    lines.append(f"- Checksums JSON: `{summary['checksums_json_path']}`")
    lines.append(f"- Artifact manifest: `{summary['artifacts_manifest_path']}`")
    lines.append(f"- Panel manifest hash: `{summary['manifest']['panel_manifest_hash']}`")
    lines.append(f"- Config hash: `{summary['manifest']['config_hash']}`")
    lines.append(f"- Implementation hash: `{summary['manifest']['implementation_hash']}`")
    lines.append(f"- Freeze manifest hash: `{summary['manifest']['freeze_manifest_sha256']}`")
    lines.append(f"- Observed wall time: {_num(summary['timing']['wall_seconds'], 2)} s; peak memory: {_num(summary['timing']['peak_rss_mb'], 1)} MB")
    lines.append("")
    lines.append("Preserve the frozen manifest, panel verification, detailed return matrix and case files on NAS. Only compact evidence is committed.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AS07 offline ranking opportunity study")
    parser.add_argument("--config", default="config/as07_rank_screen_v1.json")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args(argv)
    run_id = args.run_id or f"as07_v1_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    return run_study(args.config, run_id, args.output_root)


if __name__ == "__main__":
    raise SystemExit(main())
