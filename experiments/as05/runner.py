"""One-command offline AS05 runner: validate, freeze, verify, run stages and write summary/report.

Command:
  .venv/bin/python -m experiments.as05.runner \
    --config config/as05_primary_momentum_v1.json --run-id <new_run_id>
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import resource
import sys
import time
import traceback
from typing import Any, Mapping

import numpy as np
import polars as pl

from .config import (
    append_attempt,
    canonical_json,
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
from .data import prepare_panel
from .evaluation import (
    _jsonify,
    _short_metrics,
    compute_metrics,
    load_panel,
    run_stage_a,
    run_stage_b,
)
from .portfolio import DAILY_SCHEMA
from .report import build_report
from .verification import (
    reconstruct_from_ledger,
    reconstruct_spy_raw,
    run_fixture_checks,
    verify_ranks_independently,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _daily_frame_from_result(res: Mapping[str, Any], sessions: list[Any]) -> pl.DataFrame:
    dates = list(res["daily_dates"])
    n = len(dates)
    session_map = {d: i for i, d in enumerate(sessions)}
    return pl.DataFrame({
        "session_index": np.asarray([session_map.get(d, i) for i, d in enumerate(dates)], dtype=np.int32),
        "trade_date": dates,
        "cash": np.asarray(res["daily_cash"], dtype=np.float64),
        "receivables": np.asarray(res["daily_receivables"], dtype=np.float64),
        "market_value": np.asarray(res["daily_market_value"], dtype=np.float64),
        "invested_value": np.asarray(res["daily_invested_value"], dtype=np.float64),
        "locked_value": np.asarray(res["daily_locked_value"], dtype=np.float64),
        "unresolved_value": np.asarray(res["daily_unresolved_value"], dtype=np.float64),
        "unresolved_carry_value": np.asarray(res["daily_unresolved_carry_value"], dtype=np.float64),
        "nav": np.asarray(res["daily_nav"], dtype=np.float64),
        "nav_pre_liquidation": np.asarray(res.get("daily_nav_pre_liquidation", res["daily_nav"]), dtype=np.float64),
        "gross_exposure": np.asarray(res["daily_gross_exposure"], dtype=np.float64),
        "locked_exposure": np.asarray(res["daily_locked_exposure"], dtype=np.float64),
        "unresolved_exposure": np.asarray(res["daily_unresolved_exposure"], dtype=np.float64),
        "spendable_cash": np.asarray(res["daily_spendable_cash"], dtype=np.float64),
    })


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
            write_json(marker, {"stage": stage, "fingerprint": fingerprint, "status": "completed", "completed_at": _now(), **dict(payload)})
        append_attempt(self.attempt_log, {"stage": stage, "status": "completed", "fingerprint": fingerprint})

    def fail(self, stage: str, fingerprint: str, exc: BaseException) -> None:
        append_attempt(self.attempt_log, {
            "stage": stage, "status": "failed", "fingerprint": fingerprint,
            "error_type": type(exc).__name__, "message": str(exc),
        })


def _artifact_manifest(run_dir: Path) -> list[dict[str, Any]]:
    entries = []
    for path in sorted(run_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name in {"attempts.jsonl"}:
            # Include the attempt log digest at the end as well; it is still an artifact.
            pass
        rel = str(path.relative_to(run_dir))
        stat = path.stat()
        entries.append({"path": rel, "bytes": stat.st_size, "sha256": file_hash(path)})
    return entries


def _save_stage_a_state(run_dir: Path, stage_a: Mapping[str, Any], metrics: Mapping[Any, Any], config: Mapping[str, Any], sessions: list[Any]) -> None:
    state_dir = run_dir / "stage_a_state"
    state_dir.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, np.ndarray] = {}
    metadata: dict[str, Any] = {}
    for idx, (policy, cost_label) in enumerate([(p, c) for p in ("carry", "zero") for c in ("0bp", "10bp", "25bp", "5bp_bridge")]):
        for kind, source in (("primary", stage_a["_primary_results"][(policy, cost_label)]), ("spy", stage_a["_spy_results"][(policy, cost_label)])):
            for arr_key in (
                "daily_nav", "daily_cash", "daily_receivables", "daily_market_value",
                "daily_invested_value", "daily_locked_value", "daily_unresolved_value",
                "daily_unresolved_carry_value", "daily_gross_exposure", "daily_locked_exposure",
                "daily_unresolved_exposure", "daily_spendable_cash",
            ):
                if arr_key in source:
                    arrays[f"{policy}__{cost_label}__{kind}__{arr_key}"] = np.asarray(source[arr_key], dtype=np.float64)
            metadata[f"{policy}__{cost_label}__{kind}"] = {
                "label": source.get("label"), "mode": source.get("mode"),
                "unresolved_policy": source.get("unresolved_policy"), "cost_bps": source.get("cost_bps"),
                "starting_capital": source.get("starting_capital"), "ending_nav": source.get("ending_nav"),
                "cash": source.get("cash"), "receivables": source.get("receivables"),
                "market_value": source.get("market_value"), "unresolved_value": source.get("unresolved_value"),
                "unresolved_carry_value": source.get("unresolved_carry_value"),
                "fees": source.get("fees"), "fills": source.get("fills"),
                "daily_dates": [str(d) for d in source.get("daily_dates", [])],
                "annual_gross_traded_notional": source.get("annual_gross_traded_notional", {}),
            }
    np.savez_compressed(state_dir / "daily_arrays.npz", **arrays)
    write_json(state_dir / "metadata.json", {
        "metadata": metadata,
        "metrics": {f"{policy}__{cost_label}": {"primary": _short_metrics(metrics[(policy, cost_label)]["primary"]), "spy": _short_metrics(metrics[(policy, cost_label)]["spy"])} for policy in ("carry", "zero") for cost_label in ("0bp", "10bp", "25bp", "5bp_bridge")},
        "classification_by_policy": stage_a["classification_by_policy"],
        "decision": stage_a["decision"], "reason": stage_a["reason"],
        "unresolved_policy_difference": stage_a["unresolved_policy_difference"],
    })


def _load_stage_a_state(run_dir: Path) -> dict[str, Any]:
    state_dir = run_dir / "stage_a_state"
    meta = json.loads((state_dir / "metadata.json").read_text())
    arrays = np.load(state_dir / "daily_arrays.npz")
    stage_a = json.loads((run_dir / "stage_a" / "stage_a_summary.json").read_text())
    stage_a["_metrics"] = {}
    stage_a["_primary_results"] = {}
    stage_a["_spy_results"] = {}
    for policy in ("carry", "zero"):
        for cost_label in ("0bp", "10bp", "25bp", "5bp_bridge"):
            key = f"{policy}__{cost_label}"
            m = meta["metrics"][key]
            # Reattach minimal metric dicts; compute_metrics fields are already saved in stage_a_summary.
            stage_a["_metrics"][(policy, cost_label)] = {"primary": m["primary"], "spy": m["spy"]}
            for kind, bucket in (("primary", stage_a["_primary_results"]), ("spy", stage_a["_spy_results"])):
                info = meta["metadata"][f"{key}__{kind}"]
                res = dict(info)
                res["daily_dates"] = [__import__("datetime").date.fromisoformat(d) for d in info["daily_dates"]]
                for arr_key in (
                    "daily_nav", "daily_cash", "daily_receivables", "daily_market_value",
                    "daily_invested_value", "daily_locked_value", "daily_unresolved_value",
                    "daily_unresolved_carry_value", "daily_gross_exposure", "daily_locked_exposure",
                    "daily_unresolved_exposure", "daily_spendable_cash",
                ):
                    res[arr_key] = np.asarray(arrays[f"{key}__{kind}__{arr_key}"])
                bucket[(policy, cost_label)] = res
    return stage_a


def run(config_path: str, run_id: str, output_root_override: str | None = None) -> int:
    wall_start = time.monotonic()
    config = load_config(config_path)
    output_root = Path(output_root_override).resolve() if output_root_override else resolve_path(config, "output_root")
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir = output_root / run_id
    command = (
        f".venv/bin/python -m experiments.as05.runner --config {config_path} --run-id {run_id}"
        + (f" --output-root {output_root_override}" if output_root_override else "")
    )

    manifest = source_manifest(config)
    if any(item.get("missing") for item in manifest["files"]):
        raise FileNotFoundError("missing configured AS05 inputs")
    manifest_hash = object_hash(manifest["files"])
    config_hash = object_hash(public_config(config))
    impl_hash = implementation_hash()
    git = git_state(Path(config.get("_repo_root", ".")))
    freeze = {
        "study_id": config["study_id"], "run_id": run_id, "created_at": _now(),
        "config_path": config.get("_config_path"), "config": public_config(config),
        "config_hash": config_hash, "manifest_hash": manifest_hash,
        "source_manifest": manifest, "implementation_hash": impl_hash,
        "git": git, "dependencies": dependency_versions(),
        "seed": config["seed"], "control_seed": config["control_seed"],
        "bootstrap_seed": config["bootstrap_seed"],
        "dates": config["dates"], "rules": {
            "universe": config["universe"], "liquidity": config["liquidity"],
            "signal": config["signal"], "portfolio": config["portfolio"],
            "costs_bps_per_side": config["costs_bps_per_side"],
            "execution": config["execution"], "benchmark": config["benchmark"],
        },
        "gates": config["gates"], "stage_b": config["stage_b"],
        "validation_config": config["validation"],
    }
    freeze_fp = object_hash({k: freeze[k] for k in ("config_hash", "manifest_hash", "implementation_hash", "seed", "dates")})
    if run_dir.exists():
        freeze_path = run_dir / "freeze_manifest.json"
        if not freeze_path.exists():
            raise FileExistsError(f"run directory already exists without manifest; refusing to overwrite: {run_dir}")
        old = json.loads(freeze_path.read_text())
        old_fp = object_hash({k: old.get(k) for k in ("config_hash", "manifest_hash", "implementation_hash", "seed", "dates")})
        if old_fp != freeze_fp:
            append_attempt(run_dir / "attempts.jsonl", {
                "stage": "freeze_manifest", "status": "refused_changed_fingerprint",
                "old_fingerprint": old_fp, "new_fingerprint": freeze_fp,
            })
            raise RuntimeError(f"run {run_id} exists with changed fingerprint; refusing to overwrite")
        # Same run: only completed stages can resume. If summary already exists, return it unchanged.
        if (run_dir / "summary.json").exists():
            existing = json.loads((run_dir / "summary.json").read_text())
            print(json.dumps({"run_id": run_id, "decision": existing.get("decision"), "resumed_completed_run": True, "run_dir": str(run_dir)}, sort_keys=True))
            return 0
    else:
        run_dir.mkdir(parents=True, exist_ok=False)
        write_json(run_dir / "freeze_manifest.json", freeze)
        write_json(run_dir / "config_snapshot.json", public_config(config))

    stages = StageManager(run_dir, config, manifest_hash)
    current_stage = "prepare_panel"
    panel_fp = stages.fingerprint("panel_cache")
    try:
        marker = stages.completed("panel_cache", panel_fp)
        if marker is not None:
            cache_dir = Path(marker["cache_dir"])
            panel_manifest = json.loads(marker["panel_manifest"])
        else:
            stages.start("panel_cache", panel_fp)
            panel_manifest, cache_dir = prepare_panel(config, run_dir)
            stages.finish("panel_cache", panel_fp, {
                "cache_dir": str(cache_dir),
                "panel_manifest": json.dumps(panel_manifest, default=str),
            })
        validation = json.loads((cache_dir / "validation.json").read_text())
        write_json(run_dir / "validation.json", validation)
        write_json(run_dir / "panel_manifest.json", panel_manifest)
        panel = load_panel(cache_dir, config)
        sessions = panel["sessions"]
        issuers_by_asset = {
            int(r["asset_id"]): str(r["issuer_id"])
            for r in panel["assets"].select("asset_id", "issuer_id").iter_rows(named=True)
        }

        # Input validation gate.
        if not validation.get("gates", {}).get("passed"):
            current_stage = "validation"
            summary = {
                "study_id": config["study_id"], "run_id": run_id, "generated_at": _now(),
                "decision": "DATA_BLOCKED", "reason": "essential source-quality validation failed",
                "manifest": {"config_hash": config_hash, "manifest_hash": manifest_hash, "implementation_hash": impl_hash},
                "validation_gates": validation.get("gates"),
                "validation_summary": {k: validation.get(k) for k in ("bars", "identity", "universe", "splits", "dividends", "corporate_actions")},
                "run_dir": str(run_dir), "command": command,
            }
            write_json(run_dir / "summary.json", _jsonify(summary))
            print(json.dumps({"run_id": run_id, "decision": "DATA_BLOCKED", "run_dir": str(run_dir)}, sort_keys=True))
            return 2

        # Synthetic accounting fixtures before scoring.
        current_stage = "fixture_checks"
        fixture_fp = stages.fingerprint("fixture_checks")
        marker = stages.completed("fixture_checks", fixture_fp)
        if marker is not None:
            fixture_checks = marker["checks"]
        else:
            stages.start("fixture_checks", fixture_fp)
            fixture_checks = run_fixture_checks(panel)
            stages.finish("fixture_checks", fixture_fp, {"checks": fixture_checks})
        fixtures_passed = all(c.get("passed") for c in fixture_checks)

        # Stage A.
        current_stage = "stage_a"
        stage_a_dir = run_dir / "stage_a"
        stage_a_dir.mkdir(parents=True, exist_ok=True)
        stage_a_fp = stages.fingerprint("stage_a", {"panel": panel_fp})
        marker = stages.completed("stage_a", stage_a_fp)
        if marker is not None:
            stage_a = _load_stage_a_state(run_dir)
        else:
            stages.start("stage_a", stage_a_fp)
            try:
                stage_a = run_stage_a(config, panel, stage_a_dir)
                _save_stage_a_state(run_dir, stage_a, stage_a["_metrics"], config, sessions)
                stages.finish("stage_a", stage_a_fp, {"decision": stage_a["decision"], "reason": stage_a["reason"]})
            except Exception as exc:
                stages.fail("stage_a", stage_a_fp, exc)
                raise
        # Save daily/fills/actions/orders/exceptions for all Stage A paths where available.
        for policy in ("carry", "zero"):
            for label in ("0bp", "10bp", "25bp", "5bp_bridge"):
                pres = stage_a["_primary_results"][(policy, label)]
                spyres = stage_a["_spy_results"][(policy, label)]
                frames = []
                for kind, res in (("primary", pres), ("spy", spyres)):
                    daily = _daily_frame_from_result(res, sessions)
                    daily = daily.with_columns(
                        pl.lit(policy).alias("unresolved_policy"),
                        pl.lit(label).alias("cost_label"),
                        pl.lit(kind).alias("series"),
                    )
                    frames.append(daily)
                daily_all = pl.concat(frames, how="vertical")
                daily_path = stage_a_dir / f"daily_{policy}_{label}.parquet"
                if not daily_path.exists():
                    daily_all.write_parquet(daily_path, compression="zstd")
        for policy in ("carry", "zero"):
            pres = stage_a["_primary_results"][(policy, "10bp")]
            spyres = stage_a["_spy_results"][(policy, "10bp")]
            for kind, res in (("primary", pres), ("spy", spyres)):
                for name in ("fills_df", "actions_df", "orders_df", "exceptions_df", "periods_df"):
                    if name in res:
                        path = stage_a_dir / f"{kind}_{name.replace('_df', '')}_{policy}_10bp.parquet"
                        if not path.exists():
                            res[name].write_parquet(path, compression="zstd")

        # Independent verification before interpretation.
        current_stage = "verification"
        primary_selections = pl.read_parquet(stage_a_dir / "primary_selections.parquet")
        verification: dict[str, Any] = {
            "fixture_checks": fixture_checks,
            "fixtures_passed": fixtures_passed,
        }
        ledger_results = {}
        spy_results = {}
        max_nav_diff = 0.0
        for policy in ("carry", "zero"):
            pres = stage_a["_primary_results"][(policy, "10bp")]
            spyres = stage_a["_spy_results"][(policy, "10bp")]
            start_session = sessions.index(__import__("datetime").date.fromisoformat(config["dates"]["first_entry_open"]))
            end_session = sessions.index(__import__("datetime").date.fromisoformat(config["dates"]["end"]))
            vr = reconstruct_from_ledger(
                panel["market"], pres["fills_df"], pres["actions_df"],
                start_session=start_session, end_session=end_session,
                starting_capital=float(config["portfolio"]["starting_capital"]),
                cost_bps=float(config["costs_bps_per_side"]["primary"]),
                unresolved_policy=policy, expected_nav=pres["daily_nav"],
                issuers_by_asset=issuers_by_asset,
            )
            sr = reconstruct_spy_raw(
                config, panel, cost_bps=float(config["costs_bps_per_side"]["primary"]),
                starting_capital=float(config["portfolio"]["starting_capital"]),
                start_session=start_session, end_session=end_session,
                unresolved_policy=policy, expected_nav=spyres["daily_nav"],
            )
            max_nav_diff = max(max_nav_diff, vr["max_abs_nav_difference"], sr["max_abs_nav_difference"])
            ledger_results[policy] = {k: v for k, v in vr.items() if k not in {"reconstructed_nav", "attribution"}}
            spy_results[policy] = {k: v for k, v in sr.items() if k != "reconstructed_nav"}
            att = vr["attribution"]
            top_rows = sorted(
                (
                    {
                        "asset_id": int(a),
                        "ticker": panel["tickers"][int(a)],
                        "issuer_id": issuers_by_asset.get(int(a), str(a)),
                        "pnl": float(pnl),
                        "dividends": float(att["asset_dividends"].get(int(a), 0.0)),
                    }
                    for a, pnl in att["asset_pnl"].items()
                ),
                key=lambda r: (-r["pnl"], r["ticker"]),
            )
            attribution_policy = {
                "peak_issuer_weight": att["peak_issuer_weight"],
                "peak_issuer_session": att["peak_issuer_session"],
                "peak_issuer_date": str(sessions[att["peak_issuer_session"]]) if att["peak_issuer_session"] is not None else None,
                "mean_top_issuer_weight": att["mean_top_issuer_weight"],
                "pnl_sum": att["pnl_sum"],
                "ending_nav_minus_starting": att["ending_nav_minus_starting"],
                "peak_unresolved_value": att["peak_unresolved_value"],
                "peak_unresolved_session": att["peak_unresolved_session"],
                "peak_unresolved_date": str(sessions[att["peak_unresolved_session"]]) if att["peak_unresolved_session"] is not None else None,
                "peak_unresolved_carry_value": att["peak_unresolved_carry_value"],
                "ending_unresolved_positions": att["ending_unresolved_positions"],
                "top_contributors": top_rows[:20],
            }
            verification[f"ledger_{policy}"] = ledger_results[policy]
            verification[f"spy_{policy}"] = spy_results[policy]
            write_json(run_dir / f"attribution_{policy}.json", attribution_policy)
            (stage_a_dir / f"reconstruction_{policy}.json").write_text(json.dumps(_jsonify({
                **ledger_results[policy], "attribution": attribution_policy,
            }), indent=2, sort_keys=True) + "\n")
        attribution = {
            policy: json.loads((run_dir / f"attribution_{policy}.json").read_text())
            for policy in ("carry", "zero")
        }
        rank_check = verify_ranks_independently(config, panel, primary_selections)
        verification["rank_verification"] = rank_check
        ledger_passed = all(ledger_results[p]["passed"] for p in ("carry", "zero"))
        spy_passed = all(spy_results[p]["passed"] for p in ("carry", "zero"))
        verification.update({
            "max_nav_difference": max_nav_diff,
            "ledger_passed": bool(ledger_passed),
            "spy_passed": bool(spy_passed),
            "passed": bool(fixtures_passed and ledger_passed and spy_passed and rank_check.get("passed")),
        })
        if not verification["passed"]:
            verification["independent_reconciliation_stopped_interpretation"] = True
        # Optional legacy AlphaSearch03 membership/exception comparison when archived artifacts exist locally.
        legacy_artifacts = config.get("paths", {}).get("legacy_as03_artifacts", "artifacts/alphasearch03/stage_one")
        legacy_path = (Path(config.get("_repo_root", ".")) / legacy_artifacts).resolve()
        legacy_comparison = None
        if (legacy_path / "arm_selections.parquet").exists():
            try:
                legacy_sel = pl.read_parquet(legacy_path / "arm_selections.parquet")
                legacy_sel = legacy_sel.filter(pl.col("arm") == "mom_12_1")
                legacy_dates = set(legacy_sel["signal_date"].unique().to_list())
                primary_map = {
                    (r["signal_date"], r["ticker"])
                    for r in primary_selections.select("signal_date", "ticker").iter_rows(named=True)
                }
                common_dates = sorted(set(primary_selections["signal_date"].unique().to_list()) & legacy_dates)
                overlap_rows = []
                for d in common_dates:
                    ours = {
                        r["ticker"] for r in primary_selections.filter(pl.col("signal_date") == d).select("ticker", "rank").iter_rows(named=True)
                    }
                    theirs = {
                        r["ticker"] for r in legacy_sel.filter(pl.col("signal_date") == d).select("ticker", "rank").iter_rows(named=True)
                    }
                    union = ours | theirs
                    overlap_rows.append({
                        "signal_date": str(d), "our_count": len(ours), "legacy_count": len(theirs),
                        "overlap": len(ours & theirs),
                        "overlap_fraction_of_ours": len(ours & theirs) / len(ours) if ours else None,
                        "exact_set_match": ours == theirs,
                    })
                legacy_exc = None
                ledger_file = legacy_path / "rebalance_ledger.parquet"
                if ledger_file.exists():
                    led = pl.read_parquet(ledger_file).filter(pl.col("arm") == "mom_12_1")
                    legacy_exc = {
                        "dates": led.height,
                        "missing_entries": int(led["missing_entries"].sum()) if led.height else 0,
                        "missing_exits": int(led["missing_exits"].sum()) if led.height else 0,
                        "position_slots": int(led["position_slots"].sum()) if led.height else 0,
                    }
                our_exc = None
                periods_file = stage_a_dir / "primary_periods_carry_10bp.parquet"
                if periods_file.exists():
                    ours_periods = pl.read_parquet(periods_file).filter(pl.col("signal_date").is_in(common_dates))
                    our_exc = {
                        "dates": ours_periods.height,
                        "missing_entries": int(ours_periods["missing_entries"].sum()) if ours_periods.height else 0,
                        "locked_holding_slots": int(ours_periods["locked_holdings"].sum()) if ours_periods.height else 0,
                        "partial_fills": int(ours_periods["partial_fills"].sum()) if ours_periods.height else 0,
                        "skipped_fills": int(ours_periods["skipped_fills"].sum()) if ours_periods.height else 0,
                        "position_slots": int(ours_periods["selected_count"].sum()) if ours_periods.height else 0,
                    }
                legacy_comparison = {
                    "available": True, "source_path": str(legacy_path),
                    "common_signal_dates": len(common_dates),
                    "mean_overlap_fraction_of_ours": float(np.mean([r["overlap_fraction_of_ours"] for r in overlap_rows])) if overlap_rows else None,
                    "exact_set_match_dates": int(sum(1 for r in overlap_rows if r["exact_set_match"])),
                    "rows": overlap_rows,
                    "legacy_exception_summary": legacy_exc,
                    "our_common_period_exception_summary": our_exc,
                    "note": "Legacy AlphaSearch03 used a different adjusted source/universe, membership-only turnover cost, and missing-open fallback; differences are labeled, never tuned to reproduce a headline.",
                }
            except Exception as exc:
                legacy_comparison = {"available": False, "error": f"{type(exc).__name__}: {exc}"}
        else:
            legacy_comparison = {"available": False, "source_path": str(legacy_path), "error": "archived AS03 selections not present"}
        verification["legacy_as03_comparison"] = legacy_comparison
        write_json(run_dir / "legacy_as03_comparison.json", _jsonify(legacy_comparison))
        write_json(run_dir / "verification.json", _jsonify(verification))

        decision = stage_a["decision"]
        reason = stage_a["reason"]
        if not verification["passed"]:
            decision = "AUDIT_FAILED"
            reason = "independent reconciliation, raw-rank verification or synthetic fixture failed; economic interpretation stopped"
        stage_b_summary = None
        if decision == "RUN_STAGE_B":
            stage_b_dir = run_dir / "stage_b"
            stage_b_dir.mkdir(parents=True, exist_ok=True)
            stage_b_fp = stages.fingerprint("stage_b", {"stage_a": stage_a_fp})
            marker = stages.completed("stage_b", stage_b_fp)
            if marker is not None:
                stage_b_summary = json.loads((stage_b_dir / "stage_b_summary.json").read_text())
            else:
                stages.start("stage_b", stage_b_fp)
                try:
                    stage_b_summary = run_stage_b(config, panel, stage_a, stage_b_dir)
                    stages.finish("stage_b", stage_b_fp, {"decision": stage_b_summary["decision"], "reason": stage_b_summary["reason"]})
                except Exception as exc:
                    stages.fail("stage_b", stage_b_fp, exc)
                    raise
            decision = stage_b_summary["decision"]
            reason = stage_b_summary["reason"]

        # Assemble summary and report.
        stage_a_public = _jsonify({k: v for k, v in stage_a.items() if not k.startswith("_")})
        stage_b_public = _jsonify(stage_b_summary) if stage_b_summary is not None else None
        timing = {
            "wall_seconds": float(time.monotonic() - wall_start),
            "peak_rss_mb": float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0),
        }
        summary: dict[str, Any] = {
            "study_id": config["study_id"], "run_id": run_id, "generated_at": _now(),
            "decision": decision, "reason": reason,
            "run_dir": str(run_dir), "command": command,
            "manifest": {
                "config_path": config.get("_config_path"), "config_hash": config_hash,
                "manifest_hash": manifest_hash, "implementation_hash": impl_hash,
                "git": git, "dependencies": dependency_versions(),
                "seed": config["seed"], "control_seed": config["control_seed"],
                "bootstrap_seed": config["bootstrap_seed"],
            },
            "validation_gates": validation.get("gates"),
            "validation_summary": {k: validation.get(k) for k in ("bars", "identity", "universe", "splits", "dividends", "corporate_actions")},
            "stage_a": stage_a_public,
            "stage_b": stage_b_public,
            "stage_b_skipped": stage_b_public is None,
            "verification": _jsonify(verification),
            "attribution": attribution,
            "timing": timing,
        }
        write_json(run_dir / "summary.json", _jsonify(summary))
        # Write report into the run directory and the configured docs path.
        report_path = resolve_path(config, "report_path")
        report_text = build_report(_jsonify(summary), config, run_dir / "AS05_REPORT.md")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_text)
        # Artifact manifest after report/summary written; include timing and peak memory.
        summary["timing"] = timing
        write_json(run_dir / "summary.json", _jsonify(summary))
        artifacts = _artifact_manifest(run_dir)
        write_json(run_dir / "artifacts_manifest.json", {
            "run_id": run_id, "generated_at": _now(), "wall_seconds": timing["wall_seconds"],
            "peak_rss_mb": timing["peak_rss_mb"], "artifacts": artifacts,
            "report_path": str(report_path),
        })
        print(json.dumps({
            "run_id": run_id, "decision": decision, "reason": reason,
            "run_dir": str(run_dir), "report": str(report_path),
            "verification_passed": verification["passed"],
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
    parser = argparse.ArgumentParser(description="AS05 offline one-command runner")
    parser.add_argument("--config", default="config/as05_primary_momentum_v1.json")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args(argv)
    run_id = args.run_id or f"as05_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    return run(args.config, run_id, args.output_root)


if __name__ == "__main__":
    raise SystemExit(main())
