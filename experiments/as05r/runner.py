"""One-command resumable AS05R runner.

Command:
  .venv/bin/python -m experiments.as05r.runner \
    --config config/as05r_settlement_v1.json --run-id <new_run_id>
"""
from __future__ import annotations

import argparse
from datetime import UTC, date, datetime
import json
import math
from pathlib import Path
import resource
import subprocess
import sys
import time
import traceback
from collections import Counter
from typing import Any, Mapping

import numpy as np
import polars as pl

from .audit_reconcile import reconcile_frozen_as05, run_audit_fixtures
from .common import (
    append_attempt,
    dependency_versions,
    file_hash,
    git_state,
    implementation_hash,
    load_config,
    object_hash,
    public_config,
    resolve_path,
    source_manifest,
    stage_fingerprint,
    write_json,
)
from .data import (
    build_corrected_dataset,
    build_econ_segment_lookup,
    find_as05_cache,
    load_corrected_cache,
    map_old_asset_to_econ_on_date,
)
from .evaluate import run_attribution
from .inventory import (
    classify_cases,
    compact_case_rows,
    enumerate_run_cases,
    merge_classified_cases,
    summarize_cases,
)
from .market import (
    build_corrected_market,
    load_as05_frozen_data,
    mapped_original_schedule,
)
from .reconcile import reconcile_corrected_ledger
from .report import build_report


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, (date, datetime)):
        return str(v)
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, np.ndarray):
        return [_jsonable(x) for x in v.tolist()]
    return v


def _siblings(config: Mapping[str, Any]) -> dict[str, Any]:
    repo = Path(config.get("_repo_root", "."))
    parent = repo.parent
    ws = parent / "wsTrade"
    out = {}
    for name, candidates in (
        ("stockcore", [ws / "stockcore", parent / "stockcore"]),
        ("ema_geometry", [ws / "ema_geometry", parent / "ema_geometry"]),
        ("momentum_burst", [ws / "momentum_burst", parent / "momentum_burst"]),
    ):
        found = next((p for p in candidates if p.exists()), None)
        out[name] = {
            "path": str(found) if found else str(candidates[0]),
            "exists": found is not None,
            "readme_sha256": file_hash(found / "README.md") if found and (found / "README.md").exists() else None,
            "prep_files_sample": sorted([str(p.name) for p in found.glob("*")])[:30] if found else [],
        }
    return out


class StageManager:
    def __init__(self, run_dir: Path, config: Mapping[str, Any], manifest_hash: str):
        self.run_dir = run_dir
        self.config = config
        self.manifest_hash = manifest_hash
        self.stage_dir = run_dir / "stages"
        self.attempt_log = run_dir / "attempts.jsonl"

    def fingerprint(self, stage: str, extra: Any = None) -> str:
        return stage_fingerprint(stage, self.config, self.manifest_hash, extra)

    def completed(self, stage: str, fingerprint: str) -> dict[str, Any] | None:
        marker = self.stage_dir / f"{stage}.json"
        if not marker.exists():
            return None
        payload = json.loads(marker.read_text())
        if payload.get("fingerprint") == fingerprint and payload.get("status") == "completed":
            append_attempt(self.attempt_log, {"stage": stage, "status": "skipped_completed", "fingerprint": fingerprint})
            return payload
        append_attempt(self.attempt_log, {
            "stage": stage, "status": "refused_changed_fingerprint",
            "expected_fingerprint": payload.get("fingerprint"), "current_fingerprint": fingerprint,
        })
        raise RuntimeError(f"stage {stage} has a different completed fingerprint; refusing to overwrite")

    def start(self, stage: str, fingerprint: str) -> None:
        append_attempt(self.attempt_log, {"stage": stage, "status": "started", "fingerprint": fingerprint})

    def finish(self, stage: str, fingerprint: str, payload: Mapping[str, Any]) -> None:
        marker = self.stage_dir / f"{stage}.json"
        if marker.exists():
            old = json.loads(marker.read_text())
            if old.get("fingerprint") != fingerprint:
                append_attempt(self.attempt_log, {"stage": stage, "status": "refused_changed_fingerprint", "current_fingerprint": fingerprint})
                raise RuntimeError(f"stage {stage} marker changed; refusing to overwrite")
        else:
            write_json(marker, {"stage": stage, "fingerprint": fingerprint, "status": "completed", "completed_at": datetime.now(UTC).isoformat(), **dict(payload)})
        append_attempt(self.attempt_log, {"stage": stage, "status": "completed", "fingerprint": fingerprint})

    def fail(self, stage: str, fingerprint: str, exc: BaseException) -> None:
        append_attempt(self.attempt_log, {
            "stage": stage, "status": "failed", "fingerprint": fingerprint,
            "error_type": type(exc).__name__, "message": str(exc),
        })


def _frozen_inventory(frozen_data: Mapping[str, Any]) -> dict[str, Any]:
    run_dir: Path = frozen_data["run_dir"]
    sessions = frozen_data["sessions"]
    start = sessions.index(date.fromisoformat("2021-01-04"))
    end = sessions.index(date.fromisoformat("2026-12-14"))
    fills = pl.read_parquet(run_dir / "stage_a" / "primary_fills_carry_10bp.parquet")
    actions = pl.read_parquet(run_dir / "stage_a" / "primary_actions_carry_10bp.parquet")
    exc = pl.read_parquet(run_dir / "stage_a" / "primary_exceptions_carry_10bp.parquet")
    return enumerate_run_cases(
        "row1_frozen_carry", frozen_data["market"], fills, actions, frozen_data["schedule"],
        start_session=start, end_session=end, tickers=frozen_data["market"].tickers, exceptions=exc,
    )


