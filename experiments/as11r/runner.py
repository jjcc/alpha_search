"""One-command offline AS11R diagnostics."""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import resource
import subprocess
import sys
import time
from typing import Any, Mapping

import numpy as np

from .common import (
    file_hash, git_state, implementation_hash, jsonable, load_config, object_hash,
    resolve_path, write_csv, write_json, Logger,
)
from .data import build_price_helpers, load_frozen_context
from .opportunity import opportunity_repair_for_study, opportunity_units_rows
from .partition import step3_partition
from .placebo import extract_path_row, run_placebo_paths, summarize_placebo
from .reconcile import load_spy_nav, step1_reproduce
from .report import build_summary_rows, write_report
from .timing import step5_timing


def _add_file(files: list[dict[str, Any]], path: str | Path, label: str) -> None:
    p = Path(path)
    if p.exists() and p.is_file():
        files.append({"label": label, "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    else:
        files.append({"label": label, "path": str(p), "missing": True})


def build_freeze(cfg: Mapping[str, Any], run_id: str) -> dict[str, Any]:
    root = Path(cfg["_repo_root"])
    pkg = Path(__file__).resolve().parent
    files: list[dict[str, Any]] = []
    _add_file(files, cfg["_config_path"], "config")
    for p in sorted(pkg.glob("*.py")):
        _add_file(files, p, f"code_{p.name}")
    _add_file(files, root / "tests" / "test_as11r.py", "tests")
    _add_file(files, resolve_path(cfg["base_batch_config"]), "base_batch_config")
    paths = cfg["paths"]
    _add_file(files, resolve_path(paths["as05r_config"]), "as05r_config")
    _add_file(files, resolve_path(paths["as06_config"]), "as06_config")
    for study, key in (("AS11", "as11_run_dir"), ("AS13", "as13_run_dir")):
        base = resolve_path(paths[key])
        _add_file(files, base / "artifacts_manifest.json", f"{study}_artifacts_manifest")
        _add_file(files, base / "summary.json", f"{study}_summary")
        _add_file(files, base / "opportunity_screen.json", f"{study}_opportunity_screen")
        _add_file(files, base / "daily_signals_meta.json", f"{study}_daily_signals_meta")
        for fname in ("primary_10bp_signal_log.parquet", "primary_10bp_fills.parquet", "primary_10bp_daily.parquet",
                      "primary_10bp_cases.parquet", "control_10bp_signal_log.parquet", "control_10bp_fills.parquet",
                      "control_10bp_daily.parquet", "control_10bp_cases.parquet"):
            _add_file(files, base / "accounts" / fname, f"{study}_account_{fname}")
    as05r = resolve_path(paths["as05r_run_dir"])
    _add_file(files, as05r / "artifacts_manifest.json", "as05r_artifacts_manifest")
    _add_file(files, as05r / "attribution" / "spy_10bp_daily.parquet", "as05r_spy_daily")
    _add_file(files, as05r / "attribution" / "spy_10bp_fills.parquet", "as05r_spy_fills")
    for cd in sorted((as05r / "cache").glob("corrected_*"))[:1]:
        for p in sorted(cd.glob("*")):
            if p.is_file():
                _add_file(files, p, f"as05r_cache_{p.name}")
    fingerprint = object_hash([{"label": f["label"], "path": f["path"], "sha256": f.get("sha256"), "missing": f.get("missing", False)} for f in files])
    return {
        "study_id": "AS11R", "run_id": run_id, "created_at": datetime.now(UTC).isoformat(),
        "config_path": cfg["_config_path"], "config_hash": file_hash(cfg["_config_path"]),
        "implementation_hash": implementation_hash(), "input_fingerprint": fingerprint,
        "settings": {k: v for k, v in cfg.items() if not str(k).startswith("_")},
        "input_files": files, "git": git_state(),
    }


def _write_cases_csv(path: Path, cases: list[dict[str, Any]]) -> None:
    cols = ["asset_id", "ticker", "start_session", "start_date", "end_session", "end_date", "missing_open_days",
            "missing_close_days", "stale_days", "reserved_slot_days", "locked_dollar_days", "value_days",
            "max_age_sessions", "last_mark", "resumed", "end_quantity", "end_last_mark", "end_value",
            "cost_basis", "unrealized_gain"]
    rows = [{k: r.get(k) for k in cols} for r in cases]
    write_csv(path, rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AS11R offline diagnostics")
    parser.add_argument("--config", default="config/as11r_v1.json")
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    cfg["_run_id"] = args.run_id
    out_dir = resolve_path(cfg["paths"]["output_root"]) / args.run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    log = Logger(out_dir / "run.log")
    wall_start = time.monotonic()
    log.log(f"AS11R start run_id={args.run_id} config={cfg['_config_path']}")
    freeze = build_freeze(cfg, args.run_id)
    write_json(out_dir / "freeze_manifest.json", freeze)
    write_json(out_dir / "config_snapshot.json", freeze["settings"])
    log.log(f"Freeze manifest written: impl={freeze['implementation_hash'][:16]} config={freeze['config_hash'][:16]} inputs={freeze['input_fingerprint'][:16]}")

    ctx = load_frozen_context(cfg)
    helpers = build_price_helpers(ctx["stock"])
    spy_dates, spy_nav = load_spy_nav(cfg)
    log.log("Frozen context and split/dividend price helpers loaded")

    # Step 1
    step1 = step1_reproduce(ctx, cfg, log, spy_dates, spy_nav)
    saved_rows = ctx["AS11"]["summary"].get("rows") or []
    step1["saved_spy_rows"] = [r for r in saved_rows if str(r.get("strategy", "")).startswith("SPY_")]
    _write_cases_csv(out_dir / "as11_primary_unresolved_cases.csv", step1["primary"]["cases"])
    _write_cases_csv(out_dir / "as11_control_unresolved_cases.csv", step1["control"]["cases"])
    write_json(out_dir / "step1_reproduction.json", {
        "checks": step1["checks"], "reproduction_passed": step1["reproduction_passed"],
        "primary": {k: v for k, v in step1["primary"].items()}, "control": {k: v for k, v in step1["control"].items()},
        "saved_spy_rows": step1["saved_spy_rows"],
    })
    log.log("AS11R Step1 reproduction complete")

    # Step 2
    step2 = {}
    for study in ("AS11", "AS13"):
        step2[study] = opportunity_repair_for_study(ctx, helpers, study, cfg, log)
    stage_rows = step2["AS11"]["stage_rows"] + step2["AS13"]["stage_rows"]
    write_csv(out_dir / "opportunity_stage_summary.csv", stage_rows)
    unit_rows = opportunity_units_rows(step2)
    write_csv(out_dir / "opportunity_units_comparison.csv", unit_rows)
    write_json(out_dir / "step2_opportunity_repair.json", {
        study: {
            "study": step2[study]["study"], "holding_sessions": step2[study]["holding_sessions"],
            "saved_vs_local_stage0": step2[study]["saved_vs_local_stage0"],
            "corrected": step2[study]["corrected"], "unit_identity": step2[study]["unit_identity"],
            "stage_rows": step2[study]["stage_rows"],
        } for study in ("AS11", "AS13")
    })
    log.log("AS11R Step2 opportunity repair complete (AS13 stops here)")

    # Step 3
    step3 = step3_partition(ctx, cfg, step2["AS11"]["evaluations"]["control"], log)
    step3["event_df"].write_parquet(out_dir / "as11_partition_events.parquet", compression="zstd")
    write_csv(out_dir / "as11_partition_stats.csv", step3["stats_rows"])
    write_csv(out_dir / "as11_date_partitions.csv", step3["date_rows"])
    write_csv(out_dir / "as11_date_paired_comparisons.csv", step3["paired_rows"])
    write_csv(out_dir / "as11_quintile_analysis.csv", step3["quintile_rows"])
    write_csv(out_dir / "as11_quintile_paired_comparisons.csv", step3["quintile_paired_rows"])
    write_json(out_dir / "step3_partition.json", {
        "event_count": step3["event_count"], "primary_in_control_count": step3["primary_in_control_count"],
        "primary_subset_of_control": step3["primary_subset_of_control"],
        "missing_primary_keys_not_in_control": step3["missing_primary_keys_not_in_control"],
        "stats_rows": step3["stats_rows"], "paired_rows": step3["paired_rows"],
        "quintile_rows": step3["quintile_rows"], "quintile_paired_rows": step3["quintile_paired_rows"],
    })
    log.log("AS11R Step3 partition diagnostics complete")

    # Step 4
    placebo = run_placebo_paths(ctx, cfg, log)
    actual_row = extract_path_row(step1["results"]["primary"], seed=0, starting_capital=float(cfg["portfolio"]["starting_capital"]))
    placebo_summary_rows, placebo_by_metric = summarize_placebo(placebo["paths"], actual_row)
    write_csv(out_dir / "as11_placebo_paths.csv", placebo["rows"])
    write_csv(out_dir / "as11_placebo_summary.csv", placebo_summary_rows)
    step4 = {"summary_rows": placebo_summary_rows, "by_metric": placebo_by_metric,
             "actual_row": actual_row, "seeds": placebo["seeds"], "workers": placebo["workers"],
             "paths_count": len(placebo["rows"])}
    write_json(out_dir / "step4_placebo.json", step4)
    log.log("AS11R Step4 placebo diagnostics complete")

    # Step 5
    step5 = step5_timing(ctx, helpers, cfg, step1, log)
    write_csv(out_dir / "as11_opportunity_decomposition.csv", step5["decomposition_rows"])
    write_csv(out_dir / "as11_window_shift.csv", step5["window_shift_rows"])
    write_csv(out_dir / "as11_strongest_year_sensitivity.csv", step5["strongest_year_rows"])
    write_json(out_dir / "as11_funded_delay.json", step5["funded_delay"])
    write_json(out_dir / "as11_unresolved_name_sensitivity.json", step5["largest_unresolved_name_sensitivity"])
    write_json(out_dir / "step5_timing.json", step5)
    log.log("AS11R Step5 timing/sensitivity complete")

    # Tests
    log.log("Running AS11R tests")
    t0 = time.monotonic()
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_as11r.py", "--disable-warnings"],
                          cwd=cfg["_repo_root"], capture_output=True, text=True)
    out_text = proc.stdout + proc.stderr
    (out_dir / "pytest.log").write_text(out_text)
    match = re.search(r"(\d+) passed", out_text)
    pytest_result = {"returncode": proc.returncode,
                     "summary": f"{match.group(1)} passed" if match and proc.returncode == 0 else (next((l.strip() for l in reversed(out_text.splitlines()) if l.strip()), f"returncode={proc.returncode}")),
                     "wall_seconds": time.monotonic() - t0, "log_path": str(out_dir / "pytest.log")}
    write_json(out_dir / "pytest.json", pytest_result)
    log.log(f"AS11R tests: {pytest_result['summary']}")

    # Checks list.
    checks = [{"group": "1_reproduction", **c} for c in step1["checks"]]
    for study in ("AS11", "AS13"):
        s = step2[study]["saved_vs_local_stage0"]
        checks.append({"group": "2_opportunity_repair", "name": f"{study}_original_stage0_reproduction",
                       "status": "PASSED" if all(v["opportunities_match"] and v["gross_mean_match"] and v["net_mean_match"] and v["net_excess_mean_match"] for v in s.values()) else "FAILED",
                       "details": f"saved-vs-local opportunity counts/means match: {json.dumps({k: {kk: vv for kk, vv in v.items() if kk.endswith('match')} for k, v in s.items()})}"})
        checks.append({"group": "2_opportunity_repair", "name": f"{study}_unit_identity_0.001_equals_10bp",
                       "status": "PASSED" if step2[study]["unit_identity"]["verified"] else "FAILED",
                       "details": "0.001 decimal = 0.1% = 10 bp"})
    checks.append({"group": "3_partition", "name": "AS11_primary_subset_of_control",
                   "status": "PASSED" if step3["primary_subset_of_control"] else "FAILED",
                   "details": f"primary keys missing in control={step3['missing_primary_keys_not_in_control']}; events={step3['event_count']}, primary={step3['primary_in_control_count']}"})
    checks.append({"group": "4_placebo", "name": "AS11_placebo_500_deterministic_seeds",
                   "status": "PASSED" if len(placebo["rows"]) == int(cfg["placebo"]["draws"]) and placebo["seeds"] == list(range(int(cfg["placebo"]["seeds_start"]), int(cfg["placebo"]["seeds_end"]) + 1)) else "FAILED",
                   "details": f"paths={len(placebo['rows'])}, seeds={placebo['seeds'][0]}..{placebo['seeds'][-1]}, workers={placebo['workers']}"})
    checks.append({"group": "5_timing", "name": "AS11_funded_delay_matches_saved",
                   "status": "PASSED" if step5["funded_delay"]["delay_matches_saved_ending_nav"] else "FAILED",
                   "details": f"delay ending NAV={step5['funded_delay']['delay_ending_nav']:.2f}; saved match={step5['funded_delay']['delay_matches_saved_ending_nav']}"})
    checks.append({"group": "5_timing", "name": "AS11_decomposition_sum_identity",
                   "status": "PASSED" if all((r.get("sum_first_plus_remainder_minus_total_max_abs") or 0.0) <= 1e-12 for r in step5["decomposition_rows"]) else "FAILED",
                   "details": "first-session + remainder contributions equal total gross normal return"})
    checks.append({"group": "tests", "name": "AS11R_dedicated_tests",
                   "status": "PASSED" if proc.returncode == 0 else "FAILED",
                   "details": pytest_result["summary"]})
    write_json(out_dir / "checks.json", {"checks": checks})

    # Summary rows/report.
    docs_dir = resolve_path(cfg["paths"]["docs_dir"])
    docs_dir.mkdir(parents=True, exist_ok=True)
    docs_paths = {
        "report": str(docs_dir / "AS11R_REPORT.md"),
        "summary": str(docs_dir / "AS11R_SUMMARY.csv"),
        "checksums": str(docs_dir / "AS11R_CHECKSUMS.json"),
    }
    summary_rows = build_summary_rows(
        cfg=cfg, run_id=args.run_id, out_dir=out_dir, step1=step1, step2=step2, step3=step3,
        step4=step4, step5=step5, summary_unit_rows=unit_rows, checks=checks,
        pytest_result=pytest_result, freeze=freeze, wall_seconds=time.monotonic() - wall_start,
    )
    write_csv(docs_paths["summary"], summary_rows)
    write_csv(out_dir / "AS11R_SUMMARY.csv", summary_rows)
    peak_mb = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
    wall = time.monotonic() - wall_start
    write_report(path=Path(docs_paths["report"]), cfg=cfg, run_id=args.run_id, out_dir=out_dir,
                 docs_paths=docs_paths, step1=step1, step2=step2, step3=step3, step4=step4,
                 step5=step5, summary_unit_rows=unit_rows, checks=checks,
                 pytest_result=pytest_result, freeze=freeze, wall_seconds=wall, peak_mb=peak_mb)
    (out_dir / "AS11R_REPORT.md").write_text(Path(docs_paths["report"]).read_text())
    # Checksums/artifacts manifest.
    entries = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name not in {"checksums.json", "artifacts_manifest.json"}:
            entries.append({"label": "run_" + str(p.relative_to(out_dir)), "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for label, p in (("report_docs", Path(docs_paths["report"])), ("summary_docs", Path(docs_paths["summary"]))):
        entries.append({"label": label, "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    checksums = {"study_id": "AS11R", "run_id": args.run_id, "generated_at": datetime.now(UTC).isoformat(),
                 "implementation_hash": freeze["implementation_hash"], "config_hash": freeze["config_hash"],
                 "input_fingerprint": freeze["input_fingerprint"], "artifacts": entries}
    write_json(out_dir / "checksums.json", checksums)
    write_json(docs_paths["checksums"], checksums)
    artifacts = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name != "artifacts_manifest.json":
            artifacts.append({"path": str(p.relative_to(out_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for label, p in (("report_docs", Path(docs_paths["report"])), ("summary_docs", Path(docs_paths["summary"])),
                     ("checksums_docs", Path(docs_paths["checksums"]))):
        artifacts.append({"label": label, "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    write_json(out_dir / "artifacts_manifest.json", {
        "study_id": "AS11R", "run_id": args.run_id, "generated_at": datetime.now(UTC).isoformat(),
        "wall_seconds": wall, "peak_rss_mb": peak_mb, "artifacts": artifacts,
    })
    log.log(f"AS11R complete: wall={wall:.2f}s peak_rss={peak_mb:.1f}MB report={docs_paths['report']} summary={docs_paths['summary']}")
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
