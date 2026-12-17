"""One-command resumable offline verification for AS17, AS19 and AS20."""
from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
import json
from pathlib import Path
import re
import resource
import subprocess
import sys
import time
from typing import Any, Mapping

import numpy as np
import polars as pl

from .as20_verify import c_reconcile_as20, load_sec_facts_frame
from .common import (
    dependency_versions, file_hash, git_state, implementation_hash, jsonable, load_config,
    money, object_hash, resolve_path, write_csv, write_json, StageLogger,
)
from .etf_analysis import (
    a1_reconcile_and_rebuild, a2_as19_diagnostics, a3_circular_shifts_and_reference,
    a4_as19_spell_removals, b_verify_as17_control,
)
from .etf_verify import load_raw_etf
from .reporting import bootstrap_ci, build_summary_rows, load_daily_nav, write_report


def _add_file(files: list[dict[str, Any]], path: str | Path, label: str) -> None:
    p = Path(path)
    if p.exists() and p.is_file():
        files.append({"label": label, "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    else:
        files.append({"label": label, "path": str(p), "missing": True})


def build_freeze_manifest(config: Mapping[str, Any], run_id: str) -> dict[str, Any]:
    root = Path(config["_repo_root"])
    paths = config["paths"]
    files: list[dict[str, Any]] = []
    _add_file(files, config["_config_path"], "config")
    pkg = Path(__file__).resolve().parent
    for p in sorted(pkg.glob("*.py")):
        _add_file(files, p, f"code_{p.name}")
    _add_file(files, root / "tests" / "test_base_verify_01.py", "tests")
    # Raw ETF bars, splits, dividends.
    bar_files = sorted(resolve_path(paths["bar_dir"]).glob("year=*/data.parquet"))
    for p in bar_files:
        _add_file(files, p, f"etf_bars_{p.parent.name}")
    _add_file(files, resolve_path(paths["splits"]), "etf_splits")
    _add_file(files, resolve_path(paths["dividends"]), "etf_dividends")
    # SEC facts inputs.
    facts_dir = resolve_path(paths["sec_facts_dir"])
    _add_file(files, facts_dir / "manifest.json", "sec_facts_manifest")
    for p in sorted(facts_dir.glob("facts-*.parquet")):
        _add_file(files, p, f"sec_facts_{p.name}")
    # AS05R corrected panel cache inputs.
    as05r = resolve_path(paths["as05r_run_dir"])
    _add_file(files, as05r / "artifacts_manifest.json", "as05r_artifacts_manifest")
    for cd in sorted((as05r / "cache").glob("corrected_*"))[:1]:
        for p in sorted(cd.glob("*")):
            if p.is_file():
                _add_file(files, p, f"as05r_cache_{p.name}")
    # Original frozen artifacts read for reconciliation/claims.
    for label, key in (("as17", "as17_run_dir"), ("as19", "as19_run_dir"), ("as20", "as20_run_dir")):
        d = resolve_path(paths[key])
        _add_file(files, d / "artifacts_manifest.json", f"{label}_artifacts_manifest")
        _add_file(files, d / "summary.json", f"{label}_summary")
        for p in sorted((d / "accounts").glob("*")):
            if p.is_file():
                _add_file(files, p, f"{label}_account_{p.name}")
    as18_states = root / "output" / "as18" / "as08_20_v2_20261217_as18" / "as18_breadth_states.json"
    _add_file(files, as18_states, "as18_states")
    # AS19 state and AS17 signal metadata are in run dir root.
    _add_file(files, resolve_path(paths["as19_run_dir"]) / "as19_states.json", "as19_states")
    _add_file(files, resolve_path(paths["as17_run_dir"]) / "as17_signals_meta.json", "as17_signals_meta")
    _add_file(files, as05r / "attribution" / "spy_10bp_daily.parquet", "as05r_spy_daily")
    _add_file(files, as05r / "attribution" / "spy_10bp_fills.parquet", "as05r_spy_fills")
    input_fingerprint = object_hash([{"label": f["label"], "path": f["path"], "sha256": f.get("sha256"), "missing": f.get("missing", False)} for f in files])
    code_hash = implementation_hash(pkg)
    cfg_hash = file_hash(config["_config_path"])
    return {
        "study_id": "AS_BASE_VERIFY_01", "verification_version": config.get("verification_version"),
        "run_id": run_id, "created_at": datetime.now(UTC).isoformat(),
        "config_path": config["_config_path"], "config_hash": cfg_hash,
        "implementation_hash": code_hash,
        "settings": {k: v for k, v in config.items() if not str(k).startswith("_")},
        "input_files": files, "input_fingerprint": input_fingerprint,
        "git": git_state(), "dependencies": dependency_versions(),
    }


def _load_stage_status(path: Path) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text())
    return {}


def _save_stage_status(path: Path, status: dict[str, Any]) -> None:
    write_json(path, status)


def _compute_bootstraps(config: Mapping[str, Any], a1: Mapping[str, Any], b: Mapping[str, Any],
                        c: Mapping[str, Any], raw: Mapping[str, Any], out_dir: Path) -> dict[str, Any]:
    cap = float(config["etf"]["starting_capital"])
    out: dict[str, Any] = {}
    spy_dates = [date.fromisoformat(str(d)) if not isinstance(d, date) else d for d in a1["results"]["SPY_10bp"]["daily_dates"]]
    spy_nav = np.asarray(a1["results"]["SPY_10bp"]["daily_nav"], dtype=float)
    # A1 series.
    as19_dates = [date.fromisoformat(str(d)) if not isinstance(d, date) else d for d in a1["results"]["AS19_10bp"]["daily_dates"]]
    out["AS19_10bp"] = bootstrap_ci(as19_dates, np.asarray(a1["results"]["AS19_10bp"]["daily_nav"], dtype=float), spy_nav, starting_capital=cap, seed=10419)
    as17p_dates = [date.fromisoformat(str(d)) if not isinstance(d, date) else d for d in a1["results"]["AS17_persistent_63d_10bp"]["daily_dates"]]
    out["AS17_persistent_63d_10bp"] = bootstrap_ci(as17p_dates, np.asarray(a1["results"]["AS17_persistent_63d_10bp"]["daily_nav"], dtype=float), spy_nav, starting_capital=cap, seed=20417)
    # B 10bp series.
    for i, strat in enumerate(("AS17_persistent_top3_63d", "AS17_entrants_only", "AS17_rotation_126", "AS17_equal_sectors")):
        res = b["results_10bp"][strat]
        dates = [date.fromisoformat(str(d)) if not isinstance(d, date) else d for d in res["daily_dates"]]
        out[f"B_{strat}_10bp"] = bootstrap_ci(dates, np.asarray(res["daily_nav"], dtype=float), spy_nav, starting_capital=cap, seed=20417 + i)
    # C daily series from saved/current daily parquet files.
    orig_dir = resolve_path(config["paths"]["as20_run_dir"])
    rev_dir = out_dir / "revised_as20"
    c_sources = {
        "C_AS20_original_primary_10bp": (orig_dir / "accounts" / "AS20_primary_10bp_daily.parquet", 20421),
        "C_AS20_original_equal_coverage_10bp": (orig_dir / "accounts" / "equal_coverage_10bp_daily.parquet", 20422),
        "C_AS20_revised_primary_10bp": (rev_dir / "revised_primary_daily.parquet", 20423),
        "C_AS20_revised_equal_coverage_10bp": (rev_dir / "revised_equal_coverage_daily.parquet", 20424),
    }
    for key, (p, seed) in c_sources.items():
        if p.exists():
            dates, nav = load_daily_nav(p)
            out[key] = bootstrap_ci(dates, nav, spy_nav, starting_capital=cap, seed=seed)
        else:
            out[key] = {"available": False, "reason": f"missing {p}"}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Base verification 01 offline runner")
    parser.add_argument("--config", default="config/base_verify_01_v1.json")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--force", action="store_true", help="rebuild stage status for an existing frozen run if inputs/code match")
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    run_id = args.run_id or f"base_verify_01_v1_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    cfg["_run_id"] = run_id
    out_dir = resolve_path(cfg["paths"]["output_root"]) / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    log = StageLogger(out_dir / "run.log")
    wall_start = time.monotonic()
    log.log(f"Base verification 01 run_id={run_id} config={cfg['_config_path']}")

    # Freeze code, input fingerprints and settings before scoring.
    freeze = build_freeze_manifest(cfg, run_id)
    freeze_path = out_dir / "freeze_manifest.json"
    if freeze_path.exists() and not args.force:
        old = json.loads(freeze_path.read_text())
        if old.get("implementation_hash") != freeze["implementation_hash"] or old.get("config_hash") != freeze["config_hash"] or old.get("input_fingerprint") != freeze["input_fingerprint"]:
            raise RuntimeError("Existing run freeze mismatch (code/config/inputs changed). Use a new --run-id or --force only if inputs are unchanged.")
        freeze = old
        log.log("Resuming frozen run; code/config/input fingerprints unchanged")
    else:
        write_json(freeze_path, freeze)
        write_json(out_dir / "config_snapshot.json", freeze["settings"])
    log.log(f"Freeze manifest written: implementation={freeze['implementation_hash'][:16]}... config={freeze['config_hash'][:16]}... inputs={freeze['input_fingerprint'][:16]}...")

    status_path = out_dir / "stage_status.json"
    if args.force:
        stage_status = {}
    else:
        stage_status = _load_stage_status(status_path)
    write_json(out_dir / "verification_checks.json", {"updated_at": datetime.now(UTC).isoformat(), "checks": []})

    raw = load_raw_etf(cfg)
    log.log(f"Raw ETF data loaded: {raw['T']} sessions, validation passed={raw['validation']['passed']}")

    a1 = a1_reconcile_and_rebuild(cfg, raw, log)
    a2 = a2_as19_diagnostics(cfg, raw, a1, log)

    # A3 heavy stage: resumable.
    a3_json = out_dir / "a3_circular_shifts.json"
    as19_shift_file = out_dir / "as19_circular_shifts.parquet"
    as18_shift_file = out_dir / "as18_circular_shifts.parquet"
    if stage_status.get("A3", {}).get("status") == "COMPLETE" and a3_json.exists() and as19_shift_file.exists() and as18_shift_file.exists():
        a3 = json.loads(a3_json.read_text())
        log.log("A3: loaded completed circular-shift outputs from frozen run")
    else:
        a3 = a3_circular_shifts_and_reference(cfg, raw, a1, log)
        stage_status["A3"] = {"status": "COMPLETE", "completed_at": datetime.now(UTC).isoformat()}
        _save_stage_status(status_path, stage_status)

    a4 = a4_as19_spell_removals(cfg, raw, a1, a2, log)
    b = b_verify_as17_control(cfg, raw, a1, log)

    # C heavy stage: resumable.
    c_json = out_dir / "c_as20_verification.json"
    if stage_status.get("C", {}).get("status") == "COMPLETE" and c_json.exists():
        c = json.loads(c_json.read_text())
        log.log("C: loaded completed AS20 verification outputs from frozen run")
    else:
        from experiments.base08_20.stock_data import load_stock_market, monthly_eligible
        cfg["_as05r_config_resolved"] = str(resolve_path(cfg["paths"]["as05r_config"]))
        log.log("C: loading AS05R corrected panel and SEC facts")
        stock_market = load_stock_market(cfg)
        if not stock_market.get("passed", False):
            raise RuntimeError(f"AS05R corrected panel validation failed: {stock_market.get('issues')}")
        elig = monthly_eligible(stock_market)
        facts_frame = load_sec_facts_frame(cfg)
        c = c_reconcile_as20(cfg, stock_market, elig, facts_frame, a1, log)
        stage_status["C"] = {"status": "COMPLETE", "completed_at": datetime.now(UTC).isoformat()}
        _save_stage_status(status_path, stage_status)

    # Independent tests and logs.
    log.log("Running independent tests")
    t0 = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/test_base_verify_01.py", "--disable-warnings"],
        cwd=cfg["_repo_root"], capture_output=True, text=True,
    )
    test_output = proc.stdout + proc.stderr
    (out_dir / "pytest.log").write_text(test_output)
    summary_line = next((line.strip() for line in reversed(test_output.splitlines()) if line.strip()), "")
    match = re.search(r"(\d+) passed", test_output)
    pytest_result = {
        "returncode": proc.returncode,
        "summary": f"{match.group(1)} passed" if match and proc.returncode == 0 else (summary_line or f"returncode={proc.returncode}"),
        "wall_seconds": time.monotonic() - t0,
        "log_path": str(out_dir / "pytest.log"),
    }
    write_json(out_dir / "pytest.json", pytest_result)
    stage_status["pytest"] = {"status": "COMPLETE" if proc.returncode == 0 else "FAILED", "completed_at": datetime.now(UTC).isoformat(), "summary": pytest_result["summary"]}
    _save_stage_status(status_path, stage_status)
    log.log(f"Tests: {pytest_result['summary']} (returncode={proc.returncode})")

    bootstraps = _compute_bootstraps(cfg, a1, b, c, raw, out_dir)
    write_json(out_dir / "bootstraps.json", bootstraps)

    # Prepare docs deliverables.
    docs_dir = resolve_path(cfg["paths"]["docs_dir"])
    docs_dir.mkdir(parents=True, exist_ok=True)
    docs_paths = {
        "report": str(docs_dir / "AS_BASE_VERIFY_01_REPORT.md"),
        "summary": str(docs_dir / "AS_BASE_VERIFY_01_SUMMARY.csv"),
        "spells": str(docs_dir / "AS_BASE_VERIFY_01_SPELLS.csv"),
        "checksums": str(docs_dir / "AS_BASE_VERIFY_01_CHECKSUMS.json"),
    }
    write_csv(docs_paths["spells"], a4["rows"])
    write_csv(out_dir / "AS_BASE_VERIFY_01_SPELLS.csv", a4["rows"])
    summary_rows = build_summary_rows(a1=a1, a2=a2, a3=a3, a4=a4, b=b, c=c,
                                      bootstraps=bootstraps, config=cfg, out_dir=out_dir)
    write_csv(docs_paths["summary"], summary_rows)
    write_csv(out_dir / "AS_BASE_VERIFY_01_SUMMARY.csv", summary_rows)
    # Consolidate checks JSON.
    all_checks = list(a1["checks"]) + list(a2["checks"]) + list(b["checks"]) + list(c["checks"])
    write_json(out_dir / "verification_checks.json", {"updated_at": datetime.now(UTC).isoformat(), "checks": all_checks})

    wall_seconds = time.monotonic() - wall_start
    peak_mb = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
    write_report(path=Path(docs_paths["report"]), a1=a1, a2=a2, a3=a3, a4=a4, b=b, c=c,
                 bootstraps=bootstraps, config=cfg, run_id=run_id, out_dir=out_dir,
                 freeze=freeze, wall_seconds=wall_seconds, peak_rss_mb=peak_mb,
                 pytest_result=pytest_result, docs_paths=docs_paths)
    # Copy report to run dir as well.
    (out_dir / "AS_BASE_VERIFY_01_REPORT.md").write_text(Path(docs_paths["report"]).read_text())
    log.log(f"Wrote consolidated report, summary CSV and spells CSV; wall={wall_seconds:.2f}s peak_rss={peak_mb:.1f}MB")

    # Checksums and artifacts manifest.
    checksum_entries = []
    for label, p in [
        ("config", Path(cfg["_config_path"])), ("freeze_manifest", freeze_path),
        ("report_docs", Path(docs_paths["report"])), ("summary_docs", Path(docs_paths["summary"])),
        ("spells_docs", Path(docs_paths["spells"])),
    ]:
        checksum_entries.append({"label": label, "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name not in {"checksums.json", "artifacts_manifest.json"}:
            checksum_entries.append({"label": "run_" + str(p.relative_to(out_dir)), "path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    checksums = {
        "study_id": "AS_BASE_VERIFY_01", "run_id": run_id, "generated_at": datetime.now(UTC).isoformat(),
        "implementation_hash": freeze["implementation_hash"], "config_hash": freeze["config_hash"],
        "input_fingerprint": freeze["input_fingerprint"], "artifacts": checksum_entries,
    }
    write_json(out_dir / "checksums.json", checksums)
    write_json(docs_paths["checksums"], checksums)
    artifacts = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name != "artifacts_manifest.json":
            artifacts.append({"path": str(p.relative_to(out_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for label, p in (("report_docs", Path(docs_paths["report"])), ("summary_docs", Path(docs_paths["summary"])),
                     ("spells_docs", Path(docs_paths["spells"])), ("checksums_docs", Path(docs_paths["checksums"]))):
        artifacts.append({"path": str(p), "label": label, "bytes": p.stat().st_size, "sha256": file_hash(p)})
    write_json(out_dir / "artifacts_manifest.json", {
        "study_id": "AS_BASE_VERIFY_01", "run_id": run_id, "generated_at": datetime.now(UTC).isoformat(),
        "wall_seconds": wall_seconds, "peak_rss_mb": peak_mb, "artifacts": artifacts,
    })
    stage_status["report"] = {"status": "COMPLETE", "completed_at": datetime.now(UTC).isoformat()}
    _save_stage_status(status_path, stage_status)
    log.log(f"Run complete: report={docs_paths['report']} summary={docs_paths['summary']} spells={docs_paths['spells']}")
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