def _load_run_parquet(dir_: Path, name: str) -> Any:
    p = dir_ / name
    if not p.exists():
        raise FileNotFoundError(f"missing required attribution artifact: {p}")
    return pl.read_parquet(p)


def run(config_path: str, run_id: str, output_root_override: str | None = None) -> int:
    wall_start = time.monotonic()
    config = load_config(config_path)
    output_root = Path(output_root_override).resolve() if output_root_override else resolve_path(config, "output_root")
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir = output_root / run_id
    command = (
        f".venv/bin/python -m experiments.as05r.runner --config {config_path} --run-id {run_id}"
        + (f" --output-root {output_root_override}" if output_root_override else "")
    )
    manifest = source_manifest(config)
    if any(x.get("missing") for x in manifest["files"]):
        raise FileNotFoundError("missing configured AS05R inputs")
    manifest_hash = object_hash({
        "files": manifest["files"],
        "as05_run_dir": manifest["as05_run_dir"]["files"] if manifest["as05_run_dir"].get("exists") else [],
    })
    config_hash = object_hash(public_config(config))
    impl_hash = implementation_hash()
    git = git_state(Path(config.get("_repo_root", ".")))
    freeze = {
        "study_id": config["study_id"], "run_id": run_id, "created_at": datetime.now(UTC).isoformat(),
        "config_path": config.get("_config_path"), "config": public_config(config),
        "config_hash": config_hash, "manifest_hash": manifest_hash,
        "source_manifest": manifest, "implementation_hash": impl_hash,
        "git": git, "dependencies": dependency_versions(),
        "seed": config["seed"], "dates": config["dates"],
        "event_rules": config["event_rules"], "gates": config["gates"],
        "exclusions": config["universe"], "decision_rules": config["decision_rules"],
        "siblings": _siblings(config),
    }
    freeze_fp = object_hash({k: freeze[k] for k in ("config_hash", "manifest_hash", "implementation_hash", "seed", "dates", "event_rules", "gates")})
    if run_dir.exists():
        freeze_path = run_dir / "freeze_manifest.json"
        if not freeze_path.exists():
            raise FileExistsError(f"run directory exists without manifest; refusing to overwrite: {run_dir}")
        old = json.loads(freeze_path.read_text())
        old_fp = object_hash({k: old.get(k) for k in ("config_hash", "manifest_hash", "implementation_hash", "seed", "dates", "event_rules", "gates")})
        if old_fp != freeze_fp:
            append_attempt(run_dir / "attempts.jsonl", {"stage": "freeze_manifest", "status": "refused_changed_fingerprint", "old_fingerprint": old_fp, "new_fingerprint": freeze_fp})
            raise RuntimeError(f"run {run_id} exists with changed fingerprint; refusing to overwrite")
        if (run_dir / "summary.json").exists():
            existing = json.loads((run_dir / "summary.json").read_text())
            print(json.dumps({"run_id": run_id, "decision": existing.get("decision"), "resumed_completed_run": True, "run_dir": str(run_dir)}, sort_keys=True))
            return 0
    else:
        run_dir.mkdir(parents=True, exist_ok=False)
        write_json(run_dir / "freeze_manifest.json", freeze)
        write_json(run_dir / "config_snapshot.json", public_config(config))

    stages = StageManager(run_dir, config, manifest_hash)
    current_stage = "init"
    try:
        # ---------------- frozen data and audit/reconciliation stage
        current_stage = "audit_reconcile"
        frozen_data = load_as05_frozen_data(config)
        frozen_inventory = _frozen_inventory(frozen_data)
        audit_fp = stages.fingerprint("audit_reconcile")
        marker = stages.completed("audit_reconcile", audit_fp)
        if marker is not None:
            audit_fixtures = json.loads((run_dir / "audit_fixtures.json").read_text())
            reconciliation = json.loads((run_dir / "reconciliation_frozen.json").read_text())
        else:
            stages.start("audit_reconcile", audit_fp)
            try:
                audit_fixtures = run_audit_fixtures()
                write_json(run_dir / "audit_fixtures.json", _jsonable(audit_fixtures))
                reconciliation = reconcile_frozen_as05(config, frozen_data, frozen_inventory)
                write_json(run_dir / "reconciliation_frozen.json", _jsonable(reconciliation))
                write_json(run_dir / "frozen_inventory.json", _jsonable({
                    "stats": {
                        "cases": len(frozen_inventory["cases"]),
                        "ending_cases": sum(1 for c in frozen_inventory["cases"] if c.get("ending_case")),
                        "logged_stale_mark_rows": frozen_inventory["logged_stale_mark_rows"],
                        "daily_missing_close_days": frozen_inventory["daily_missing_close_days"],
                        "daily_missing_open_days": frozen_inventory["daily_missing_open_days"],
                        "held_position_days": frozen_inventory["held_position_days"],
                    },
                    "cases": frozen_inventory["cases"],
                }))
                stages.finish("audit_reconcile", audit_fp, {"audit_passed": audit_fixtures.get("passed"), "reconciliation_passed": reconciliation.get("passed")})
            except Exception as exc:
                stages.fail("audit_reconcile", audit_fp, exc)
                raise

        # ---------------- pytest fixture suite
        current_stage = "fixtures_pytest"
        pytest_fp = stages.fingerprint("fixtures_pytest")
        marker = stages.completed("fixtures_pytest", pytest_fp)
        if marker is not None:
            pytest_result = marker["result"]
        else:
            stages.start("fixtures_pytest", pytest_fp)
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "tests/test_as05r.py"],
                cwd=Path(config.get("_repo_root", ".")), capture_output=True, text=True,
            )
            lines = [x for x in proc.stdout.strip().splitlines() if x.strip()]
            pytest_result = {
                "returncode": int(proc.returncode),
                "summary": lines[-1] if lines else "",
                "stdout_tail": proc.stdout[-3000:], "stderr_tail": proc.stderr[-1000:],
            }
            write_json(run_dir / "pytest_fixtures.json", _jsonable(pytest_result))
            stages.finish("fixtures_pytest", pytest_fp, {"result": pytest_result})
            if proc.returncode != 0:
                stages.fail("fixtures_pytest", pytest_fp, RuntimeError("AS05R fixture tests failed"))

        # ---------------- corrected identity/panel cache
        current_stage = "corrected_panel"
        panel_fp = stages.fingerprint("corrected_panel", {"panel_version": "as05r-panel-v1"})
        cache_root = run_dir / "cache"
        cache_root.mkdir(parents=True, exist_ok=True)
        cache_dir = cache_root / f"corrected_{panel_fp[:20]}"
        marker = stages.completed("corrected_panel", panel_fp)
        if marker is not None:
            corrected_data = load_corrected_cache(Path(marker["cache_dir"]))
        else:
            stages.start("corrected_panel", panel_fp)
            try:
                if cache_dir.exists() and (cache_dir / "meta.json").exists():
                    corrected_data = load_corrected_cache(cache_dir)
                elif cache_dir.exists():
                    raise RuntimeError(f"incomplete immutable corrected cache exists: {cache_dir}")
                else:
                    as05_cache = find_as05_cache(resolve_path(config, "as05_run_dir"))
                    corrected_data = build_corrected_dataset(
                        config, resolve_path(config, "as05_run_dir"), as05_cache, cache_dir=cache_dir
                    )
                stages.finish("corrected_panel", panel_fp, {"cache_dir": str(cache_dir)})
            except Exception as exc:
                stages.fail("corrected_panel", panel_fp, exc)
                raise
        corrected_market = build_corrected_market(corrected_data)
        mapped_schedule, mapping_flags = mapped_original_schedule(config, corrected_data)

        # ---------------- attribution runs
        current_stage = "attribution"
        attribution_fp = stages.fingerprint("attribution", {"panel": panel_fp})
        marker = stages.completed("attribution", attribution_fp)
        if marker is not None:
            attribution = json.loads((run_dir / "attribution" / "attribution_summary.json").read_text())
        else:
            stages.start("attribution", attribution_fp)
            try:
                out = run_attribution(
                    config, frozen_data, frozen_inventory, corrected_data, corrected_market,
                    mapped_schedule, mapping_flags, detailed_dir=run_dir / "attribution",
                )
                attribution = _jsonable(out["attribution"])
                write_json(run_dir / "attribution" / "attribution_summary.json", attribution)
                write_json(run_dir / "attribution" / "mapping_flags.json", _jsonable(mapping_flags))
                stages.finish("attribution", attribution_fp, {"summary": "attribution/attribution_summary.json"})
            except Exception as exc:
                stages.fail("attribution", attribution_fp, exc)
                raise

        # ---------------- corrected ledger replay (independent to one cent)
        current_stage = "corrected_replay"
        replay_fp = stages.fingerprint("corrected_replay", {"attribution": attribution_fp})
        marker = stages.completed("corrected_replay", replay_fp)
        if marker is not None:
            replay_results = marker["replay"]
        else:
            stages.start("corrected_replay", replay_fp)
            sessions = frozen_data["sessions"]
            start_session = sessions.index(date.fromisoformat(config["dates"]["first_entry_open"]))
            end_session = sessions.index(date.fromisoformat(config["dates"]["end"]))
            replay_results = {}
            for run_key, market, prefix in (
                ("row2_corrected_bookkeeping", frozen_data["market"], "row2_carry_10bp"),
                ("row3_continuity_settlement", corrected_market, "row3_carry_10bp"),
                ("row4_corrected_primary", corrected_market, "row4_carry_10bp"),
            ):
                daily = _load_run_parquet(run_dir / "attribution", f"{prefix}_daily.parquet").sort("trade_date")
                fills = _load_run_parquet(run_dir / "attribution", f"{prefix}_fills.parquet")
                actions = _load_run_parquet(run_dir / "attribution", f"{prefix}_actions.parquet")
                rr = reconcile_corrected_ledger(
                    market, fills, actions, start_session=start_session, end_session=end_session,
                    starting_capital=float(config["portfolio"]["starting_capital"]),
                    cost_bps=float(config["costs_bps_per_side"]["primary"]),
                    expected_nav_carry=daily["nav_carry"].to_numpy(),
                    expected_nav_stress=daily["nav_stress_zero"].to_numpy(),
                )
                replay_results[run_key] = rr
            write_json(run_dir / "corrected_ledger_replay.json", _jsonable(replay_results))
            stages.finish("corrected_replay", replay_fp, {"replay": replay_results})
            if not all(v.get("passed") for v in replay_results.values()):
                stages.fail("corrected_replay", replay_fp, RuntimeError("corrected ledger replay failed"))

        # ---------------- interrupted-case census and evidence classification
        current_stage = "inventory_cases"
        inventory_fp = stages.fingerprint("inventory_cases", {"attribution": attribution_fp, "replay": replay_fp})
        marker = stages.completed("inventory_cases", inventory_fp)
        if marker is not None:
            inventory_summary = json.loads((run_dir / "inventory_summary.json").read_text())
        else:
            stages.start("inventory_cases", inventory_fp)
            try:
                sessions = frozen_data["sessions"]
                start_session = sessions.index(date.fromisoformat(config["dates"]["first_entry_open"]))
                end_session = sessions.index(date.fromisoformat(config["dates"]["end"]))
                attr_dir = run_dir / "attribution"
                run_cases: dict[str, list[dict[str, Any]]] = {}
                # Frozen row.
                frozen_cases = list(frozen_inventory["cases"])
                # Row2 on frozen asset universe (same IDs as frozen).
                row2_fills = _load_run_parquet(attr_dir, "row2_carry_10bp_fills.parquet")
                row2_actions = _load_run_parquet(attr_dir, "row2_carry_10bp_actions.parquet")
                row2_exc = _load_run_parquet(attr_dir, "row2_carry_10bp_exceptions.parquet")
                r2 = enumerate_run_cases(
                    "row2_corrected_bookkeeping", frozen_data["market"], row2_fills, row2_actions,
                    frozen_data["schedule"], start_session=start_session, end_session=end_session,
                    tickers=frozen_data["market"].tickers, exceptions=row2_exc,
                )
                run_cases["row2_corrected_bookkeeping"] = r2["cases"]
                # Row3 corrected economic universe with mapped original selections.
                row3_fills = _load_run_parquet(attr_dir, "row3_carry_10bp_fills.parquet")
                row3_actions = _load_run_parquet(attr_dir, "row3_carry_10bp_actions.parquet")
                row3_exc = _load_run_parquet(attr_dir, "row3_carry_10bp_exceptions.parquet")
                r3 = enumerate_run_cases(
                    "row3_continuity_settlement", corrected_market, row3_fills, row3_actions,
                    mapped_schedule, start_session=start_session, end_session=end_session,
                    tickers=corrected_data["tickers"], exceptions=row3_exc,
                )
                run_cases["row3_continuity_settlement"] = r3["cases"]
                # Row4 corrected primary.
                row4_fills = _load_run_parquet(attr_dir, "row4_carry_10bp_fills.parquet")
                row4_actions = _load_run_parquet(attr_dir, "row4_carry_10bp_actions.parquet")
                row4_exc = _load_run_parquet(attr_dir, "row4_carry_10bp_exceptions.parquet")
                r4 = enumerate_run_cases(
                    "row4_corrected_primary", corrected_market, row4_fills, row4_actions,
                    corrected_data["corrected_schedule"], start_session=start_session,
                    end_session=end_session, tickers=corrected_data["tickers"], exceptions=row4_exc,
                )
                run_cases["row4_corrected_primary"] = r4["cases"]
                run_cases["row1_frozen_carry"] = frozen_cases
                all_raw_tickers = sorted({c["ticker"] for cases in run_cases.values() for c in cases})
                bar_files = sorted(resolve_path(config, "bar_dir").glob("year=*/data.parquet"))
                raw_bars = (
                    pl.scan_parquet([str(p) for p in bar_files], hive_partitioning=True)
                    .select("ticker", "ts")
                    .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("trade_date"))
                    .filter(pl.col("ticker").is_in(all_raw_tickers) & (pl.col("trade_date") <= date.fromisoformat(config["dates"]["end"])))
                    .select("ticker", "trade_date").unique().collect()
                )
                dated_raw = pl.read_parquet(resolve_path(config, "dated_directory")).with_columns(
                    pl.col("as_of_date").str.slice(0, 10).str.to_date()
                )
                master_raw = pl.read_parquet(resolve_path(config, "security_master"))
                ca_raw = pl.read_parquet(resolve_path(config, "corporate_actions"))
                run_info = {
                    "row1_frozen_carry": {"kind": "as05"},
                    "row2_corrected_bookkeeping": {"kind": "as05"},
                    "row3_continuity_settlement": {"kind": "corrected"},
                    "row4_corrected_primary": {"kind": "corrected"},
                }
                classified_by_run: dict[str, list[dict[str, Any]]] = {}
                for run_name, cases in run_cases.items():
                    classified_by_run[run_name] = classify_cases(
                        cases, config=config, corrected_data=corrected_data, as05_frozen=frozen_data,
                        run_info=run_info, raw_bars=raw_bars, dated=dated_raw,
                        master=master_raw, corporate_actions=ca_raw,
                    )
                merged_cases = merge_classified_cases(classified_by_run)
                case_rows = compact_case_rows(merged_cases, config)
                cases_df = pl.DataFrame(case_rows)
                cases_df.write_parquet(run_dir / "cases_all.parquet", compression="zstd")
                csv_df = cases_df.with_columns([
                    pl.col("locked_dollar_days").round(2),
                    pl.col("value_days").round(2),
                    pl.col("quantity").round(6),
                    pl.col("last_mark").round(6),
                    pl.col("economic_value").round(2),
                ])
                csv_text = csv_df.write_csv()
                (run_dir / "AS05R_CASES.csv").write_text(csv_text)
                cases_doc_path = resolve_path(config, "cases_csv_path")
                cases_doc_path.parent.mkdir(parents=True, exist_ok=True)
                cases_doc_path.write_text(csv_text)
                frozen_rows = [
                    r for r in case_rows
                    if "row1_frozen_carry" in str(r.get("runs_observed", "")).split(",")
                ]
                inventory_summary = summarize_cases(
                    case_rows, frozen_rows,
                    {
                        "logged_stale_mark_rows": frozen_inventory["logged_stale_mark_rows"],
                        "daily_missing_close_days": frozen_inventory["daily_missing_close_days"],
                        "daily_missing_open_days": frozen_inventory["daily_missing_open_days"],
                    },
                )
                inventory_summary["cases_csv_path"] = str(cases_doc_path)
                inventory_summary["cases_csv_run_path"] = str(run_dir / "AS05R_CASES.csv")
                # Per-run event class counts and unresolved ending statistics for audit and decision.
                inventory_summary["event_classes_by_run"] = {
                    rn: dict(Counter(c.get("event_class") for c in cl))
                    for rn, cl in classified_by_run.items()
                }
                by_run = {}
                for rn, cl in classified_by_run.items():
                    ending = [c for c in cl if c.get("ending_case")]
                    unres = [c for c in ending if c.get("status") != "resolved_by_verified_continuity"]
                    cause_map: dict[str, dict[str, Any]] = {}
                    for c in unres:
                        cls = c.get("event_class") or "unclassified"
                        ent = cause_map.setdefault(cls, {
                            "event_class": cls, "ending_cases": 0, "ending_economic_value": 0.0,
                            "locked_dollar_days": 0.0, "tickers": [],
                        })
                        ent["ending_cases"] += 1
                        ent["ending_economic_value"] += float(c.get("end_value") or 0.0)
                        ent["locked_dollar_days"] += float(c.get("locked_dollar_days") or 0.0)
                        ent["tickers"].append(c.get("ticker"))
                    for ent in cause_map.values():
                        ent["tickers"] = ent["tickers"][:20]
                    by_run[rn] = {
                        "cases": len(cl),
                        "ending_cases": len(ending),
                        "ending_economic_value": float(sum(float(c.get("end_value") or 0.0) for c in ending)),
                        "unresolved_ending_cases": len(unres),
                        "unresolved_ending_economic_value": float(sum(float(c.get("end_value") or 0.0) for c in unres)),
                        "unresolved_ending_locked_dollar_days": float(sum(float(c.get("locked_dollar_days") or 0.0) for c in unres)),
                        "total_locked_dollar_days": float(sum(float(c.get("locked_dollar_days") or 0.0) for c in cl)),
                        "unresolved_ending_by_cause": sorted(
                            cause_map.values(), key=lambda x: (-x["locked_dollar_days"], x["event_class"])
                        ),
                        "top_unresolved_ending_tickers": [
                            c.get("ticker") for c in sorted(
                                unres, key=lambda x: (-float(x.get("locked_dollar_days") or 0.0), str(x.get("ticker")))
                            )[:15]
                        ],
                    }
                inventory_summary["by_run"] = _jsonable(by_run)
                inventory_summary["mapping_flags"] = _jsonable(mapping_flags)
                write_json(run_dir / "inventory_summary.json", _jsonable(inventory_summary))
                stages.finish("inventory_cases", inventory_fp, {"summary": "inventory_summary.json"})
            except Exception as exc:
                stages.fail("inventory_cases", inventory_fp, exc)
                raise

        # ---------------- decision and report
        current_stage = "decision_report"
        row4 = attribution.get("row4_corrected_primary") or {}
        m10 = row4.get("metrics_at_10bp") or {}
        stress10 = (row4.get("stress_metrics_by_cost") or {}).get("10bp") or {}
        carry_class = (row4.get("classification") or {}).get("classification")
        stress_class = (row4.get("stress_classification") or {}).get("classification")
        diag = attribution.get("diagnostics") or {}
        diag_iso = (diag.get("isolate_after_20") or {}).get("classification") or {}
        diag_set = (diag.get("hypothetical_settlement_after_20") or {}).get("classification") or {}
        diag_iso_class = diag_iso.get("classification")
        diag_set_class = diag_set.get("classification")
        ending_unresolved_value = float(m10.get("ending_unresolved_value") or 0.0)
        ending_fraction = m10.get("unresolved_ending_fraction_of_nav")
        ending_claims_fraction = m10.get("unresolved_claims_ending_fraction_of_nav")
        mean_unresolved = float(m10.get("mean_unresolved_exposure") or 0.0)
        tol_end = float(config["gates"]["audit_tolerance_unresolved_ending_fraction_of_nav"])
        tol_mean = float(config["gates"]["audit_tolerance_mean_unresolved_exposure"])
        # Count frozen ending cases that remain unverified after evidence classification.
        cases_df = pl.read_parquet(run_dir / "cases_all.parquet") if (run_dir / "cases_all.parquet").exists() else pl.DataFrame()
        if cases_df.height:
            unresolved_frozen = cases_df.filter(
                pl.col("ending_claim_frozen_as05") & (pl.col("status") != "resolved_by_verified_continuity")
            )
            unresolved_ending_count_frozen = unresolved_frozen.height
            unresolved_ending_value_frozen = float(unresolved_frozen["economic_value"].sum()) if unresolved_frozen.height else 0.0
        else:
            unresolved_frozen = cases_df
            unresolved_ending_count_frozen = 0
            unresolved_ending_value_frozen = 0.0
        unverified_terminal_claims_remain = unresolved_ending_count_frozen > 0
        sensitivity_changes = carry_class != stress_class
        diagnostic_changes = carry_class != diag_iso_class or carry_class != diag_set_class
        ending_tolerance_exceeded = ending_fraction is not None and float(ending_fraction) > tol_end
        mean_tolerance_exceeded = mean_unresolved > tol_mean
        spy_rec = attribution.get("spy_reconciliation") or {}
        spy_passed = all(bool(v.get("passed")) for v in spy_rec.values())
        replay_passed = all(bool(v.get("passed")) for v in replay_results.values())
        reconciliation_passed = bool(
            (audit_fixtures or {}).get("passed")
            and (reconciliation or {}).get("passed")
            and spy_passed and replay_passed
            and pytest_result.get("returncode") == 0
        )
        why_limited: list[str] = []
        if unverified_terminal_claims_remain:
            if sensitivity_changes:
                why_limited.append(f"fixed-order valuation sensitivity changes Stage A decision ({carry_class} vs {stress_class})")
            if diagnostic_changes:
                why_limited.append(f"diagnostics change Stage A decision (isolate={diag_iso_class}, settlement={diag_set_class}, carry={carry_class})")
            if ending_tolerance_exceeded:
                why_limited.append(f"unresolved ending mark {ending_fraction:.2%} of NAV exceeds {tol_end:.0%} audit tolerance")
            if mean_tolerance_exceeded:
                why_limited.append(f"mean unresolved exposure {mean_unresolved:.2%} exceeds {tol_mean:.0%} audit tolerance")
        if not reconciliation_passed:
            decision = "AUDIT_FAILED"
            reason = "reconciliation or fixture audit failed; economic interpretation stopped"
        elif carry_class == "INCONCLUSIVE":
            decision = "INCONCLUSIVE"
            reason = "corrected primary Stage A classification is inconclusive (fewer than four full calendar years)"
        elif unverified_terminal_claims_remain and (sensitivity_changes or diagnostic_changes or ending_tolerance_exceeded or mean_tolerance_exceeded):
            decision = "DATA_LIMITED"
            reason = "unverified terminal claims remain and " + "; ".join(why_limited)
        elif carry_class == "ARCHIVE_EARLY":
            decision = "ARCHIVE_CONFIRMED"
            reason = "corrected primary and fixed-order valuation sensitivity agree on Stage A archive early and residual claims are within frozen audit tolerances"
        elif carry_class == "RUN_STAGE_B":
            decision = "READY_FOR_STAGE_B"
            reason = "Stage A passes under the corrected primary and residuals are within frozen audit tolerances; original Stage B is the next decision"
        else:
            decision = "INCONCLUSIVE"
            reason = f"uncorrected Stage A classification {carry_class} cannot support archive or advance"
        # Smallest missing source/event set by affected dollar-days for unresolved ending claims.
        smallest_missing = {}
        by_run = inventory_summary.get("by_run") or {}
        row4_run = by_run.get("row4_corrected_primary") or {}
        row1_run = by_run.get("row1_frozen_carry") or {}
        def _top_cause(run_stats: Mapping[str, Any]) -> dict[str, Any] | None:
            causes = run_stats.get("unresolved_ending_by_cause") or []
            return causes[0] if causes else None
        top4 = _top_cause(row4_run)
        top1 = _top_cause(row1_run)
        if row4_run or row1_run:
            primary_stats = row4_run if row4_run else row1_run
            top = top4 if top4 else top1
            r4_cases = int(row4_run.get("unresolved_ending_cases", 0))
            r4_value = float(row4_run.get("unresolved_ending_economic_value", 0.0))
            r4_ldd = float(row4_run.get("unresolved_ending_locked_dollar_days", 0.0))
            r1_cases = int(row1_run.get("unresolved_ending_cases", unresolved_ending_count_frozen))
            r1_value = float(row1_run.get("unresolved_ending_economic_value", unresolved_ending_value_frozen))
            r1_ldd = float(row1_run.get("unresolved_ending_locked_dollar_days", 0.0))
            if top is not None:
                smallest_missing = {
                    "description": (
                        f"documented terminal consideration/payment terms and continuity evidence for "
                        f"{r4_cases} unresolved ending cases in the corrected primary "
                        f"(${r4_value:,.2f} ending mark; ${r4_ldd:,.2f} locked dollar-days), and "
                        f"{r1_cases} unresolved frozen AS05 ending claims "
                        f"(${r1_value:,.2f} ending mark; ${r1_ldd:,.2f} locked dollar-days); "
                        f"leading source gap is {top['event_class']} "
                        f"({int(top['ending_cases'])} cases, ${float(top['locked_dollar_days']):,.2f} locked dollar-days)"
                    ),
                    "leading_event_class": top["event_class"],
                    "leading_event_class_ending_cases": int(top["ending_cases"]),
                    "leading_event_class_ending_economic_value": float(top["ending_economic_value"]),
                    "leading_event_class_locked_dollar_days": float(top["locked_dollar_days"]),
                    "event_class": top["event_class"],
                    "ending_cases": r4_cases,
                    "ending_economic_value": r4_value,
                    "locked_dollar_days": r4_ldd,
                    "top_cases": list(row4_run.get("top_unresolved_ending_tickers") or []),
                    "corrected_primary": row4_run,
                    "frozen_ending_claims": row1_run,
                    "all_unresolved_ending_cases": r1_cases,
                    "all_unresolved_ending_economic_value": r1_value,
                    "all_unresolved_ending_locked_dollar_days": r1_ldd,
                }
        decisions = {
            "decision": decision, "reason": reason,
            "reconciliation_passed": reconciliation_passed,
            "audit_fixtures_passed": (audit_fixtures or {}).get("passed"),
            "frozen_reconciliation_passed": (reconciliation or {}).get("passed"),
            "spy_reconciliation_passed": spy_passed,
            "corrected_ledger_replay_passed": replay_passed,
            "fixtures_pytest_returncode": pytest_result.get("returncode"),
            "carry_classification": carry_class,
            "stress_classification": stress_class,
            "diagnostic_isolate_classification": diag_iso_class,
            "diagnostic_settlement_classification": diag_set_class,
            "sensitivity_changes_decision": sensitivity_changes,
            "diagnostic_changes_decision": diagnostic_changes,
            "unverified_terminal_claims_remain": unverified_terminal_claims_remain,
            "unresolved_ending_cases_frozen": int(unresolved_ending_count_frozen),
            "unresolved_ending_value_frozen": float(unresolved_ending_value_frozen),
            "ending_unresolved_value": float(ending_unresolved_value),
            "ending_unresolved_fraction_of_nav": ending_fraction,
            "ending_unresolved_claims_fraction_of_nav": ending_claims_fraction,
            "mean_unresolved_exposure": mean_unresolved,
            "ending_tolerance": tol_end, "mean_tolerance": tol_mean,
            "ending_tolerance_exceeded": ending_tolerance_exceeded,
            "mean_tolerance_exceeded": mean_tolerance_exceeded,
            "why_limited": why_limited,
            "smallest_missing_evidence": smallest_missing,
            "G_points_carry": (row4.get("classification") or {}).get("G_points"),
            "D_points_carry": (row4.get("classification") or {}).get("D_points"),
            "G_points_stress": (row4.get("stress_classification") or {}).get("G_points"),
            "D_points_stress": (row4.get("stress_classification") or {}).get("D_points"),
            "failed_reconciliations": int(m10.get("failed_reconciliations") or 0),
            "daily_reconciliations": int(m10.get("daily_reconciliations") or 0),
        }
        write_json(run_dir / "decisions.json", _jsonable(decisions))
        if corrected_data.get("segments_df") is not None and hasattr(corrected_data.get("segments_df"), "height"):
            segments_count = int(corrected_data["segments_df"].height)
        else:
            segments_count = int(len(corrected_data.get("segments", [])))
        identity_summary = {
            "segments": segments_count,
            "segments_count": segments_count,
            "econ_assets": int(len(corrected_data.get("tickers", [])) - len(corrected_data.get("extra_tickers", []))),
            "continuity_links": len(corrected_data.get("continuity_links", [])),
            "rejected_links_total": len(corrected_data.get("rejected_links", [])),
            "rejected_link_reasons": dict(Counter(x.get("reason") for x in corrected_data.get("rejected_links", []))),
            "split_ambiguous_tickers": corrected_data.get("actions", {}).get("split_ambiguous_tickers", []),
            "mapping_duplicates": len((mapping_flags or {}).get("duplicate_mappings", [])),
            "mapping_unmapped": len((mapping_flags or {}).get("unmapped_orders", [])),
            "mapping_date_aware_remaps": int((mapping_flags or {}).get("date_aware_remap_count", 0)),
            "mapping_date_aware_remap_examples": (mapping_flags or {}).get("date_aware_remaps", [])[:20],
            "extra_tickers": corrected_data.get("extra_tickers", []),
        }
        identity_summary["segments"] = identity_summary["segments_count"]
        # Compare frozen and corrected 253-session eligibility around identity breaks, by signal date.
        try:
            frozen_candidates = pl.read_parquet(frozen_data["cache_dir"] / "monthly_candidates.parquet")
            old_to_econ = corrected_data.get("old_to_econ", {})
            lookup = build_econ_segment_lookup(corrected_data)
            old_elig = frozen_candidates.filter(pl.col("eligible")).with_columns(
                pl.col("signal_date").cast(pl.String).alias("signal_date_str"),
            )
            new_elig = corrected_data["candidates"].filter(pl.col("eligible")).with_columns(
                pl.col("signal_date").cast(pl.String).alias("signal_date_str"),
            )
            old_sets: dict[str, set[int]] = {}
            new_sets: dict[str, set[int]] = {}
            all_dates = set(old_elig["signal_date_str"].unique().to_list()) | set(new_elig["signal_date_str"].unique().to_list())
            for sd in sorted(all_dates):
                dt = date.fromisoformat(sd)
                oset = set()
                for r in old_elig.filter(pl.col("signal_date_str") == sd).iter_rows(named=True):
                    mapped = map_old_asset_to_econ_on_date(
                        lookup, old_to_econ, int(r["asset_id"]), str(r["ticker"]), dt,
                    )
                    if mapped is not None:
                        oset.add(int(mapped))
                old_sets[sd] = oset
                new_sets[sd] = set(int(x) for x in new_elig.filter(pl.col("signal_date_str") == sd)["asset_id"].unique().to_list())
            old_means = [len(old_sets[sd]) for sd in sorted(all_dates)]
            new_means = [len(new_sets[sd]) for sd in sorted(all_dates)]
            common_dates = sum(len(old_sets[sd] & new_sets[sd]) for sd in all_dates)
            added_dates = sum(len(new_sets[sd] - old_sets[sd]) for sd in all_dates)
            removed_dates = sum(len(old_sets[sd] - new_sets[sd]) for sd in all_dates)
            added_assets = set().union(*(new_sets[sd] - old_sets[sd] for sd in all_dates)) if all_dates else set()
            removed_assets = set().union(*(old_sets[sd] - new_sets[sd] for sd in all_dates)) if all_dates else set()
            identity_summary["eligibility_253_session_correction"] = {
                "signal_dates_compared": len(old_means),
                "frozen_mean_eligible": float(np.mean(old_means)) if old_means else 0.0,
                "corrected_mean_eligible": float(np.mean(new_means)) if new_means else 0.0,
                "common_name_dates": int(common_dates),
                "added_name_dates": int(added_dates),
                "removed_name_dates": int(removed_dates),
                "added_unique_economic_assets": len(added_assets),
                "removed_unique_economic_assets": len(removed_assets),
            }
        except Exception as exc:
            identity_summary["eligibility_253_session_correction"] = {"error": f"{type(exc).__name__}: {exc}"}
        timing = {
            "wall_seconds": float(time.monotonic() - wall_start),
            "peak_rss_mb": float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0),
        }
        report_path = resolve_path(config, "report_path")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        decisions_doc_path = report_path.parent / "AS05R_DECISIONS.json"
        checksums_doc_path = report_path.parent / "AS05R_CHECKSUMS.json"
        cases_doc_path = resolve_path(config, "cases_csv_path")
        summary = {
            "study_id": config["study_id"], "run_id": run_id, "generated_at": datetime.now(UTC).isoformat(),
            "decision": decision, "reason": reason, "run_dir": str(run_dir), "command": command,
            "manifest": {
                "config_path": config.get("_config_path"), "config_hash": config_hash,
                "manifest_hash": manifest_hash, "implementation_hash": impl_hash,
                "git": git, "dependencies": dependency_versions(),
                "seed": config["seed"], "siblings": freeze["siblings"],
            },
            "audit_fixtures": audit_fixtures,
            "reconciliation": reconciliation,
            "validation": {
                "corrected_ledger_replay": replay_results,
                "pytest_fixtures": pytest_result,
            },
            "corrected_identity": identity_summary,
            "attribution": attribution,
            "inventory": inventory_summary,
            "decisions": decisions,
            "cases_csv_path": str(cases_doc_path),
            "decisions_json_path": str(decisions_doc_path),
            "checksums_json_path": str(checksums_doc_path),
            "timing": timing,
        }
        write_json(run_dir / "summary.json", _jsonable(summary))
        decisions_doc = {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": summary["generated_at"], "decision": decision, "reason": reason,
            "decisions": _jsonable(decisions),
            "validation": {
                "audit_fixtures_passed": (audit_fixtures or {}).get("passed"),
                "frozen_reconciliation_passed": (reconciliation or {}).get("passed"),
                "spy_reconciliation_passed": spy_passed,
                "corrected_ledger_replay_passed": replay_passed,
                "fixtures_pytest_returncode": pytest_result.get("returncode"),
            },
            "manifest": {
                "config_hash": config_hash, "manifest_hash": manifest_hash,
                "implementation_hash": impl_hash,
            },
        }
        write_json(decisions_doc_path, decisions_doc)
        report_text = build_report(_jsonable(summary), config, run_dir / "AS05R_REPORT.md")
        report_path.write_text(report_text)
        # Artifact checksums after report/summary/cases/decisions are final.
        artifacts = []
        for p in sorted(run_dir.rglob("*")):
            if p.is_file() and p.name != "artifacts_manifest.json":
                artifacts.append({
                    "path": str(p.relative_to(run_dir)), "bytes": p.stat().st_size,
                    "sha256": file_hash(p),
                })
        for extra in (report_path, cases_doc_path, decisions_doc_path):
            artifacts.append({
                "path": str(extra), "bytes": extra.stat().st_size,
                "sha256": file_hash(extra),
            })
        artifacts_manifest = {
            "run_id": run_id, "generated_at": datetime.now(UTC).isoformat(),
            "wall_seconds": timing["wall_seconds"], "peak_rss_mb": timing["peak_rss_mb"],
            "artifacts": artifacts,
        }
        write_json(run_dir / "artifacts_manifest.json", artifacts_manifest)
        docs_checksums = {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": artifacts_manifest["generated_at"],
            "files": {
                **{str(p): {"bytes": p.stat().st_size, "sha256": file_hash(p)}
                   for p in (report_path, cases_doc_path, decisions_doc_path, run_dir / "summary.json",
                              run_dir / "decisions.json", run_dir / "artifacts_manifest.json")},
            },
        }
        write_json(checksums_doc_path, docs_checksums)
        print(json.dumps({
            "run_id": run_id, "decision": decision, "reason": reason,
            "run_dir": str(run_dir), "report": str(report_path),
            "cases_csv": str(cases_doc_path), "decisions": str(decisions_doc_path),
            "checksums": str(checksums_doc_path), "reconciliation_passed": reconciliation_passed,
        }, sort_keys=True, default=str))
        return 0
    except Exception as exc:
        try:
            if run_dir.exists():
                append_attempt(run_dir / "attempts.jsonl", {
                    "stage": current_stage, "status": "failed_exception",
                    "error_type": type(exc).__name__, "message": str(exc),
                    "traceback": traceback.format_exc(limit=5),
                })
        except Exception:
            pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AS05R offline one-command runner")
    parser.add_argument("--config", default="config/as05r_settlement_v1.json")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args(argv)
    run_id = args.run_id or f"as05r_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    return run(args.config, run_id, args.output_root)


if __name__ == "__main__":
    raise SystemExit(main())
