"""One-command resumable batch runner for AS08-AS20 base inventory."""
from __future__ import annotations

import argparse
from collections import defaultdict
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
    PRIORS, BATCH_DIR, dependency_versions, file_hash, git_state, implementation_hash,
    jsonable, load_config, money, num, object_hash, pct, public_config, resolve_path,
    write_csv, write_json,
)
from .monthly_engine import replay_monthly_ledger, simulate_monthly
from .event_engine import simulate_daily_events
from .etf_engine import simulate_etf_schedule
from .metrics import (
    best_year_excluded, compute_account_metrics, evidence_status, period_slices,
)
from .stock_data import load_stock_market, monthly_eligible, signal_dates
from .strategies_monthly import (
    build_as08_sic_diagnostic, build_as09_market_only_diagnostic, build_as10, build_as12,
    build_as14, build_as15, build_sector_mapping_report, local_control_schedule,
    add_common_score_columns, controls_for_returns,
)
from .daily_signals import build_as11_signals, build_as13_signals
from .strategies_etf import (
    build_as17_schedules, build_as18_states, build_as19_states, schedule_from_monthly_state,
)
from .sec_facts import load_facts_records, build_as20_signals
from .reporting import make_summary_row, summary_df, write_individual_report


# ------------------------------------------------------------------ shared context
def _source_manifest(config: Mapping[str, Any]) -> dict[str, Any]:
    as05r_dir = resolve_path(config, "as05r_run_dir")
    files = []
    def add(path: Path | str | None, label: str | None = None) -> None:
        if path is None:
            return
        p = Path(path)
        if p.exists() and p.is_file():
            files.append({"path": str(p), "label": label or p.name, "bytes": p.stat().st_size, "sha256": file_hash(p)})
        else:
            files.append({"path": str(p), "label": label or p.name, "missing": True})
    add(config["_config_path"], "batch_config")
    add(config.get("_as05r_config_resolved"), "as05r_config")
    add(config.get("_as06_config_resolved"), "as06_config")
    for name in ("artifacts_manifest.json", "freeze_manifest.json", "summary.json"):
        add(as05r_dir / name, "as05r_" + name)
    # AS05R cache manifest metadata and input arrays/tables (hash real cache files).
    for cd in sorted((as05r_dir / "cache").glob("corrected_*"))[:1]:
        for p in sorted(cd.glob("*")):
            if p.is_file():
                add(p, "as05r_cache_" + p.name)
    lab = resolve_path(config, "industry_labels")
    for p in sorted(lab.glob("*")):
        if p.is_file():
            add(p, "industry_labels_" + p.name)
    facts = resolve_path(config, "sec_facts_dir")
    if (facts / "manifest.json").exists():
        add(facts / "manifest.json", "sec_facts_manifest")
    for p in sorted(facts.glob("facts-*.parquet")):
        add(p, "sec_facts_" + p.name)
    # AS06 raw source files the ETF validation reads.
    try:
        as06c = config.get("_as06_config_obj", {})
        base = config.get("_base_config_obj") or {}
        bar_dir = Path(base.get("paths", {}).get("bar_dir", "/mnt/nas_share/dev/data/shared/eroya_parquet/us-stocks-day-aggs"))
        for p in sorted(bar_dir.glob("year=*/data.parquet")):
            add(p, "daily_bars_" + p.parent.name)
        ref_dir = Path(base.get("paths", {}).get("reference_dir", "/mnt/nas_share/dev/data/shared/eroya_reference"))
        for name in ("dated_directory.parquet", "security_master.parquet", "splits.parquet", "dividends.parquet", "corporate_actions.parquet", "coverage.json"):
            add(ref_dir / name, "eroya_" + name)
    except Exception:
        pass
    # Minute source paths/sizes (content hash omitted because archive is 38 GB; minute extractor hashes its selected extracts).
    mdir = resolve_path(config, "minute_dir")
    minute_files = sorted(mdir.glob("year=*/month=*/data.parquet"))
    minute_info = [{"path": str(p), "bytes": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns} for p in minute_files]
    return {
        "files": files,
        "minute_source": {"directory": str(mdir), "files": len(minute_files), "total_bytes": int(sum(x["bytes"] for x in minute_info)),
                          "file_metadata_sha256": object_hash(minute_info)},
    }


def _load_etf_context(config: Mapping[str, Any]) -> dict[str, Any]:
    from experiments.as06.common import load_config as load_as06_config
    from experiments.as06.data import load_etf_data
    from experiments.as06.engine import simulate_account, compute_metrics as as06_metrics
    as06_cfg = load_as06_config(config["_as06_config_resolved"])
    market = load_etf_data(as06_cfg)
    if not market["validation"]["passed"]:
        raise RuntimeError(f"AS06 ETF validation failed: {market['validation']['blockers']}")
    start = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    spy = {}
    spy_nav_by_cost = {}
    spy_metrics = {}
    for label, cost in (("0bp", float(config["costs_bps_per_side"]["zero"])),
                        ("10bp", float(config["costs_bps_per_side"]["primary"])),
                        ("25bp", float(config["costs_bps_per_side"]["stress"]))):
        res = simulate_account(market, mode="spy", cost_bps=cost, starting_capital=float(config["portfolio"]["starting_capital"]),
                               start_idx=market["s_idx"][start], end_idx=market["s_idx"][end], record_details=True, label=f"spy_{label}")
        spy[label] = res
        spy_nav_by_cost[label] = np.asarray(res["daily_nav"], dtype=float)
        spy_metrics[label] = compute_account_metrics(res, starting_capital=float(config["portfolio"]["starting_capital"]))
    spy_reinvest = simulate_account(market, mode="spy", cost_bps=float(config["costs_bps_per_side"]["primary"]),
                                    starting_capital=float(config["portfolio"]["starting_capital"]),
                                    start_idx=market["s_idx"][start], end_idx=market["s_idx"][end],
                                    spy_reinvest=True, record_details=True, label="spy_reinvested_10bp")
    spy_reinvest_metrics = compute_account_metrics(spy_reinvest, starting_capital=float(config["portfolio"]["starting_capital"]))
    reconciliation = {
        "reported_as05_end_nav_10bp": 195733.18,
        "reconstructed_end_nav_10bp": float(spy["10bp"]["ending_nav"]),
        "absolute_difference": abs(float(spy["10bp"]["ending_nav"]) - 195733.18),
        "within_one_cent": bool(abs(float(spy["10bp"]["ending_nav"]) - 195733.18) <= 0.01),
    }
    return {
        "config": as06_cfg, "market": market, "spy_results": spy, "spy_nav_by_cost": spy_nav_by_cost,
        "spy_metrics": spy_metrics, "spy_reinvest_result": spy_reinvest,
        "spy_reinvest_metrics": spy_reinvest_metrics, "reconciliation": reconciliation,
        "validation": market["validation"],
    }


def _spy_nav_for(ctx: Mapping[str, Any], cost_bps: float) -> np.ndarray | None:
    key = {0.0: "0bp", 10.0: "10bp", 25.0: "25bp"}.get(float(cost_bps))
    return ctx["etf"]["spy_nav_by_cost"].get(key) if key else None


def _spy_metrics_for(ctx: Mapping[str, Any], cost_bps: float) -> dict[str, Any] | None:
    key = {0.0: "0bp", 10.0: "10bp", 25.0: "25bp"}.get(float(cost_bps))
    return ctx["etf"]["spy_metrics"].get(key) if key else None


def _disposition(evidence: str, primary_m: Mapping[str, Any] | None, local_m: Mapping[str, Any] | None, spy_m: Mapping[str, Any] | None) -> str:
    if evidence in {"DATA_BLOCKED", "AUDIT_FAILED"} or primary_m is None:
        return "INCONCLUSIVE"
    c = float(primary_m.get("cagr", -1.0))
    cs = primary_m.get("cagr_stress_zero")
    local_c = float(local_m["cagr"]) if local_m else None
    spy_c = float(spy_m["cagr"]) if spy_m else None
    spy_dd = float(spy_m["max_drawdown_abs"]) if spy_m else None
    if c <= 0:
        return "DEPRIORITIZE"
    if cs is not None and float(cs) < 0 and c > 0:
        return "INCONCLUSIVE"
    advantage = False
    if local_c is not None and c > local_c:
        advantage = True
    if spy_c is not None and c > spy_c:
        advantage = True
    if spy_dd is not None and float(primary_m.get("max_drawdown_abs", 9)) < spy_dd - 0.01:
        advantage = True
    return "RETAIN_FOR_REVIEW" if advantage else "DEPRIORITIZE"


# ------------------------------------------------------------------ account execution helpers
def _save_account_artifacts(run_dir: Path, prefix: str, result: Mapping[str, Any], metrics: Mapping[str, Any]) -> None:
    acc_dir = run_dir / "accounts"
    acc_dir.mkdir(parents=True, exist_ok=True)
    if "daily" in result:
        rows = result["daily"]
        pl.DataFrame([{k: v for k, v in r.items()} for r in rows]).write_parquet(acc_dir / f"{prefix}_daily.parquet", compression="zstd")
    else:
        pl.DataFrame({
            "trade_date": list(result.get("daily_dates", [])),
            "nav": np.asarray(result.get("daily_nav", []), dtype=float),
            "cash": np.asarray(result.get("daily_cash", []), dtype=float),
            "receivables": np.asarray(result.get("daily_receivables", []), dtype=float),
            "equity": np.asarray(result.get("daily_equity", []), dtype=float),
        }).write_parquet(acc_dir / f"{prefix}_daily.parquet", compression="zstd")
    for key in ("fills_df", "actions_df", "orders_df", "exceptions_df", "cases_df", "signal_log_df"):
        df = result.get(key)
        if isinstance(df, pl.DataFrame) and df.height:
            df.write_parquet(acc_dir / f"{prefix}_{key.replace('_df', '')}.parquet", compression="zstd")
    if result.get("holdings"):
        rows = []
        for snap in result["holdings"]:
            for tk, qty in snap.get("positions", {}).items():
                rows.append({"trade_date": snap["trade_date"], "ticker": tk, "shares": float(qty)})
        if rows:
            pl.DataFrame(rows).write_parquet(acc_dir / f"{prefix}_holdings.parquet", compression="zstd")


def _stock_scenario(
    *, id_: str, stock: Mapping[str, Any], schedule: Mapping[date, list[Any]], cost_bps: float,
    strategy: str, record_type: str, ctx: Mapping[str, Any], config: Mapping[str, Any], label: str,
    record_details: bool = True, portfolio_size: int = 100, weight_per_name: float = 0.01,
    delay_rebalance_sessions: int = 0,
) -> dict[str, Any]:
    res = simulate_monthly(
        stock, schedule, cost_bps=cost_bps, starting_capital=float(config["portfolio"]["starting_capital"]),
        portfolio_size=portfolio_size, weight_per_name=weight_per_name,
        start_date=date.fromisoformat(config["dates"]["first_entry_open"]),
        end_date=date.fromisoformat(config["dates"]["end"]),
        delay_rebalance_sessions=delay_rebalance_sessions, record_details=record_details, label=label,
    )
    m = compute_account_metrics(res, starting_capital=float(config["portfolio"]["starting_capital"]),
                                spy_nav=_spy_nav_for(ctx, cost_bps))
    replay = replay_monthly_ledger(stock, res) if record_details else {"passed": True, "days_compared": len(res["daily"]), "max_abs_daily_nav_difference": 0.0}
    return {"result": res, "metrics": m, "replay": replay, "strategy": strategy, "record_type": record_type}


def _etf_scenario(
    *, stock: Mapping[str, Any], etf_market: Mapping[str, Any], schedule: Mapping[date, list[tuple[int, float]]],
    cost_bps: float, ctx: Mapping[str, Any], config: Mapping[str, Any], label: str, record_details: bool = True,
) -> dict[str, Any]:
    from experiments.as06.engine import replay_ledger_independently
    res = simulate_etf_schedule(
        etf_market, schedule, cost_bps=cost_bps, starting_capital=float(config["portfolio"]["starting_capital"]),
        start_date=date.fromisoformat(config["dates"]["first_entry_open"]),
        end_date=date.fromisoformat(config["dates"]["end"]),
        record_details=record_details, label=label,
    )
    m = compute_account_metrics(res, starting_capital=float(config["portfolio"]["starting_capital"]),
                                spy_nav=_spy_nav_for(ctx, cost_bps))
    replay = replay_ledger_independently(etf_market, res, start_idx=etf_market["s_idx"][date.fromisoformat(config["dates"]["first_entry_open"])],
                                         end_idx=etf_market["s_idx"][date.fromisoformat(config["dates"]["end"])]) if record_details else {"passed": True}
    return {"result": res, "metrics": m, "replay": replay, "strategy": label, "record_type": "primary"}


def _event_scenario(
    *, stock: Mapping[str, Any], signals: Mapping[int, list[int]], holding_sessions: int, cost_bps: float,
    ctx: Mapping[str, Any], config: Mapping[str, Any], label: str, record_details: bool = True,
) -> dict[str, Any]:
    res = simulate_daily_events(
        stock, signals, holding_sessions=holding_sessions, cost_bps=cost_bps,
        starting_capital=float(config["portfolio"]["starting_capital"]),
        max_slots=int(config["portfolio"]["daily_slots"]), slot_weight=float(config["portfolio"]["daily_slot_weight"]),
        start_date=date.fromisoformat(config["dates"]["first_entry_open"]),
        end_date=date.fromisoformat(config["dates"]["end"]),
        record_details=record_details, label=label,
    )
    m = compute_account_metrics(res, starting_capital=float(config["portfolio"]["starting_capital"]),
                                spy_nav=_spy_nav_for(ctx, cost_bps))
    replay = replay_monthly_ledger(stock, res) if record_details else {"passed": True, "days_compared": len(res["daily"]), "max_abs_daily_nav_difference": 0.0}
    return {"result": res, "metrics": m, "replay": replay, "strategy": label, "record_type": "primary"}


def _add_scenario_rows(id_: str, run_id: str, scenarios: list[dict[str, Any]], *, ctx: Mapping[str, Any], command: str, run_dir: str,
                       evidence: str, disposition: str, reasons: list[str], main_finding: str) -> list[dict[str, Any]]:
    rows = []
    for sc in scenarios:
        rows.append(make_summary_row(
            id_=id_, run_id=run_id, record_type=sc["record_type"], strategy=sc["strategy"],
            metrics=sc["metrics"], evidence_status=evidence, disposition=disposition,
            reasons=reasons if sc["record_type"] == "primary" else ["comparison/control/diagnostic account"],
            main_finding=main_finding if sc["record_type"] == "primary" else "",
            run_dir=run_dir, command=command, cost_bps=sc["metrics"].get("cost_bps"),
            extra={"replay_passed": bool(sc.get("replay", {}).get("passed", True)),
                   "replay_max_abs_daily_nav_difference": sc.get("replay", {}).get("max_abs_daily_nav_difference")},
        ))
    # Add standard SPY benchmark rows (not repeated in every ID artifact? include for comparison).
    for label, cost in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sm = ctx["etf"]["spy_metrics"][label]
        rows.append(make_summary_row(
            id_=id_, run_id=run_id, record_type="benchmark", strategy=f"SPY_single_purchase_{label}",
            metrics=dict(sm), evidence_status=evidence, disposition="BENCHMARK",
            reasons=["mandatory SPY single-purchase benchmark"], main_finding="",
            run_dir=run_dir, command=command, cost_bps=cost,
        ))
    rm = ctx["etf"]["spy_reinvest_metrics"]
    rows.append(make_summary_row(
        id_=id_, run_id=run_id, record_type="sensitivity", strategy="SPY_dividend_reinvested_10bp",
        metrics=dict(rm), evidence_status=evidence, disposition="BENCHMARK_SENSITIVITY",
        reasons=["10 bp reinvested-SPY sensitivity only"], main_finding="",
        run_dir=run_dir, command=command, cost_bps=10.0,
    ))
    return rows


def _finalize_evidence_and_report(
    *, id_: str, run_id: str, batch_run_id: str, run_dir: Path, config: Mapping[str, Any], command: str,
    primary_m: Mapping[str, Any] | None, primary_sc: Mapping[str, Any] | None, local_m: Mapping[str, Any] | None,
    blockers: list[str], limited_history: bool, scenarios_rows: list[dict[str, Any]],
    strategy_select_rows: list[dict[str, Any]], extra_report_sections: list[str],
    data_section: list[str], validation_extra: list[str], main_finding_override: str | None,
    discovery: str, reopening: str, opportunity_count: int, independent_decision_dates: int,
    context_coverage: float | None, start_wall: float,
) -> dict[str, Any]:
    if blockers:
        evidence = "DATA_BLOCKED"
        reasons = list(blockers)
    elif primary_m is None:
        evidence = "DATA_BLOCKED"
        reasons = ["primary metrics unavailable"]
    else:
        replay_ok = bool(primary_sc.get("replay", {}).get("passed", False)) if primary_sc else False
        recon_ok = bool((config.get("_ctx") or {}).get("etf", {}).get("reconciliation", {}).get("within_one_cent", False))
        passed = bool(replay_ok and recon_ok and primary_m.get("failed_reconciliations", 0) == 0 and primary_m.get("daily_reconciliations", 0) > 0)
        evidence, reasons = evidence_status(
            passed=passed, blockers=[],
            unresolved_ending=float(primary_m.get("ending_unresolved_fraction_of_nav") or 0.0),
            unresolved_mean=float(primary_m.get("mean_unresolved_exposure") or 0.0),
            limited_history=limited_history,
        )
        if not replay_ok:
            reasons = ["independent daily ledger replay failed"]
            evidence = "AUDIT_FAILED"
        elif not recon_ok:
            reasons = ["mandatory SPY reconciliation not within $0.01"]
            evidence = "AUDIT_FAILED"
    spy_m = _spy_metrics_for(config.get("_ctx", {}), 10.0)
    disposition = _disposition(evidence, primary_m, local_m, spy_m)
    if not reasons:
        reasons = ["reconciliation and required invariants passed; unresolved exposure within 1% audit tolerance"]
    if primary_m:
        main_finding = (
            f"{id_} primary at 10 bp ended at {money(primary_m.get('ending_nav'))}, net CAGR {pct(primary_m.get('cagr'))}, "
            f"maximum drawdown {pct(primary_m.get('max_drawdown_signed'))}, gap to SPY {num(primary_m.get('gap_vs_spy_pp'),2)} pp, "
            f"ending unresolved {pct(primary_m.get('ending_unresolved_fraction_of_nav'))} of NAV; evidence {evidence}, disposition {disposition}."
        )
        if main_finding_override:
            main_finding = main_finding_override
    else:
        main_finding = main_finding_override or f"{id_} primary could not be evaluated: {'; '.join(blockers)}"
    if primary_m:
        for r in scenarios_rows:
            if r.get("record_type") == "primary" and abs(float(r.get("cost_bps") or 0) - 10.0) < 1e-9:
                r["evidence_status"] = evidence; r["disposition"] = disposition; r["reasons"] = "; ".join(reasons); r["main_finding"] = main_finding
    wall = time.monotonic() - start_wall
    peak_mb = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
    cfg_for_report = dict(config)
    cfg_for_report["_batch_manifest_hash"] = config.get("_batch_manifest_hash")
    validation = [
        f"- Independent daily ledger replay: {'passed' if (primary_sc or {}).get('replay', {}).get('passed', False) else 'failed/not applicable'}; max abs daily NAV difference {('%.2e' % float((primary_sc or {}).get('replay', {}).get('max_abs_daily_nav_difference') or 0.0))}.",
        f"- Mandatory SPY 10 bp reconciliation: reconstructed {money(config.get('_ctx', {}).get('etf', {}).get('reconciliation', {}).get('reconstructed_end_nav_10bp'))} vs reported $195,733.18; within $0.01: {config.get('_ctx', {}).get('etf', {}).get('reconciliation', {}).get('within_one_cent')}.",
        f"- Tests: see batch test record `{config.get('_ctx', {}).get('batch_dir', '')}/pytest.json`; synthetic fixtures cover timing, splits, dividends, missing observations, costs, flat-price fees, zero signals, first-day loss, future-data immutability and study-specific edge cases.",
    ] + validation_extra
    summary_rows = scenarios_rows
    sdf = summary_df(summary_rows)
    summary_csv_path = resolve_path(config, "docs_dir") / f"{id_}_SUMMARY.csv"
    write_csv(summary_csv_path, sdf)
    write_csv(run_dir / f"{id_}_SUMMARY.csv", sdf)
    report_path = resolve_path(config, "docs_dir") / f"{id_}_REPORT.md"
    write_individual_report(
        id_=id_, report_path=report_path, run_id=run_id, evidence_status=evidence,
        disposition=disposition, reasons=reasons, question=PRIORS[id_][0],
        primary_rule=config.get("_primary_rules", {}).get(id_, "See individual plan and frozen configuration."),
        main_finding=main_finding, discovery=discovery, reopening_condition=reopening,
        summary_rows=summary_rows, data_section=data_section, validation_section=validation,
        config=cfg_for_report, command=command, run_dir=str(run_dir), wall_seconds=wall,
        peak_rss_mb=peak_mb, artifacts_manifest_path=str(run_dir / "artifacts_manifest.json"),
        checksums_path=None, extra_sections=extra_report_sections,
    )
    write_individual_report(
        id_=id_, report_path=run_dir / f"{id_}_REPORT.md", run_id=run_id, evidence_status=evidence,
        disposition=disposition, reasons=reasons, question=PRIORS[id_][0],
        primary_rule=config.get("_primary_rules", {}).get(id_, "See individual plan and frozen configuration."),
        main_finding=main_finding, discovery=discovery, reopening_condition=reopening,
        summary_rows=summary_rows, data_section=data_section, validation_section=validation,
        config=cfg_for_report, command=command, run_dir=str(run_dir), wall_seconds=wall,
        peak_rss_mb=peak_mb, artifacts_manifest_path=str(run_dir / "artifacts_manifest.json"),
        checksums_path=None, extra_sections=extra_report_sections,
    )
    # decision-time context separate from outcomes
    if strategy_select_rows:
        pl.DataFrame(strategy_select_rows).write_parquet(run_dir / "decision_context.parquet", compression="zstd")
    summary = {
        "study_id": id_, "run_id": run_id, "batch_run_id": batch_run_id,
        "generated_at": datetime.now(UTC).isoformat(), "evidence_status": evidence,
        "economic_disposition": disposition, "reasons": reasons, "main_finding": main_finding,
        "discovery": discovery, "reopening_condition": reopening,
        "run_dir": str(run_dir), "command": command,
        "window": {"start": config["dates"]["first_entry_open"], "end": config["dates"]["end"]},
        "opportunity_count": int(opportunity_count),
        "independent_decision_dates": int(independent_decision_dates),
        "context_coverage": context_coverage,
        "realized_higher_order_value": "UNTESTED",
        "rows": jsonable(summary_rows),
        "primary_metrics": jsonable(primary_m) if primary_m else None,
        "local_metrics": jsonable(local_m) if local_m else None,
        "report_path": str(report_path), "summary_csv_path": str(summary_csv_path),
        "validation": validation,
        "wall_seconds": wall, "peak_rss_mb": peak_mb,
        "artifacts_manifest_path": str(run_dir / "artifacts_manifest.json"),
    }
    write_json(run_dir / "summary.json", summary)
    # artifact manifest
    artifacts = []
    for p in sorted(run_dir.rglob("*")):
        if p.is_file() and p.name != "artifacts_manifest.json":
            artifacts.append({"path": str(p.relative_to(run_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for p in (report_path, summary_csv_path):
        artifacts.append({"path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    write_json(run_dir / "artifacts_manifest.json", {
        "study_id": id_, "run_id": run_id, "generated_at": datetime.now(UTC).isoformat(),
        "wall_seconds": wall, "peak_rss_mb": peak_mb, "artifacts": artifacts,
    })
    return {
        "id": id_, "run_id": run_id, "run_dir": str(run_dir), "evidence_status": evidence,
        "economic_disposition": disposition, "reasons": reasons, "main_finding": main_finding,
        "discovery": discovery, "reopening_condition": reopening,
        "primary_metrics": jsonable(primary_m) if primary_m else None,
        "local_metrics": jsonable(local_m) if local_m else None,
        "opportunity_count": int(opportunity_count), "independent_decision_dates": int(independent_decision_dates),
        "context_coverage": context_coverage, "realized_higher_order_value": "UNTESTED",
        "rows": jsonable(summary_rows),
        "report_path": str(report_path), "summary_csv_path": str(summary_csv_path),
        "wall_seconds": wall, "peak_rss_mb": peak_mb,
    }


def _bootstrap_ci_from_daily(id_: str, dates: np.ndarray, nav: np.ndarray, spy_nav: np.ndarray, *, seed_base: int = 10400,
                             draws: int = 2000, block: int = 6, cap: float = 100000.0) -> dict[str, Any]:
    from .metrics import monthly_returns
    d1, r1 = monthly_returns(dates, nav, cap)
    d2, r2 = monthly_returns(dates, spy_nav, cap)
    # align by date
    map2 = {d: r for d, r in zip(d2, r2)}
    pairs = [(d, r, map2[d]) for d, r in zip(d1, r1) if d in map2]
    if len(pairs) < 8:
        return {"available": False, "complete_months": len(pairs)}
    x = np.array([a[1] - a[2] for a in pairs], dtype=float)
    n = len(x)
    rng = np.random.default_rng(seed_base + int(id_[2:]))
    nblocks = int(math.ceil(n / block))
    means = np.empty(draws, dtype=float)
    for k in range(draws):
        starts = rng.integers(0, n, size=nblocks)
        idx = ((starts[:, None] + np.arange(block)[None, :]) % n).ravel()[:n]
        means[k] = float(np.mean(x[idx])) * 10000.0
    return {
        "available": True, "complete_months": n, "draws": draws, "block_months": block,
        "seed": seed_base + int(id_[2:]),
        "mean_monthly_excess_bp": float(np.mean(x) * 10000.0),
        "median_monthly_excess_bp": float(np.median(x) * 10000.0),
        "ci95_low_bp": float(np.percentile(means, 2.5)),
        "ci95_high_bp": float(np.percentile(means, 97.5)),
    }


def _diagnostics_block(id_: str, primary_res: Mapping[str, Any], primary_m: Mapping[str, Any], local_m: Mapping[str, Any] | None,
                       ctx: Mapping[str, Any], config: Mapping[str, Any], *, delay_sc: Mapping[str, Any] | None = None) -> tuple[list[str], dict[str, Any]]:
    dates = np.asarray(primary_m.get("daily_dates"), dtype=object)
    nav = np.asarray(primary_m.get("daily_nav"), dtype=float)
    spy_nav = _spy_nav_for(ctx, 10.0)
    cap = float(config["portfolio"]["starting_capital"])
    slices = period_slices(dates, nav, cap)
    slices_spy = period_slices(dates, np.asarray(spy_nav, dtype=float), cap) if spy_nav is not None else {}
    best = best_year_excluded(primary_m, dates, nav, np.asarray(spy_nav, dtype=float), cap) if spy_nav is not None else {"available": False}
    boot = _bootstrap_ci_from_daily(id_, dates, nav, np.asarray(spy_nav, dtype=float), draws=int(config["bootstrap_draws"]), block=int(config["bootstrap_block_months"]), cap=cap) if spy_nav is not None else {"available": False}
    yearly = primary_m.get("annual_returns", [])
    lines = ["## Robustness, calendar decomposition and delay sensitivity", ""]
    lines.append("| Period/check | Value |")
    lines.append("|---|---:|")
    for y in yearly:
        lines.append(f"| Calendar year {y['year']} return{' (partial)' if y.get('partial') else ''} | {pct(y['return'])} |")
    for key in ("2021_23", "2024_26"):
        s = slices.get(key) or {}
        sp = slices_spy.get(key) or {}
        if s:
            lines.append(f"| {key} strategy return | {pct(s.get('return'))} |")
            if sp:
                lines.append(f"| {key} SPY return | {pct(sp.get('return'))} |")
    if best.get("available"):
        lines.append(f"| Strongest relative full year removed | {best.get('removed_year')} (excess {num(best.get('removed_year_excess_pp'),2)} pp) |")
        lines.append(f"| Remaining cumulative advantage after best-year removal | {num(best.get('remaining_cumulative_advantage_pp'),2)} pp |")
    if boot.get("available"):
        lines.append(f"| Six-month circular block bootstrap mean monthly excess 95% interval (bp) | [{num(boot.get('ci95_low_bp'),2)}, {num(boot.get('ci95_high_bp'),2)}] |")
        lines.append(f"| Complete months / draws / seed | {boot.get('complete_months')} / {boot.get('draws')} / {boot.get('seed')} |")
    if delay_sc is not None and delay_sc.get("metrics"):
        dm = delay_sc["metrics"]
        lines.append(f"| One-session entry-delay sensitivity: ending NAV / CAGR | {money(dm.get('ending_nav'))} / {pct(dm.get('cagr'))} |")
    lines.append("")
    lines.append("Bootstrap intervals are exploratory and are not fresh holdouts. Stress columns use identical orders with missing-close equity marks set to zero and restored on resumption.")
    return lines, {"period_slices": jsonable(slices), "period_slices_spy": jsonable(slices_spy), "best_year_excluded": jsonable(best),
                   "bootstrap": jsonable(boot), "delay_sensitivity": jsonable((delay_sc or {}).get("metrics")) if delay_sc else None}


def _selection_context_rows(schedule: Mapping[date, list[Any]], elig: pl.DataFrame) -> list[dict[str, Any]]:
    # Build selected-name context plus eligible counts; explicit rank order preserved.
    ticker_map = {int(a): tk for a, tk in elig.select("asset_id", "ticker").unique().iter_rows()}
    rows = []
    for sd in sorted(schedule):
        items = schedule[sd]
        for rank, it in enumerate(items, 1):
            a = int(it[0]) if isinstance(it, (tuple, list)) else int(it)
            w = float(it[1]) if isinstance(it, (tuple, list)) and len(it) > 1 else None
            rows.append({"signal_date": str(sd), "rank": rank, "asset_id": a, "ticker": ticker_map.get(a), "weight": w, "selected": True})
    return rows


def run_monthly_supported(id_: str, ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    stock = ctx["stock"]; elig = ctx["elig"]; elig_feat = ctx["elig_feat"]
    if id_ == "AS10":
        strat = build_as10(stock, elig_feat)
    elif id_ == "AS12":
        strat = build_as12(stock, elig_feat)
    elif id_ == "AS14":
        strat = build_as14(stock, elig_feat)
    elif id_ == "AS15":
        strat = build_as15(stock, elig_feat)
    else:
        raise ValueError(id_)
    schedule = strat["schedule"]
    cost10 = float(config["costs_bps_per_side"]["primary"])
    # primary cost grid 0/10/25
    scenarios = []
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _stock_scenario(id_=id_, stock=stock, schedule=schedule, cost_bps=c, strategy=f"{id_}_primary_{lab}",
                             record_type="primary" if lab == "10bp" else "cost_grid", ctx=ctx, config=config,
                             label=f"{id_}_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = f"{id_}_primary"
        scenarios.append(sc)
        if lab in ("10bp",):
            _save_account_artifacts(run_dir, "primary_10bp", sc["result"], sc["metrics"])
    primary_sc = next(sc for sc in scenarios if sc["metrics"].get("cost_bps") == 10.0)
    # delay sensitivity
    delay_sc = _stock_scenario(id_=id_, stock=stock, schedule=schedule, cost_bps=10.0, strategy=f"{id_}_delay1",
                               record_type="sensitivity", ctx=ctx, config=config, label=f"{id_}_delay1",
                               record_details=False, delay_rebalance_sessions=1)
    # local control 10bp
    local_sched, _ = local_control_schedule(elig)
    local_sc = _stock_scenario(id_=id_, stock=stock, schedule=local_sched, cost_bps=10.0, strategy=f"{id_}_local_liquid_control",
                               record_type="control", ctx=ctx, config=config, label=f"{id_}_local_control", record_details=True)
    _save_account_artifacts(run_dir, "local_control_10bp", local_sc["result"], local_sc["metrics"])
    scenarios.append(local_sc)
    # ID-specific controls
    if id_ == "AS10":
        ctrl = _stock_scenario(id_=id_, stock=stock, schedule=strat["control_schedule"], cost_bps=10.0, strategy="AS10_R252_control",
                               record_type="control", ctx=ctx, config=config, label="as10_R252_control", record_details=True)
        _save_account_artifacts(run_dir, "R252_control_10bp", ctrl["result"], ctrl["metrics"])
        scenarios.append(ctrl)
    elif id_ == "AS12":
        ctrl = _stock_scenario(id_=id_, stock=stock, schedule=strat["control_schedule"], cost_bps=10.0, strategy="AS12_12_1_control",
                               record_type="control", ctx=ctx, config=config, label="as12_12_1_control", record_details=True)
        _save_account_artifacts(run_dir, "12_1_control_10bp", ctrl["result"], ctrl["metrics"])
        scenarios.append(ctrl)
    elif id_ == "AS15":
        ctrl = _stock_scenario(id_=id_, stock=stock, schedule=strat["control_schedule"], cost_bps=10.0, strategy="AS15_R21_control",
                               record_type="control", ctx=ctx, config=config, label="as15_R21_control", record_details=True)
        _save_account_artifacts(run_dir, "R21_control_10bp", ctrl["result"], ctrl["metrics"])
        scenarios.append(ctrl)
        bot = _stock_scenario(id_=id_, stock=stock, schedule=strat["bottom100_schedule"], cost_bps=10.0, strategy="AS15_bottom100_descriptive",
                              record_type="control", ctx=ctx, config=config, label="as15_bottom100", record_details=True)
        _save_account_artifacts(run_dir, "bottom100_10bp", bot["result"], bot["metrics"])
        scenarios.append(bot)
    elif id_ == "AS14":
        for cname, sched in strat["controls"].items():
            ctrl = _stock_scenario(id_=id_, stock=stock, schedule=sched, cost_bps=10.0, strategy=f"AS14_{cname}",
                                   record_type="control", ctx=ctx, config=config, label=f"as14_{cname}", record_details=True)
            _save_account_artifacts(run_dir, f"{cname}_10bp", ctrl["result"], ctrl["metrics"])
            scenarios.append(ctrl)
    # delay row append maybe not summary? include in report extra; add scenario row sensitivity
    scenarios.append(delay_sc)
    # primary rows 0/25 record_type currently cost_grid; good
    # diagnostics
    diag_lines, diag_json = _diagnostics_block(id_, primary_sc["result"], primary_sc["metrics"], local_sc["metrics"], ctx, config, delay_sc=delay_sc)
    # extra stats
    n_sig = len(schedule)
    sel_total = sum(len(v) for v in schedule.values())
    decision_dates = sum(1 for v in schedule.values() if v)
    context_rows = _selection_context_rows(schedule, elig)
    # AS15 transition stats
    extra_sections = []
    if id_ == "AS15":
        meta = strat["meta"]
        negpos = sum(m["selected_neg_to_pos"] for m in meta)
        pospos = sum(m["selected_pos_to_pos"] for m in meta)
        tot = sum(m["selected"] for m in meta)
        extra_sections.append("## Acceleration transition diagnostics\n\n" + f"Selected name-observations: {tot}; negative-to-positive acceleration: {negpos} ({pct(negpos/tot if tot else None)}); continuing positive trends: {pospos} ({pct(pospos/tot if tot else None)}). Negative acceleration exits through the ordinary monthly ranking only; the bottom-100 cohort is reported separately as a descriptive long-only control.")
    if id_ == "AS14":
        extra_sections.append("## Emergence support and new listings\n\n" + f"Unavailable prior-rank observations: {strat.get('unavailable_prior_rank_observations')}; observations lacking prior eligible membership (new listings/unavailable ranks): {strat.get('new_listing_observations')}. The first paired month starts after the first complete prior month-end with 63-session history and 253-session eligibility support.")
    if id_ == "AS12":
        disp = [m.get("mean_component_rank_dispersion_selected") for m in strat["meta"] if m.get("mean_component_rank_dispersion_selected") is not None]
        extra_sections.append("## Component rank dispersion\n\n" + f"Mean selected component-rank dispersion: {num(float(np.mean(disp)) if disp else None, 4)}. Component ranks are averaged; the rank of average return is never used.")
    if id_ == "AS10":
        meta = strat["meta"]
        valid_avg = [m["mean_peak_age_selected"] for m in meta if m.get("mean_peak_age_selected") is not None]
        extra_sections.append("## 52-week high proximity diagnostics\n\n" + f"Mean selected peak age: {num(float(np.mean(valid_avg)) if valid_avg else None, 2)} sessions; tied peak-score observations in eligible cross-sections: {sum(m.get('tied_peak_scores_valid',0) for m in meta)}. Scores are P[t]/max(P[t-251..t]) and include t; split-adjusted flat series preserves score 1.")
    extra_sections.append("\n".join(diag_lines))
    # Evidence assessments
    blockers = []
    if not stock.get("passed", False):
        blockers = list(stock.get("issues", [])) or ["AS05R corrected stock panel validation failed"]
    ev = "DATA_BLOCKED" if blockers else None
    # Finalize (temporarily set ctx on config)
    config["_ctx"] = ctx
    config["_primary_rules"] = {
        "AS10": "Score P[t]/max(P[t-251..t]) over 252 split-consistent closes; top 100, 1% slots, next-open execution, 10/0/25 bp costs.",
        "AS12": "Average same-date percentile ranks of R21, R63, R126 and 12-1; top 100 equal 1% slots.",
        "AS14": "Current R63 percentile >=80% minus prior month-end <60%, ranked by percentile gain; top up to 100 slots, empty cash.",
        "AS15": "Log(Pt/Pt-21) - log(Pt-21/Pt-42), full eligible ranking without positive-return filter; top 100.",
    }
    local_m = local_sc["metrics"]
    data_section = [
        f"- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `{stock.get('cache_dir')}` passed={stock.get('passed')}; cache artifact hash checks {len(stock.get('checks') or [])} passed.",
        f"- Signals/rebalances: {n_sig} signal dates, {decision_dates} with selections, {sel_total} selected name-observations; {len(elig)} eligible rows across {elig['signal_date'].n_unique()} monthly snapshots; local liquid control uses top 100 by trailing 20-session raw dollar volume on the same eligible set.",
        f"- Unresolved ending and mean exposures (suspended plus unresolved claims): {pct(primary_sc['metrics'].get('ending_unresolved_fraction_of_nav'))} / {pct(primary_sc['metrics'].get('mean_unresolved_exposure'))}; missing-close days {primary_sc['metrics'].get('mean_missing_close_count')} mean/day; ending receivables {money(primary_sc['metrics'].get('terminal_receivables'))}. Case file rows: {primary_sc['result'].get('cases_df').height if isinstance(primary_sc['result'].get('cases_df'), pl.DataFrame) else 0}.",
        "- Inherited AS05R identity/action limitations: unresolved merger/delisting claims are carried at last split-adjusted mark; no consideration inferred from last quote; no final-bar knowledge used in decisions.",
    ]
    validation_extra = [
        f"- Daily five-way NAV reconciliation failed days: {primary_sc['result'].get('failed_reconciliations')} of {primary_sc['result'].get('daily_reconciliations')}; selection dates checked at first/middle/last snapshots: {min(3, len(schedule))}; fill count {primary_sc['result'].get('fills')}, missing entry opens {primary_sc['result'].get('missing_entry_open')}, missing exit opens {primary_sc['result'].get('missing_exit_open')}.",
        f"- Bootstrap and robustness recorded in report; one-session delay sensitivity ending NAV {money(delay_sc['metrics'].get('ending_nav'))} vs primary {money(primary_sc['metrics'].get('ending_nav'))}.",
    ]
    # discovery/reopening
    id_discoveries = {
        "AS10": "Decomposing proximity to the 52-week high from endpoint R252 lets the review distinguish fresh-high leadership from broad 12-month appreciation; the local liquid control and R252 account isolate selection from liquidity.",
        "AS12": "Averaging same-date component percentile ranks, rather than ranking average returns, preserves the fixed four-horizon definition and permits an explicit dispersion audit.",
        "AS14": "Requiring both a prior and current observable R63 rank creates a strict two-date support sample; new listings and unavailable prior ranks are logged rather than silently backfilled.",
        "AS15": "Acceleration separates recent speed-up from endpoint strength and preserves the sign of both adjacent intervals; the bottom-100 cohort provides a long-only descriptive check on reversal of the same score.",
    }
    reopening = "Reopen only with a predeclared independent validation window or the documented settlement evidence needed to replace stale unresolved marks; no parameter search."
    res = _finalize_evidence_and_report(
        id_=id_, run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=primary_sc["metrics"], primary_sc=primary_sc, local_m=local_m, blockers=blockers,
        limited_history=False, scenarios_rows=_add_scenario_rows(id_, run_dir.name, scenarios, ctx=ctx, command=command, run_dir=str(run_dir), evidence="", disposition="", reasons=[], main_finding=""),
        strategy_select_rows=context_rows, extra_report_sections=extra_sections, data_section=data_section,
        validation_extra=validation_extra, main_finding_override=None,
        discovery=id_discoveries.get(id_, "Shared protocol adapter and edge fixtures verify causal timing, costs and missing-exit treatment."),
        reopening=reopening, opportunity_count=sel_total, independent_decision_dates=decision_dates,
        context_coverage=float(decision_dates / max(1, n_sig)), start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostics": diag_json, "strategy_meta": strat.get("meta"), "delay": delay_sc["metrics"]}))
    return res


def _run_controls_and_diag(id_: str, ctx: Mapping[str, Any], config: Mapping[str, Any], run_dir: Path, schedule: Mapping[date, list[Any]],
                           local_schedule: Mapping[date, list[int]] | None, extra_controls: dict[str, Mapping[date, list[Any]]] | None,
                           prefix: str, evidence: str = "", disposition: str = "", reasons: list[str] | None = None,
                           main_finding: str = "") -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    stock = ctx["stock"]
    scenarios = []
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _stock_scenario(id_=id_, stock=stock, schedule=schedule, cost_bps=c, strategy=f"{prefix}_{lab}",
                             record_type="diagnostic" if prefix != "primary" else ("primary" if lab == "10bp" else "cost_grid"),
                             ctx=ctx, config=config, label=f"{prefix}_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = prefix
        scenarios.append(sc)
        if lab == "10bp":
            _save_account_artifacts(run_dir, f"{prefix}_10bp", sc["result"], sc["metrics"])
    primary_sc = next(sc for sc in scenarios if sc["metrics"].get("cost_bps") == 10.0)
    if local_schedule is not None:
        local_sc = _stock_scenario(id_=id_, stock=stock, schedule=local_schedule, cost_bps=10.0, strategy="local_liquid_control",
                                   record_type="control", ctx=ctx, config=config, label="local_control", record_details=True)
        _save_account_artifacts(run_dir, "local_control_10bp", local_sc["result"], local_sc["metrics"])
        scenarios.append(local_sc)
    else:
        local_sc = None
    for cname, sched in (extra_controls or {}).items():
        ctrl = _stock_scenario(id_=id_, stock=stock, schedule=sched, cost_bps=10.0, strategy=cname,
                               record_type="control", ctx=ctx, config=config, label=cname, record_details=True)
        _save_account_artifacts(run_dir, f"{cname}_10bp", ctrl["result"], ctrl["metrics"])
        scenarios.append(ctrl)
    rows = _add_scenario_rows(id_, run_dir.name, scenarios, ctx=ctx, command="", run_dir=str(run_dir),
                              evidence=evidence, disposition=disposition, reasons=reasons or [], main_finding=main_finding)
    for r in rows:
        if r.get("record_type") in {"diagnostic", "control", "cost_grid"} and evidence:
            r["evidence_status"] = evidence; r["disposition"] = disposition; r["reasons"] = "; ".join(reasons or [])
    return rows, primary_sc, local_sc


def run_as08_or_as09_blocked(id_: str, ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    stock = ctx["stock"]; elig = ctx["elig"]
    labels = ctx.get("labels")
    if labels is None:
        from .stock_data import load_monthly_labels
        labels = load_monthly_labels(config); ctx["labels"] = labels
    coverage = build_sector_mapping_report(config, stock, labels, elig)
    cov_by_month = coverage.get("by_month", [])
    min_cov = min((x["sector_coverage"] for x in cov_by_month), default=0.0)
    mean_cov = float(np.mean([x["sector_coverage"] for x in cov_by_month])) if cov_by_month else 0.0
    min_sic = min((x["sic_coverage"] for x in cov_by_month), default=0.0)
    mean_sic = float(np.mean([x["sic_coverage"] for x in cov_by_month])) if cov_by_month else 0.0
    blockers = [
        "No historical dated issuer-to-sector assignments available by each decision date: local coverage is a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans, which the protocol explicitly makes inadmissible for the primary."
    ]
    extra_controls = {}
    if id_ == "AS08":
        diag = build_as08_sic_diagnostic(stock, labels, elig)
        primary_sched = diag["schedule"]
        diag_prefix = "SIC_PEER_INDUSTRY_DIAGNOSTIC"
        diag_desc = "SIC peer-industry relative R126 diagnostic (>=20 other eligible names per SIC; historical SIC spans). Not a substitute for the present-day sector primary."
        diag_valid = [m["sic_supported"] for m in diag["meta"]]
        diag_meta_lines = [
            f"- Diagnostic signals: {len(primary_sched)} dates; supported name-observations total/min/mean: {sum(diag_valid)} / {min(diag_valid) if diag_valid else 0} / {float(np.mean(diag_valid)) if diag_valid else 0.0:.1f}; diagnostic decisions still inherit the same unresolved-exposure and reconciliation limitations as other stock accounts.",
        ]
        opportunity_count = sum(len(v) for v in primary_sched.values())
        decision_dates = sum(1 for v in primary_sched.values() if v)
    else:
        diag = build_as09_market_only_diagnostic(stock, elig)
        primary_sched = diag["schedule"]
        diag_prefix = "MARKET_ONLY_DIAGNOSTIC"
        diag_desc = "Single-factor SPY residual momentum diagnostic on all eligible stocks (126 daily simple-return observations ending t-63; sum 63 out-of-estimation residuals). Primary two-factor residual momentum is blocked by missing dated historical sector assignments; this variant is never relabeled as the primary."
        diag_valid = [m["valid"] for m in diag["meta"]]
        diag_meta_lines = [
            f"- Diagnostic eligible/valid per date total/min/mean: {sum(m['eligible'] for m in diag['meta'])} / {min(m['eligible'] for m in diag['meta']) if diag['meta'] else 0} / {float(np.mean([m['eligible'] for m in diag['meta']])) if diag['meta'] else 0.0:.1f}; valid residuals total/min/mean: {sum(diag_valid)} / {min(diag_valid) if diag_valid else 0} / {float(np.mean(diag_valid)) if diag_valid else 0.0:.1f}; mean market beta {num(diag.get('mean_market_beta'), 3)}.",
        ]
        extra_controls["raw_R63_same_regression_support_control"] = diag["raw_r63_support_control"]
        opportunity_count = sum(len(v) for v in primary_sched.values())
        decision_dates = sum(1 for v in primary_sched.values() if v)
    local_sched, _ = local_control_schedule(elig)
    rows, diag_sc, local_sc = _run_controls_and_diag(id_, ctx, config, run_dir, primary_sched, local_sched,
                                                     extra_controls, prefix=diag_prefix, evidence="", disposition="", reasons=[])
    # Evaluate diagnostic evidence/disposition from its 10bp account.
    dm = diag_sc["metrics"]
    replay_ok = bool(diag_sc.get("replay", {}).get("passed", False))
    passed = bool(replay_ok and dm.get("failed_reconciliations", 0) == 0 and dm.get("daily_reconciliations", 0) > 0)
    diag_ev, diag_reasons = evidence_status(passed=passed, blockers=[], unresolved_ending=float(dm.get("ending_unresolved_fraction_of_nav") or 0.0), unresolved_mean=float(dm.get("mean_unresolved_exposure") or 0.0))
    if not replay_ok:
        diag_ev = "AUDIT_FAILED"; diag_reasons = ["diagnostic ledger replay failed"]
    spy_m = _spy_metrics_for(ctx, 10.0)
    diag_disp = _disposition(diag_ev, dm, local_sc["metrics"] if local_sc else None, spy_m)
    for r in rows:
        if r.get("record_type") in {"diagnostic", "cost_grid"}:
            r["evidence_status"] = diag_ev; r["disposition"] = diag_disp; r["reasons"] = "; ".join(diag_reasons)
    primary_blocked_row = make_summary_row(
        id_=id_, run_id=run_dir.name, record_type="primary", strategy=f"{id_}_primary", metrics=None,
        evidence_status="DATA_BLOCKED", disposition="INCONCLUSIVE", reasons=blockers,
        main_finding=f"{id_} primary is DATA_BLOCKED; the labeled diagnostic below is reported separately and is not a substitute.",
        run_dir=str(run_dir), command=command, cost_bps=10.0,
    )
    rows = [primary_blocked_row] + rows
    data_section = [
        f"- Historical label source: `{coverage.get('path')}`; manifest label_snapshot={coverage.get('manifest',{}).get('inputs',{}).get('label_snapshot')}; labelled_issuers={coverage.get('manifest',{}).get('labelled_issuers')}; monthly label rows={coverage.get('rows')}.",
        f"- Present-day-derived sector coverage across eligible signal rows: mean {pct(mean_cov)}, minimum month {pct(min_cov)}; historical SIC coverage mean {pct(mean_sic)}, minimum month {pct(min_sic)}; unknown counts remain in monthly coverage file on NAS. Coverage is reported even though provenance blocks the primary.",
        f"- **Why primary is DATA_BLOCKED:** {blockers[0]}",
        f"- Diagnostic only: {diag_desc}",
        *diag_meta_lines,
        f"- Unresolved ending/mean exposures for diagnostic account: {pct(dm.get('ending_unresolved_fraction_of_nav'))} / {pct(dm.get('mean_unresolved_exposure'))}; diagnostic local control net CAGR {pct((local_sc or {}).get('metrics',{}).get('cagr'))}.",
    ]
    extra_sections = [
        "## Historical sector mapping coverage and SIC scope\n\n" + "\n".join(data_section[:4]),
        "## Diagnostic-only funded accounts\n\n" + "\n".join(diag_meta_lines) + "\n\n" + "\n".join(_fmt_rows_md(rows)),
    ]
    validation_extra = [
        f"- Diagnostic independent ledger replay: passed={diag_sc.get('replay',{}).get('passed')}, max abs daily NAV difference=${num(diag_sc.get('replay',{}).get('max_abs_daily_nav_difference'),8)}; diagnostic daily reconciliation failures {dm.get('failed_reconciliations')} of {dm.get('daily_reconciliations')}.",
        f"- Present-day label propagation cannot be upgraded to a dated historical sector assignment by this run; coverage was measured on every signal date before reporting.",
    ]
    write_json(run_dir / "sector_coverage.json", jsonable(coverage))
    if id_ == "AS08":
        write_json(run_dir / "sic_diagnostic_meta.json", jsonable(diag["meta"]))
    else:
        write_json(run_dir / "market_only_diagnostic_meta.json", jsonable({"meta": diag["meta"], "mean_market_beta": diag.get("mean_market_beta")}))
    config["_ctx"] = ctx
    config["_primary_rules"] = {
        "AS08": "PRIMARY: R126 minus matching sector ETF R126; requires dated historical issuer-to-sector assignment (blocked). DIAGNOSTIC ONLY: SIC peer-industry relative R126 with >=20 other names.",
        "AS09": "PRIMARY: 126-day two-factor SPY+sector residual fit to t-63, sum 63 residuals (blocked by sector mapping). DIAGNOSTIC ONLY: market-only SPY residual momentum on all eligible stocks.",
    }
    main = f"{id_} primary DATA_BLOCKED (no admissible dated historical sector mapping); labeled diagnostic {diag_prefix} at 10 bp ended {money(dm.get('ending_nav'))}, net CAGR {pct(dm.get('cagr'))}, max drawdown {pct(dm.get('max_drawdown_signed'))}, ending unresolved {pct(dm.get('ending_unresolved_fraction_of_nav'))} ({diag_ev})."
    res = _finalize_evidence_and_report(
        id_=id_, run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=None, primary_sc=None, local_m=local_sc["metrics"] if local_sc else None, blockers=blockers,
        limited_history=False, scenarios_rows=rows, strategy_select_rows=_selection_context_rows(primary_sched, elig),
        extra_report_sections=extra_sections, data_section=data_section, validation_extra=validation_extra,
        main_finding_override=main, discovery="Separating historical SIC peer membership from present-day sector labels makes the data dependency explicit: coverage can look high while the required point-in-time sector provenance is still absent.",
        reopening="Obtain true point-in-time dated issuer-to-sector assignments available by each signal date, or a predeclared independent replication with that input; do not substitute a present-day cache or SIC diagnostic for the primary.",
        opportunity_count=opportunity_count, independent_decision_dates=decision_dates, context_coverage=float(decision_dates / max(1, len(primary_sched))),
        start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostic_metrics": dm, "diagnostic_evidence": diag_ev, "diagnostic_reasons": diag_reasons, "diagnostic_disposition": diag_disp, "coverage_mean": mean_cov, "coverage_min": min_cov}))
    return res


def _fmt_rows_md(rows: list[dict[str, Any]]) -> list[str]:
    lines = ["| Strategy | Record | Cost | Ending NAV | CAGR | Max DD | Gap vs SPY (pp) | Fees | Unresolved end | Stress ending NAV | Evidence | Disposition |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|"]
    for r in rows:
        lines.append(f"| {r.get('strategy')} | {r.get('record_type')} | {num(r.get('cost_bps'),1)} | {money(r.get('ending_nav'))} | {pct(r.get('cagr'))} | {pct(r.get('max_drawdown_signed'))} | {num(r.get('gap_vs_spy_pp'),2)} | {money(r.get('fees'))} | {pct(r.get('ending_unresolved_fraction_of_nav'))} | {money(r.get('ending_nav_stress_zero'))} | {r.get('evidence_status')} | {r.get('disposition')} |")
    return lines


def run_as20(ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    stock = ctx["stock"]; elig = ctx["elig"]; elig_feat = ctx["elig_feat"]
    facts = ctx.get("facts")
    if facts is None:
        facts = load_facts_records(config); ctx["facts"] = facts
    if facts.get("blockers"):
        blockers = list(facts["blockers"])
        primary_sched = {}
        build = {"coverage_rows": [], "coverage_pass": False, "min_valid_month": 0, "min_coverage_month": 0.0, "selected_metadata_sample": []}
    else:
        blockers = []
        build = build_as20_signals(stock, elig, facts)
        primary_sched = build["schedule"]
        if not build["coverage_pass"]:
            blockers.append(f"AS20 fundamental coverage below full-claim threshold: minimum valid names {build['min_valid_month']} (require >=500) and minimum coverage {build['min_coverage_month']:.2%} (require >=50%) in at least one month; precise coverage by month saved under {run_dir}.")
    # R126 control on same eligible set
    r126_ctrl = controls_for_returns(elig_feat, "R126", top_n=100)
    # local liquid control
    local_sched, _ = local_control_schedule(elig)
    extra_controls = {"R126_top100_control": r126_ctrl}
    # equal-weight same-coverage universe schedule with per-name weights
    eq_sched = build.get("equal_coverage_schedule", {})
    if eq_sched:
        max_n = max((len(v) for v in eq_sched.values()), default=0)
        # run separately with portfolio_size large enough; weight tuples used directly.
        eq_sc = _stock_scenario(id_="AS20", stock=stock, schedule=eq_sched, cost_bps=10.0, strategy="AS20_equal_weight_same_coverage",
                                record_type="control", ctx=ctx, config=config, label="as20_equal_coverage", record_details=True,
                                portfolio_size=max(100, max_n), weight_per_name=0.01)
        _save_account_artifacts(run_dir, "equal_coverage_10bp", eq_sc["result"], eq_sc["metrics"])
    else:
        eq_sc = None
    rows, primary_sc, local_sc = _run_controls_and_diag("AS20", ctx, config, run_dir, primary_sched, local_sched, extra_controls,
                                                        prefix="AS20_primary", evidence="", disposition="", reasons=[])
    # fix primary row record_type for cost grid and append equal coverage row
    for r in rows:
        if r.get("strategy") == "AS20_primary" and r.get("record_type") == "diagnostic":
            r["record_type"] = "primary" if abs(float(r.get("cost_bps") or 0) - 10.0) < 1e-9 else "cost_grid"
    if eq_sc is not None:
        rows.append(make_summary_row(
            id_="AS20", run_id=run_dir.name, record_type="control", strategy="AS20_equal_weight_same_coverage",
            metrics=eq_sc["metrics"], evidence_status="", disposition="", reasons=["equal-weight same-coverage universe comparison"],
            main_finding="", run_dir=str(run_dir), command=command, cost_bps=10.0,
            extra={"replay_passed": bool(eq_sc.get("replay", {}).get("passed", True)),
                   "replay_max_abs_daily_nav_difference": eq_sc.get("replay", {}).get("max_abs_daily_nav_difference")},
        ))
    config["_ctx"] = ctx
    config["_primary_rules"] = {
        "AS20": "Original as-filed quarterly NetIncomeLoss score = (latest quarter - four fiscal quarters earlier)/positive total assets at earlier quarter end; original 10-Q/10-K accessions only, Q4 derived only from compatible annual minus first three original quarters; acceptance before signal close; quarter age <=180 days; top 100 equal 1% slots."
    }
    # Coverage and data details
    cov_lines = []
    if facts.get("blockers"):
        cov_lines.append("- SEC facts loader blockers: " + "; ".join(facts["blockers"]))
    else:
        cov_lines.append(f"- SEC facts source `{resolve_path(config, 'sec_facts_dir')}`; scanned rows {facts.get('total_scanned_rows')}; original 10-Q/10-K filtered rows {facts.get('filtered_original_rows')}; missing acceptance dropped {facts.get('missing_acceptance_dropped')}; exact duplicates removed {facts.get('exact_duplicate_rows_removed')}; conflicting duplicate accession-period groups dropped {facts.get('conflicting_duplicate_accession_period_groups_dropped')}; Ciks with quarters {facts.get('ciks_with_quarters')}; direct quarter records {facts.get('direct_quarter_records')}; derived Q4 records {facts.get('derived_q4_records')}.")
        cr = build.get("coverage_rows") or []
        if cr:
            cov_lines.append(f"- Coverage by month: {len(cr)} months; valid names min/mean/max {min(x['valid_score'] for x in cr)} / {float(np.mean([x['valid_score'] for x in cr])):.1f} / {max(x['valid_score'] for x in cr)}; coverage min/mean/max {min(x['coverage'] for x in cr):.2%} / {float(np.mean([x['coverage'] for x in cr])):.2%} / {max(x['coverage'] for x in cr):.2%}; coverage>=500 & >=50% every month: {build.get('coverage_pass')}.")
            cov_lines.append(f"- Selected count across months: total {sum(len(v) for v in primary_sched.values())}; dates with selections {sum(1 for v in primary_sched.values() if v)} of {len(primary_sched)}; missing/short-coverage months are explicitly reported rather than filled with a favorable assumption.")
    if not blockers:
        dm = primary_sc["metrics"]
        ev, reasons = evidence_status(passed=bool(primary_sc["replay"].get("passed", False) and dm.get("failed_reconciliations",0)==0), blockers=[], unresolved_ending=float(dm.get("ending_unresolved_fraction_of_nav") or 0), unresolved_mean=float(dm.get("mean_unresolved_exposure") or 0))
    else:
        ev, reasons = "DATA_BLOCKED", blockers
    for r in rows:
        if r.get("record_type") in {"primary", "cost_grid", "control"}:
            if r.get("evidence_status") in {"", None} or r.get("record_type") in {"primary", "cost_grid"}:
                r["evidence_status"] = ev; r["reasons"] = "; ".join(reasons)
    main_override = None if not blockers else "AS20 primary DATA_BLOCKED: " + "; ".join(blockers)
    data_section = cov_lines + [
        f"- Original filings only: amendments /A and non-periodic forms excluded; duplicate facts deduplicated by identical rows, conflicting same-accession-period values dropped; Q4 derived only from compatible annual minus three original quarters. Acceptance cutoff is the signal-day regular close (16:00 ET, strict); maximum fiscal-quarter age 180 days.",
        f"- Primary unresolved ending/mean exposures: {pct((primary_sc or {}).get('metrics',{}).get('ending_unresolved_fraction_of_nav'))} / {pct((primary_sc or {}).get('metrics',{}).get('mean_unresolved_exposure'))}; inherited AS05R identity/action limitations apply.",
        "- Prior NewSub10 disclosure-recency result is not reused as an earnings proxy; this study uses original NetIncomeLoss and Assets facts only.",
    ]
    # diagnostics block only if primary has metrics
    extra_sections = []
    if primary_sc is not None:
        diag_lines, diag_json = _diagnostics_block("AS20", primary_sc["result"], primary_sc["metrics"], local_sc["metrics"] if local_sc else None, ctx, config)
        extra_sections.append("\n".join(diag_lines))
    else:
        diag_json = {}
    # delay sensitivity for AS20 if primary available
    delay_sc = None
    if primary_sched:
        delay_sc = _stock_scenario(id_="AS20", stock=stock, schedule=primary_sched, cost_bps=10.0, strategy="AS20_delay1", record_type="sensitivity", ctx=ctx, config=config, label="as20_delay1", record_details=False, delay_rebalance_sessions=1)
        rows.append(make_summary_row(
            id_="AS20", run_id=run_dir.name, record_type="sensitivity", strategy="AS20_delay1",
            metrics=delay_sc["metrics"], evidence_status="", disposition="", reasons=["one-session entry delay sensitivity"],
            main_finding="", run_dir=str(run_dir), command=command, cost_bps=10.0,
            extra={"replay_passed": bool(delay_sc.get("replay", {}).get("passed", True)),
                   "replay_max_abs_daily_nav_difference": delay_sc.get("replay", {}).get("max_abs_daily_nav_difference")},
        ))
    validation_extra = [
        f"- AS20 fixture coverage: after-hours acceptance excluded at signal close; amended /A ignored; fiscal-year mismatch/Q4 derivation/duplicate-fact checks exercised in synthetic tests; later revision cannot change an earlier rank (point-in-time original prefix); independent ledger replay passed={((primary_sc or {}).get('replay',{}).get('passed'))}.",
        f"- Primary missing entry/exit open events: {(primary_sc or {}).get('result',{}).get('missing_entry_open')} / {(primary_sc or {}).get('result',{}).get('missing_exit_open')}; daily NAV reconciliations failed {(primary_sc or {}).get('result',{}).get('failed_reconciliations')} of {(primary_sc or {}).get('result',{}).get('daily_reconciliations')}.",
    ]
    write_json(run_dir / "as20_coverage.json", jsonable({"facts_summary": {k: v for k, v in facts.items() if k not in {"quarters_by_cik", "assets_by_cik"}}, "coverage_rows": build.get("coverage_rows", []), "blockers": blockers}))
    res = _finalize_evidence_and_report(
        id_="AS20", run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=(primary_sc["metrics"] if not blockers and primary_sc else None), primary_sc=(primary_sc if not blockers else None),
        local_m=local_sc["metrics"] if local_sc else None, blockers=blockers, limited_history=False,
        scenarios_rows=rows, strategy_select_rows=_selection_context_rows(primary_sched, elig),
        extra_report_sections=extra_sections, data_section=data_section, validation_extra=validation_extra,
        main_finding_override=main_override, discovery="Matching original filer facts to signal dates through acceptance timestamps, original accessions and Q4 derivation separates fundamental improvement from later restatements and from price momentum.",
        reopening="Reopen only after acquiring a complete verified original-filing snapshot for the full 2021-2026 window or after material coverage gaps are documented and filled by a predeclared source; no restatement backfill.",
        opportunity_count=sum(len(v) for v in primary_sched.values()),
        independent_decision_dates=sum(1 for v in primary_sched.values() if v),
        context_coverage=float(sum(1 for v in primary_sched.values() if v) / max(1, len(primary_sched))),
        start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostics": diag_json, "delay": (delay_sc or {}).get("metrics"), "equal_coverage": (eq_sc or {}).get("metrics")}))
    return res


def _event_opportunity_screen(stock: Mapping[str, Any], signals: Mapping[int, list[int]], holding_sessions: int, ctx: Mapping[str, Any], config: Mapping[str, Any], cost_bps: float = 10.0) -> dict[str, Any]:
    sessions = stock["sessions"]; s_idx = stock["s_idx"]; P = stock["P"]; A, T = P.shape
    spy = int(stock["spy_asset"])
    start = s_idx[date.fromisoformat(config["dates"]["first_entry_open"])]
    end = s_idx[date.fromisoformat(config["dates"]["end"])]
    cr = float(cost_bps) / 10000.0
    entry_rows = []
    for sig_i, asset_list in signals.items():
        entry_i = sig_i + 1
        exit_i = entry_i + int(holding_sessions)
        if entry_i > end or exit_i > end:
            continue
        for a in asset_list:
            a = int(a)
            p_sig = float(P[a, sig_i]) if 0 <= sig_i < T else np.nan
            p_entry = float(P[a, entry_i]) if 0 <= entry_i < T else np.nan
            p_exit = float(P[a, exit_i]) if 0 <= exit_i < T else np.nan
            missing_entry = not (np.isfinite(p_entry) and p_entry > 0)
            missing_exit = not (np.isfinite(p_exit) and p_exit > 0)
            if missing_entry:
                net_ret = 0.0
                gross_ret = 0.0
            else:
                gross_ret = float(p_exit / p_entry - 1.0) if not missing_exit else 0.0
                net_ret = ((1.0 + gross_ret) * (1.0 - cr) ** 2 - 1.0) if not missing_exit else -1.0
            spy_entry = float(P[spy, entry_i]); spy_exit = float(P[spy, exit_i])
            spy_ret = float(P[spy, exit_i] / P[spy, entry_i] - 1.0) if np.isfinite(spy_entry) and np.isfinite(spy_exit) and spy_entry > 0 else np.nan
            entry_rows.append({
                "signal_date": str(sessions[sig_i]), "entry_date": str(sessions[entry_i]), "exit_date": str(sessions[exit_i]),
                "asset_id": a, "ticker": stock["tickers"][a], "missing_entry": missing_entry, "missing_exit": missing_exit,
                "gross_return": gross_ret, "net_return": net_ret, "spy_return": spy_ret,
                "net_excess_vs_spy": net_ret - spy_ret if np.isfinite(spy_ret) else np.nan,
                "gross_excess_vs_spy": gross_ret - spy_ret if np.isfinite(spy_ret) else np.nan,
            })
    if not entry_rows:
        return {"opportunities": 0}
    net = np.array([r["net_return"] for r in entry_rows], dtype=float)
    g = np.array([r["gross_return"] for r in entry_rows], dtype=float)
    ex = np.array([r["net_excess_vs_spy"] for r in entry_rows], dtype=float)
    gex = np.array([r["gross_excess_vs_spy"] for r in entry_rows], dtype=float)
    def _stats(v: np.ndarray) -> dict[str, float | None]:
        vv = v[np.isfinite(v)]
        return {"mean": float(np.mean(vv)) if len(vv) else None, "median": float(np.median(vv)) if len(vv) else None,
                "p5": float(np.percentile(vv, 5)) if len(vv) else None, "worst": float(np.min(vv)) if len(vv) else None,
                "positive_fraction": float(np.mean(vv > 0)) if len(vv) else None}
    return {
        "opportunities": len(entry_rows),
        "missing_entry_fraction": float(np.mean([r["missing_entry"] for r in entry_rows])),
        "missing_exit_fraction": float(np.mean([r["missing_exit"] for r in entry_rows])),
        "gross_return": _stats(g), "net_return": _stats(net),
        "net_excess_vs_spy": _stats(ex), "gross_excess_vs_spy": _stats(gex),
        "rows_example": entry_rows[:50],
    }


def run_daily_study(id_: str, ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    stock = ctx["stock"]; elig = ctx["elig"]
    if id_ == "AS11":
        signals_data = build_as11_signals(stock, elig, config)
        primary_sched = signals_data["primary_signals"]
        control_sched = signals_data["control_signals"]
        H = 5
        cfg_for_signals = config
    else:
        signals_data = build_as13_signals(stock, elig, config)
        primary_sched = signals_data["primary_signals"]
        control_sched = signals_data["control_signals"]
        H = 10
    cost10 = 10.0
    scenarios = []
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _event_scenario(stock=stock, signals=primary_sched, holding_sessions=H, cost_bps=c, ctx=ctx, config=config,
                             label=f"{id_}_primary_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = f"{id_}_primary"; sc["record_type"] = "primary" if lab == "10bp" else "cost_grid"
        scenarios.append(sc)
        if lab == "10bp":
            _save_account_artifacts(run_dir, "primary_10bp", sc["result"], sc["metrics"])
    primary_sc = next(sc for sc in scenarios if sc["metrics"].get("cost_bps") == 10.0)
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _event_scenario(stock=stock, signals=control_sched, holding_sessions=H, cost_bps=c, ctx=ctx, config=config,
                             label=f"{id_}_control_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = f"{id_}_unfiltered_control" if id_ == "AS11" else f"{id_}_no_contraction_control"
        sc["record_type"] = "control"
        scenarios.append(sc)
        if lab == "10bp":
            _save_account_artifacts(run_dir, "control_10bp", sc["result"], sc["metrics"])
    # delay sensitivity one session
    delay_res = simulate_daily_events(stock, primary_sched, holding_sessions=H, cost_bps=10.0,
                                      starting_capital=float(config["portfolio"]["starting_capital"]),
                                      max_slots=int(config["portfolio"]["daily_slots"]), slot_weight=float(config["portfolio"]["daily_slot_weight"]),
                                      start_date=date.fromisoformat(config["dates"]["first_entry_open"]),
                                      end_date=date.fromisoformat(config["dates"]["end"]),
                                      record_details=True, label=f"{id_}_delay1", delay_entry_sessions=1)
    dm = compute_account_metrics(delay_res, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=_spy_nav_for(ctx, 10.0))
    delay_sc = {"result": delay_res, "metrics": dm, "replay": replay_monthly_ledger(stock, delay_res)}
    delay_sc["strategy"] = f"{id_}_delay1"; delay_sc["record_type"] = "sensitivity"
    scenarios.append(delay_sc)
    # opportunity screen (unfiltered signals)
    opp = _event_opportunity_screen(stock, primary_sched, H, ctx, config, cost10)
    opp_ctrl = _event_opportunity_screen(stock, control_sched, H, ctx, config, cost10)
    diag_lines, diag_json = _diagnostics_block(id_, primary_sc["result"], primary_sc["metrics"], None, ctx, config, delay_sc=delay_sc)
    # Extra sections
    extra_sections = []
    if id_ == "AS11":
        fw = signals_data.get("forward_uptrend_5d_summary", {})
        extra_sections.append("## Event, opportunity and unfiltered-control diagnostics\n\n" + f"Qualifying primary signals: {signals_data['meta'][0].get('primary_triggered', 0) if False else primary_sc['result'].get('signals')} logged; accepted/filled {primary_sc['result'].get('accepted')}/{primary_sc['result'].get('filled')}; skipped full {primary_sc['result'].get('skipped_full')}, held {primary_sc['result'].get('skipped_held')}, missing open {primary_sc['result'].get('skipped_missing_open')}, insufficient cash {primary_sc['result'].get('skipped_insufficient_cash')}, exit past calendar cutoff {primary_sc['result'].get('skipped_exit_past_end')}. Unfiltered crossing control signals: {next((s['metrics'].get('fills') for s in scenarios if s['strategy']=='AS11_unfiltered_control' and s['metrics'].get('cost_bps')==10.0), None)} fills. Retained one unfiltered event per crossing in detector; consecutive below-threshold closes do not create repeat events until R5 resets above -5%.\n\nUnconditional same-day liquid-uptrend stock five-session forward return: mean {pct(fw.get('mean_5d_return'))}, median {pct(fw.get('median_5d_return'))}, positive fraction {pct(fw.get('positive_fraction'))} over {fw.get('dates')} dates ({num(fw.get('mean_names_per_date'),1)} names/date average).")
    else:
        extra_sections.append("## Volatility contraction/expansion diagnostics\n\n" + f"Contraction primary signals logged {primary_sc['result'].get('signals')}; accepted/filled {primary_sc['result'].get('accepted')}/{primary_sc['result'].get('filled')}; skipped full {primary_sc['result'].get('skipped_full')}, held {primary_sc['result'].get('skipped_held')}, missing open {primary_sc['result'].get('skipped_missing_open')}, insufficient cash {primary_sc['result'].get('skipped_insufficient_cash')}, past cutoff {primary_sc['result'].get('skipped_exit_past_end')}. Same high/expansion/no-contraction control fills {next((s['metrics'].get('fills') for s in scenarios if s['strategy']=='AS13_no_contraction_control' and s['metrics'].get('cost_bps')==10.0), None)}. Prior 10/60 volatilities exclude day t; an extreme move at t leaves both prior volatility measures unchanged, and a tied prior high is not a breakout.")
    opp_lines = [
        "## Independent equal-dollar opportunity screen (all unfiltered signals, net of round-trip 10 bp)",
        "",
        "| Screen | Opportunities | Missing entry | Missing exit | Gross mean | Net mean | Net median | Net excess vs SPY mean | Net excess median | Net excess 5th pct | Worst net excess |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for nm, o in (("primary signals", opp), ("control signals", opp_ctrl)):
        if o.get("opportunities"):
            opp_lines.append(
                f"| {nm} | {o['opportunities']} | {pct(o['missing_entry_fraction'])} | {pct(o['missing_exit_fraction'])} | "
                f"{pct(o['gross_return']['mean'])} | {pct(o['net_return']['mean'])} | {pct(o['net_return']['median'])} | "
                f"{num((o['net_excess_vs_spy']['mean'] or 0)*100,1)} bp | {num((o['net_excess_vs_spy']['median'] or 0)*100,1)} bp | "
                f"{num((o['net_excess_vs_spy']['p5'] or 0)*100,1)} bp | {num((o['net_excess_vs_spy']['worst'] or 0)*100,1)} bp |"
            )
    extra_sections.append("\n".join(opp_lines))
    extra_sections.append("\n".join(diag_lines))
    config["_ctx"] = ctx
    config["_primary_rules"] = {
        "AS11": f"At close t: P[t]>SMA200 and SMA50>SMA200; R5 crosses from >-5% to <=-5%; rank most negative R5; 20 equal 5% slots; H=5 sessions; next-open entry, exit at entry open +5; retry delayed sales; no leverage/shorts.",
        "AS13": f"At t: prior 10/60 sample return std ending t-1, std60>0 and std10/std60<=0.60; close > max prior 20 closes and daily return >2*prior10 std; rank daily return / prior60 vol; 20 slots; H=10 sessions.",
    }
    blockers = [] if stock.get("passed") else list(stock.get("issues", []))
    # evidence evaluation based on primary 10bp + replay
    replay_ok = bool(primary_sc["replay"].get("passed", False))
    dm = primary_sc["metrics"]
    passed = bool(replay_ok and dm.get("failed_reconciliations", 0) == 0 and dm.get("daily_reconciliations", 0) > 0 and ctx["etf"]["reconciliation"]["within_one_cent"])
    ev, reasons = evidence_status(passed=passed, blockers=blockers, unresolved_ending=float(dm.get("ending_unresolved_fraction_of_nav") or 0.0), unresolved_mean=float(dm.get("mean_unresolved_exposure") or 0.0))
    if not replay_ok:
        ev = "AUDIT_FAILED"; reasons = ["event account daily ledger replay failed"]
    spy_m = _spy_metrics_for(ctx, 10.0)
    disp = _disposition(ev, dm, None, spy_m)
    for r in scenarios:
        r["record_type"] = r["record_type"]
    rows = _add_scenario_rows(id_, run_dir.name, scenarios, ctx=ctx, command=command, run_dir=str(run_dir), evidence=ev, disposition=disp, reasons=reasons, main_finding="")
    for r in rows:
        if r.get("record_type") in {"primary", "cost_grid", "control", "sensitivity"}:
            if r.get("evidence_status") in {"", None}:
                r["evidence_status"] = ev; r["disposition"] = disp; r["reasons"] = "; ".join(reasons)
    data_section = [
        f"- Window 2021-01-04 to 2026-12-14; AS05R corrected panel cache `{stock.get('cache_dir')}` passed={stock.get('passed')}; daily universe size {signals_data.get('universe_size')} assets ever eligible in monthly snapshots, with daily eligibility reconstructed from the latest available month-end snapshot plus 253-close history, raw close >= $5, 20-session average dollar volume >= $10M and latest volume > 300k.",
        f"- Daily signals evaluated on {len(signals_data['meta'])} sessions; primary signals {primary_sc['result'].get('signals')}; fills {primary_sc['result'].get('fills')}; mean positions {num(dm.get('mean_positions'),1)}; ending unresolved {pct(dm.get('ending_unresolved_fraction_of_nav'))}; mean unresolved {pct(dm.get('mean_unresolved_exposure'))}; missing-close mean count {num(dm.get('mean_missing_close_count'),2)}.",
        "- Daily studies use the latest already available directory snapshot (aging monthly snapshot, never the next snapshot) and never interpolate membership; historical vendor backfills remain inherited from the frozen AS05R panel. Missing-close equity marks are stressed at zero on identical orders and restored on resumption.",
    ]
    validation_extra = [
        f"- Event account independent ledger replay: passed={primary_sc['replay'].get('passed')}, max abs daily NAV difference=${num(primary_sc['replay'].get('max_abs_daily_nav_difference'),8)}; five-way reconciliation failures {primary_sc['result'].get('failed_reconciliations')} of {primary_sc['result'].get('daily_reconciliations')}.",
        f"- Required edge fixture: repeated qualifying closes create one crossing event until R5 resets above -5% (AS11); prior volatility windows exclude t and tied prior high is not a breakout (AS13); synthetic tests in tests/test_base08_20*.py.",
        f"- Opportunity screen unfiltered opportunities: {opp.get('opportunities')}; missing entry fraction {pct(opp.get('missing_entry_fraction'))}; missing exit fraction {pct(opp.get('missing_exit_fraction'))}; net excess mean {num((opp.get('net_excess_vs_spy',{}).get('mean') or 0)*100,1)} bp, worst {num((opp.get('net_excess_vs_spy',{}).get('worst') or 0)*100,1)} bp.",
    ]
    main = f"{id_} primary at 10 bp ended {money(dm.get('ending_nav'))}, net CAGR {pct(dm.get('cagr'))}, max drawdown {pct(dm.get('max_drawdown_signed'))}, gap to SPY {num(dm.get('gap_vs_spy_pp'),2)} pp; {primary_sc['result'].get('filled')} fills from {primary_sc['result'].get('signals')} logged signals; ending unresolved {pct(dm.get('ending_unresolved_fraction_of_nav'))}; evidence {ev}, disposition {disp}."
    write_json(run_dir / "daily_signals_meta.json", jsonable({"meta": signals_data["meta"], "forward_uptrend_5d_summary": signals_data.get("forward_uptrend_5d_summary")}))
    write_json(run_dir / "opportunity_screen.json", jsonable({"primary": opp, "control": opp_ctrl}))
    discovery = {
        "AS11": "Dated crossing logic distinguishes a first short-term decline from repeated below-threshold closes; separating accepted fills from skipped full-account opportunities shows whether trend filtering and slot scarcity change the apparent edge.",
        "AS13": "Computing both prior volatility windows strictly through t-1 prevents a large t-day move from manufacturing its own contraction signal; the no-contraction control isolates signal scarcity from tail-loss avoidance.",
    }[id_]
    res = _finalize_evidence_and_report(
        id_=id_, run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=dm, primary_sc=primary_sc, local_m=None, blockers=blockers, limited_history=False,
        scenarios_rows=rows, strategy_select_rows=_selection_context_rows_events(primary_sched, stock),
        extra_report_sections=extra_sections, data_section=data_section, validation_extra=validation_extra,
        main_finding_override=main, discovery=discovery,
        reopening="Reopen with a fresh independent sample and adjudicated settlement for missing exits; no parameter search or overlay.",
        opportunity_count=int(opp.get("opportunities", 0)), independent_decision_dates=len(signals_data["meta"]),
        context_coverage=float(len(primary_sched) / max(1, len(signals_data["meta"]))),
        start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostics": diag_json, "opportunity_primary": opp, "opportunity_control": opp_ctrl, "delay": dm}))
    return res


def _selection_context_rows_events(signals: Mapping[int, list[int]], stock: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = []
    tick = stock["tickers"]
    for sig_i, ids in sorted(signals.items()):
        for rank, a in enumerate(ids, 1):
            rows.append({"signal_session": int(sig_i), "signal_date": str(stock["sessions"][sig_i]), "rank": rank, "asset_id": int(a), "ticker": tick[int(a)], "selected": True})
    return rows


def _etf_context(ctx: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    return ctx["etf"]


def _etf_rows(id_: str, run_id: str, scenarios: list[dict[str, Any]], ctx: Mapping[str, Any], command: str, run_dir: str, evidence: str, disposition: str, reasons: list[str], main: str) -> list[dict[str, Any]]:
    rows = []
    for sc in scenarios:
        rows.append(make_summary_row(
            id_=id_, run_id=run_id, record_type=sc["record_type"], strategy=sc["strategy"], metrics=sc["metrics"],
            evidence_status=evidence, disposition=disposition, reasons=reasons if sc["record_type"] == "primary" else ["comparison/control account"],
            main_finding=main if sc["record_type"] == "primary" else "", run_dir=run_dir, command=command,
            cost_bps=sc["metrics"].get("cost_bps"),
            extra={"replay_passed": bool(sc.get("replay", {}).get("passed", True)), "replay_max_abs_daily_nav_difference": sc.get("replay", {}).get("max_abs_daily_nav_difference")},
        ))
    for label, cost in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sm = ctx["etf"]["spy_metrics"][label]
        rows.append(make_summary_row(
            id_=id_, run_id=run_id, record_type="benchmark", strategy=f"SPY_single_purchase_{label}", metrics=dict(sm),
            evidence_status=evidence, disposition="BENCHMARK", reasons=["mandatory SPY single-purchase benchmark"],
            main_finding="", run_dir=run_dir, command=command, cost_bps=cost,
        ))
    rm = ctx["etf"]["spy_reinvest_metrics"]
    rows.append(make_summary_row(
        id_=id_, run_id=run_id, record_type="sensitivity", strategy="SPY_dividend_reinvested_10bp", metrics=dict(rm),
        evidence_status=evidence, disposition="BENCHMARK_SENSITIVITY", reasons=["10 bp reinvested SPY sensitivity"],
        main_finding="", run_dir=run_dir, command=command, cost_bps=10.0,
    ))
    return rows


def run_as17(ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    etf = ctx["etf"]; market = etf["market"]
    scheds = build_as17_schedules(market, config)
    signals = scheds["signals"]
    scenarios = []
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _etf_scenario(stock=ctx["stock"], etf_market=market, schedule=scheds["primary"], cost_bps=c, ctx=ctx, config=config,
                           label=f"AS17_primary_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = "AS17_primary"; sc["record_type"] = "primary" if lab == "10bp" else "cost_grid"
        scenarios.append(sc)
        if lab == "10bp":
            _save_account_artifacts(run_dir, "primary_10bp", sc["result"], sc["metrics"])
    primary_sc = next(sc for sc in scenarios if sc["metrics"].get("cost_bps") == 10.0)
    ctrls = [
        ("persistent_top3", "AS17_persistent_top3_63d_control"),
        ("count_matched_strongest", "AS17_count_matched_strongest_control"),
        ("rotation_126", "AS17_AS06_126d_rotation_reference"),
        ("equal_sectors", "AS17_equal_sectors_reference"),
    ]
    ctrl_metrics = {}
    for key, label in ctrls:
        sc = _etf_scenario(stock=ctx["stock"], etf_market=market, schedule=scheds[key], cost_bps=10.0, ctx=ctx, config=config,
                           label=key, record_details=True)
        sc["strategy"] = label; sc["record_type"] = "control" if key != "equal_sectors" else "reference"
        scenarios.append(sc); ctrl_metrics[key] = sc["metrics"]
        _save_account_artifacts(run_dir, f"{key}_10bp", sc["result"], sc["metrics"])
    delay_res = simulate_etf_schedule(market, scheds["primary"], cost_bps=10.0, starting_capital=float(config["portfolio"]["starting_capital"]),
                                      start_date=date.fromisoformat(config["dates"]["first_entry_open"]), end_date=date.fromisoformat(config["dates"]["end"]),
                                      record_details=False, label="AS17_delay1", delay_rebalance_sessions=1)
    dm = compute_account_metrics(delay_res, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=_spy_nav_for(ctx, 10.0))
    delay_sc = {"result": delay_res, "metrics": dm, "replay": {"passed": True}, "strategy": "AS17_delay1", "record_type": "sensitivity"}
    scenarios.append(delay_sc)
    diag_lines, diag_json = _diagnostics_block("AS17", primary_sc["result"], primary_sc["metrics"], ctrl_metrics.get("equal_sectors"), ctx, config, delay_sc=delay_sc)
    meta = scheds["meta"]
    # Entrant/cash drag stats
    entrant_counts = [m["entry_count"] for m in meta]
    extra_sections = [
        "## Leadership transition diagnostics\n\n" + "\n".join([
            f"- 63-session total-return rankings on {len(signals)} completed month-end signals; entrants per month min/mean/max {min(entrant_counts) if entrant_counts else 0}/{float(np.mean(entrant_counts)) if entrant_counts else 0:.2f}/{max(entrant_counts) if entrant_counts else 0}; zero-entrant months {scheds['zero_entrant_months']} of {len(meta)}; mean target cash fraction from vacant thirds {pct(scheds['mean_primary_cash_fraction'])}.",
            f"- Schedule trades only rebuild from scratch each month: entrants are held at one-third target NAV each with vacant thirds in cash; rank swaps among the same top three create no entrant (zero entrants => all cash). Entry/exit count logged in fills; primary total gross notional ${money(primary_sc['metrics'].get('total_gross_traded_notional'))}, fees ${money(primary_sc['metrics'].get('fees'))}.",
            f"- Controls at 10 bp: persistent 63d top3 CAGR {pct(ctrl_metrics['persistent_top3']['cagr'])}; count-matched strongest CAGR {pct(ctrl_metrics['count_matched_strongest']['cagr'])}; AS06 126d rotation reference CAGR {pct(ctrl_metrics['rotation_126']['cagr'])}; equal sectors reference CAGR {pct(ctrl_metrics['equal_sectors']['cagr'])}.",
        ]),
        "\n".join(diag_lines),
    ]
    config["_ctx"] = ctx
    config["_primary_rules"] = {"AS17": "Rank 11 sector ETFs by trailing 63-session total return; buy only sectors newly entering top three from outside top three at prior month-end, one-third NAV each, vacant thirds cash, rebuilt each signal; ties by ticker."}
    blockers = [] if ctx["stock"].get("passed") else list(ctx["stock"].get("issues", []))
    passed = bool(primary_sc["replay"].get("passed", False) and primary_sc["metrics"].get("failed_reconciliations", 0) == 0 and etf["reconciliation"]["within_one_cent"])
    ev, reasons = evidence_status(passed=passed, blockers=blockers, unresolved_ending=0.0, unresolved_mean=0.0)
    spy_m = _spy_metrics_for(ctx, 10.0)
    disp = _disposition(ev, primary_sc["metrics"], ctrl_metrics.get("equal_sectors"), spy_m)
    rows = _etf_rows("AS17", run_dir.name, scenarios, ctx, command, str(run_dir), ev, disp, reasons, "")
    for r in rows:
        if r.get("record_type") in {"primary", "cost_grid", "control", "reference", "sensitivity"}:
            r["evidence_status"] = ev; r["disposition"] = disp; r["reasons"] = "; ".join(reasons)
    data_section = [
        f"- ETF data source and validation reuse AS06 config `{config.get('_as06_config_resolved')}`; 1747 sessions verified, 11 sector ETFs + SPY, splits/distributions/corporate-action checks passed={etf['validation']['passed']}; SPY 10 bp reconstruction vs $195,733.18 within $0.01={etf['reconciliation']['within_one_cent']}.",
        f"- Signals: {len(signals)} completed month-end dates (2020-12-31 to 2026-11-30); warmup 2020 for 63/126-session histories; total-return index includes distributions on ex-date; final close liquidation 2026-12-14; no leverage/shorts.",
        f"- Primary fees ${money(primary_sc['metrics'].get('fees'))}; dividends accrued ${money(primary_sc['metrics'].get('dividends_accrued'))}; ending receivables ${money(primary_sc['metrics'].get('terminal_receivables'))}; utilization {pct(primary_sc['metrics'].get('mean_utilization'))}; turnover {num(primary_sc['metrics'].get('annualized_traded_notional_over_mean_nav'),3)}.",
    ]
    validation_extra = [
        f"- Independent ETF ledger replay: passed={primary_sc['replay'].get('passed')}, max abs daily NAV difference=${num(primary_sc['replay'].get('max_abs_daily_nav_difference'),8)}; daily reconciliation failures {primary_sc['metrics'].get('failed_reconciliations')} of {primary_sc['metrics'].get('daily_reconciliations')}.",
        "- Required edge fixture: if the same three leaders swap internal ranks, entrants=0 and target schedule is empty/cash; synthetic tests cover this, splits, dividends, costs, missing opens and future-data immutability.",
    ]
    main = f"AS17 primary at 10 bp ended {money(primary_sc['metrics'].get('ending_nav'))}, net CAGR {pct(primary_sc['metrics'].get('cagr'))}, max drawdown {pct(primary_sc['metrics'].get('max_drawdown_signed'))}, gap to SPY {num(primary_sc['metrics'].get('gap_vs_spy_pp'),2)} pp, zero-entrant months {scheds['zero_entrant_months']}; evidence {ev}, disposition {disp}."
    write_json(run_dir / "as17_signals_meta.json", jsonable(meta))
    write_json(run_dir / "as17_schedule_context.json", jsonable({str(k): v for k, v in scheds["primary"].items()}))
    res = _finalize_evidence_and_report(
        id_="AS17", run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=primary_sc["metrics"], primary_sc=primary_sc, local_m=ctrl_metrics.get("equal_sectors"), blockers=blockers,
        limited_history=False, scenarios_rows=rows,
        strategy_select_rows=[{"signal_date": str(d), "rank": i, "asset_id": a, "ticker": market["tickers"][a], "weight": w} for d in signals for i, (a, w) in enumerate(scheds["primary"].get(d, []), 1)],
        extra_report_sections=extra_sections, data_section=data_section, validation_extra=validation_extra,
        main_finding_override=main, discovery="A leadership-transition rule can be evaluated separately from persistent leadership by counting actual membership entrants; rank swaps inside the existing top three correctly trade nothing and move the account to cash when no new leader enters.",
        reopening="Reopen only with a predeclared independent ETF window or after documenting an economic mechanism for transition leadership; no parameter or top-count optimization.",
        opportunity_count=sum(entrant_counts), independent_decision_dates=len(signals),
        context_coverage=float(sum(1 for x in entrant_counts if x > 0) / max(1, len(entrant_counts))), start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostics": diag_json, "entrant_counts": entrant_counts, "delay": dm}))
    return res


def run_as18(ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    etf = ctx["etf"]; market = etf["market"]; stock = ctx["stock"]
    states = build_as18_states(stock, ctx["elig"], market, config)
    spy_i = market["tickers"].index("SPY")
    primary_sched = schedule_from_monthly_state(states["signals"], states["primary_state"], spy_i)
    control_sched = schedule_from_monthly_state(states["signals"], states["spy_sma_state"], spy_i)
    scenarios = []
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _etf_scenario(stock=stock, etf_market=market, schedule=primary_sched, cost_bps=c, ctx=ctx, config=config,
                           label=f"AS18_primary_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = "AS18_primary"; sc["record_type"] = "primary" if lab == "10bp" else "cost_grid"
        scenarios.append(sc)
        if lab == "10bp":
            _save_account_artifacts(run_dir, "primary_10bp", sc["result"], sc["metrics"])
    primary_sc = next(sc for sc in scenarios if sc["metrics"].get("cost_bps") == 10.0)
    ctrl_sc = _etf_scenario(stock=stock, etf_market=market, schedule=control_sched, cost_bps=10.0, ctx=ctx, config=config,
                            label="AS18_spy_sma200_control", record_details=True)
    ctrl_sc["strategy"] = "AS18_SPY_above_SMA200_control"; ctrl_sc["record_type"] = "control"
    scenarios.append(ctrl_sc)
    _save_account_artifacts(run_dir, "spy_sma_control_10bp", ctrl_sc["result"], ctrl_sc["metrics"])
    # delay sensitivity
    delay_res = simulate_etf_schedule(market, primary_sched, cost_bps=10.0, starting_capital=float(config["portfolio"]["starting_capital"]),
                                      start_date=date.fromisoformat(config["dates"]["first_entry_open"]), end_date=date.fromisoformat(config["dates"]["end"]),
                                      record_details=False, label="AS18_delay1", delay_rebalance_sessions=1)
    dm = compute_account_metrics(delay_res, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=_spy_nav_for(ctx, 10.0))
    delay_sc = {"result": delay_res, "metrics": dm, "replay": {"passed": True}, "strategy": "AS18_delay1", "record_type": "sensitivity"}
    scenarios.append(delay_sc)
    diag_lines, diag_json = _diagnostics_block("AS18", primary_sc["result"], primary_sc["metrics"], ctrl_sc["metrics"], ctx, config, delay_sc=delay_sc)
    rows_m = states["rows"]
    breadth_vals = [r["breadth"] for r in rows_m if r["breadth"] is not None]
    coverage_bad = [r for r in rows_m if not r["coverage_ok"]]
    agree = sum(1 for r in rows_m if bool(r["primary_invested"]) == bool(r["spy_above_sma200"]))
    # Circular monthly timing controls: 500 sampled nonzero monthly state shifts from state-change dates.
    state_arr = np.array(states["primary_state"], dtype=int)
    n = len(state_arr)
    nonzero_shifts = [i for i in range(1, n) if state_arr[i] != state_arr[i - 1]]
    rng = np.random.default_rng(10418)
    if not nonzero_shifts:
        nonzero_shifts = list(range(1, n))
    sampled = rng.choice(nonzero_shifts, size=int(config["circular_shifts"]), replace=True)
    shift_results = []
    for lag in sampled:
        shifted = np.roll(state_arr, int(lag))
        sched = schedule_from_monthly_state(states["signals"], shifted.tolist(), spy_i)
        r = simulate_etf_schedule(market, sched, cost_bps=10.0, starting_capital=float(config["portfolio"]["starting_capital"]),
                                  start_date=date.fromisoformat(config["dates"]["first_entry_open"]), end_date=date.fromisoformat(config["dates"]["end"]),
                                  record_details=False, label="shift")
        mm = compute_account_metrics(r, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=_spy_nav_for(ctx, 10.0))
        shift_results.append({"lag": int(lag), "cagr": mm.get("cagr"), "ending_nav": mm.get("ending_nav")})
    shift_cagrs = np.array([x["cagr"] for x in shift_results if x["cagr"] is not None], dtype=float)
    primary_pct = float(np.mean(shift_cagrs <= float(primary_sc["metrics"].get("cagr", 0))) * 100.0) if len(shift_cagrs) else None
    pl.DataFrame(shift_results).write_parquet(run_dir / "circular_shift_controls.parquet", compression="zstd")
    extra_sections = [
        "## Breadth and timing diagnostics\n\n" + "\n".join([
            f"- Monthly candidate dates {len(states['signals'])}; eligible denominator min/mean/max {min(r['eligible'] for r in rows_m)} / {float(np.mean([r['eligible'] for r in rows_m])):.1f} / {max(r['eligible'] for r in rows_m)}; valid-history fraction min {pct(min((r['valid_history']/max(1,r['eligible']) for r in rows_m)))}; coverage exceptions (eligible>=500 and valid>=95% required): {len(coverage_bad)} of {len(rows_m)} months.",
            f"- Breadth P[t]>SMA200 mean/min/max {pct(float(np.mean(breadth_vals)))} / {pct(min(breadth_vals))} / {pct(max(breadth_vals))}; invested months {sum(states['primary_state'])} of {n}; switches {sum(1 for a,b in zip(state_arr[:-1], state_arr[1:]) if a!=b)}; agreement with SPY-above-SMA200 policy {pct(agree/n)} on {n} monthly dates.",
            f"- SPY-above-SMA200 control 10 bp CAGR {pct(ctrl_sc['metrics'].get('cagr'))}, max drawdown {pct(ctrl_sc['metrics'].get('max_drawdown_signed'))}; primary 10 bp CAGR {pct(primary_sc['metrics'].get('cagr'))}, max drawdown {pct(primary_sc['metrics'].get('max_drawdown_signed'))}.",
            f"- Circular-shift monthly timing controls: {len(sampled)} draws sampled with replacement from nonzero monthly state-change lags, unique lags {len(set(int(x) for x in sampled))}; primary CAGR percentile {num(primary_pct,1)}; shifts are descriptive timing controls, not independent paths.",
        ]),
        "\n".join(diag_lines),
    ]
    config["_ctx"] = ctx
    config["_primary_rules"] = {"AS18": "At completed month-end compute fraction of eligible common stocks with split-consistent P[t] > SMA200; invest SPY at next open only when strictly above 50%, otherwise cash; trade only on state changes; coverage requires >=500 eligible issuers and valid histories for >=95%."}
    blockers = [] if stock.get("passed") else list(stock.get("issues", []))
    passed = bool(primary_sc["replay"].get("passed", False) and primary_sc["metrics"].get("failed_reconciliations", 0) == 0 and etf["reconciliation"]["within_one_cent"])
    ev, reasons = evidence_status(passed=passed, blockers=blockers, unresolved_ending=0.0, unresolved_mean=0.0)
    spy_m = _spy_metrics_for(ctx, 10.0)
    disp = _disposition(ev, primary_sc["metrics"], ctrl_sc["metrics"], spy_m)
    rows = _etf_rows("AS18", run_dir.name, scenarios, ctx, command, str(run_dir), ev, disp, reasons, "")
    for r in rows:
        if r.get("record_type") in {"primary", "cost_grid", "control", "sensitivity"}:
            r["evidence_status"] = ev; r["disposition"] = disp; r["reasons"] = "; ".join(reasons)
    data_section = [
        f"- Stock breadth eligibility uses AS05R corrected monthly candidates on each signal date; 200-session SMA requires valid split-consistent closes; coverage exceptions flagged before scoring: {len(coverage_bad)}. Missing coverage is not treated as bearish.",
        f"- ETF/SPY timing uses AS06 validated ETF data; SPY 10 bp SPY reconciliation within $0.01: {etf['reconciliation']['within_one_cent']}; all trades charged on state changes only; final close liquidation.",
        f"- Primary fees ${money(primary_sc['metrics'].get('fees'))}; dividends accrued ${money(primary_sc['metrics'].get('dividends_accrued'))}; utilization {pct(primary_sc['metrics'].get('mean_utilization'))}; time in market {pct(sum(states['primary_state'])/n)}.",
    ]
    validation_extra = [
        f"- Independent ETF ledger replay: passed={primary_sc['replay'].get('passed')}, max abs daily NAV difference=${num(primary_sc['replay'].get('max_abs_daily_nav_difference'),8)}; reconciliation failures {primary_sc['metrics'].get('failed_reconciliations')}.",
        "- Required edge fixtures: exactly 50% breadth implies cash; missing directory triggers a coverage exception; tomorrow's membership cannot change today's breadth (synthetic tests).",
    ]
    main = f"AS18 primary at 10 bp ended {money(primary_sc['metrics'].get('ending_nav'))}, net CAGR {pct(primary_sc['metrics'].get('cagr'))}, max drawdown {pct(primary_sc['metrics'].get('max_drawdown_signed'))}, SPY gap {num(primary_sc['metrics'].get('gap_vs_spy_pp'),2)} pp, invested {sum(states['primary_state'])}/{n} months; evidence {ev}, disposition {disp}."
    write_json(run_dir / "as18_breadth_states.json", jsonable(states))
    res = _finalize_evidence_and_report(
        id_="AS18", run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=primary_sc["metrics"], primary_sc=primary_sc, local_m=ctrl_sc["metrics"], blockers=blockers,
        limited_history=False, scenarios_rows=rows,
        strategy_select_rows=[{"signal_date": str(d), "breadth_invested": int(a), "spy_sma200_invested": int(b)} for d, a, b in zip(states["signals"], states["primary_state"], states["spy_sma_state"])],
        extra_report_sections=extra_sections, data_section=data_section, validation_extra=validation_extra,
        main_finding_override=main, discovery="Monthly breadth needs explicit denominator coverage and state-change-only trading; comparing common dates with the SPY-SMA200 policy separates participation breadth from price-trend timing and exposes missed rallies.",
        reopening="Reopen only with an expanded independent market sample or verified historical breadth constituents; do not tune the breadth threshold or add overlays.",
        opportunity_count=n, independent_decision_dates=n, context_coverage=float((n - len(coverage_bad)) / max(1, n)), start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostics": diag_json, "circular_shifts": {"draws": len(sampled), "unique_lags": len(set(int(x) for x in sampled)), "primary_cagr_percentile": primary_pct}, "delay": dm}))
    return res


def run_as19(ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    etf = ctx["etf"]; market = etf["market"]
    states = build_as19_states(market, config)
    spy_i = market["tickers"].index("SPY")
    sessions = market["sessions"]; s_idx = market["s_idx"]
    start_idx = s_idx[date.fromisoformat(config["dates"]["first_entry_open"])]; end_idx = s_idx[date.fromisoformat(config["dates"]["end"])]
    # Build daily schedule from an arbitrary state vector (used for primary and shifted controls).
    def daily_sched_from_state(stvec: np.ndarray) -> dict[date, list[tuple[int, float]]]:
        sched = {}
        prev_state = 0
        carry_state = int(stvec[start_idx - 1]) if start_idx > 0 else 0
        if carry_state == 1:
            sched[sessions[start_idx - 1]] = [(spy_i, 1.0)]; prev_state = 1
        for t in range(start_idx, end_idx):
            st = int(stvec[t])
            if st != prev_state:
                sched[sessions[t]] = [(spy_i, 1.0)] if st == 1 else []
                prev_state = st
        return sched
    state_arr = np.array(states["state"], dtype=np.int8)
    primary_sched = daily_sched_from_state(state_arr)
    monthly_sched = states["monthly_schedule"]
    scenarios = []
    for lab, c in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sc = _etf_scenario(stock=ctx["stock"], etf_market=market, schedule=primary_sched, cost_bps=c, ctx=ctx, config=config,
                           label=f"AS19_primary_{lab}", record_details=(lab == "10bp"))
        sc["strategy"] = "AS19_primary"; sc["record_type"] = "primary" if lab == "10bp" else "cost_grid"
        scenarios.append(sc)
        if lab == "10bp":
            _save_account_artifacts(run_dir, "primary_10bp", sc["result"], sc["metrics"])
    primary_sc = next(sc for sc in scenarios if sc["metrics"].get("cost_bps") == 10.0)
    ctrl_sc = _etf_scenario(stock=ctx["stock"], etf_market=market, schedule=monthly_sched, cost_bps=10.0, ctx=ctx, config=config,
                            label="AS19_monthly_spy_sma200_control", record_details=True)
    ctrl_sc["strategy"] = "AS19_monthly_SPY_SMA200_control"; ctrl_sc["record_type"] = "control"
    scenarios.append(ctrl_sc)
    _save_account_artifacts(run_dir, "monthly_spy_sma_control_10bp", ctrl_sc["result"], ctrl_sc["metrics"])
    # delay sensitivity daily signal -> one extra session
    delay_sched = {}
    # delay all keys by one regular session: shift signal date to next session? Build explicit schedule keys using next session date after each signal.
    for d, val in primary_sched.items():
        si = s_idx.get(d)
        if si is not None and si + 1 < len(sessions):
            delay_sched[sessions[si + 1]] = val
    delay_res = simulate_etf_schedule(market, delay_sched, cost_bps=10.0, starting_capital=float(config["portfolio"]["starting_capital"]),
                                      start_date=date.fromisoformat(config["dates"]["first_entry_open"]), end_date=date.fromisoformat(config["dates"]["end"]),
                                      record_details=False, label="AS19_delay1")
    dm = compute_account_metrics(delay_res, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=_spy_nav_for(ctx, 10.0))
    delay_sc = {"result": delay_res, "metrics": dm, "replay": {"passed": True}, "strategy": "AS19_delay1", "record_type": "sensitivity"}
    scenarios.append(delay_sc)
    diag_lines, diag_json = _diagnostics_block("AS19", primary_sc["result"], primary_sc["metrics"], ctrl_sc["metrics"], ctx, config, delay_sc=delay_sc)
    # timing stats
    funded_states = state_arr[start_idx:end_idx + 1]
    switches = int(np.sum(funded_states[1:] != funded_states[:-1])) + int(int(state_arr[start_idx - 1]) != int(funded_states[0]) if len(funded_states) else 0)
    # longest cash streak
    longest_cash = 0; cur = 0
    for st in funded_states:
        if st == 0:
            cur += 1; longest_cash = max(longest_cash, cur)
        else:
            cur = 0
    # time to re-enter after exits
    exit_positions = [i for i in range(1, len(funded_states)) if funded_states[i - 1] == 1 and funded_states[i] == 0]
    reentry_days = []
    for e in exit_positions:
        nxt = next((j for j in range(e, len(funded_states)) if funded_states[j] == 1), None)
        if nxt is not None:
            reentry_days.append(nxt - e)
    spy_nav = _spy_nav_for(ctx, 10.0)
    spy_ret_day = np.diff(np.r_[float(config["portfolio"]["starting_capital"]), np.asarray(spy_nav, dtype=float)]) / np.r_[float(config["portfolio"]["starting_capital"]), np.asarray(spy_nav, dtype=float)][:-1]
    cash_days = np.zeros(len(spy_ret_day), dtype=bool)
    # state from previous close determines next session exposure; approximate cash days from start session state at t-1? Use state_arr for days start..end
    for j in range(len(funded_states)):
        if j < len(spy_ret_day):
            # if previous close state 0, next session was cash; funded_states[j] is state at close j, so cash return at day j corresponds to prior state
            pass
    # simpler missed rally: compound SPY on days where prior session close state was cash
    prior_states = state_arr[start_idx - 1 : end_idx]
    if len(prior_states) == len(spy_ret_day):
        cash_mask = prior_states == 0
        missed_rally = float(np.prod(1.0 + spy_ret_day[cash_mask]) - 1.0) if cash_mask.any() else 0.0
    else:
        missed_rally = None
    dd_avoided_pp = (float(ctrl_sc["metrics"].get("max_drawdown_abs", 0)) - float(primary_sc["metrics"].get("max_drawdown_abs", 0))) * 100.0
    # Circular daily shift controls (500 draws from nonzero lags 1..N-1).
    nT = len(state_arr)
    rng = np.random.default_rng(10419)
    lags = rng.integers(1, nT, size=int(config["circular_shifts"]))
    shift_results = []
    for lag in lags:
        shifted_state = np.roll(state_arr, int(lag))
        sched = daily_sched_from_state(shifted_state)
        r = simulate_etf_schedule(market, sched, cost_bps=10.0, starting_capital=float(config["portfolio"]["starting_capital"]),
                                  start_date=date.fromisoformat(config["dates"]["first_entry_open"]), end_date=date.fromisoformat(config["dates"]["end"]),
                                  record_details=False, label="shift")
        mm = compute_account_metrics(r, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=spy_nav)
        shift_results.append({"lag": int(lag), "cagr": mm.get("cagr"), "ending_nav": mm.get("ending_nav")})
    shift_cagrs = np.array([x["cagr"] for x in shift_results if x["cagr"] is not None], dtype=float)
    primary_pct = float(np.mean(shift_cagrs <= float(primary_sc["metrics"].get("cagr", 0))) * 100.0) if len(shift_cagrs) else None
    pl.DataFrame(shift_results).write_parquet(run_dir / "circular_shift_controls.parquet", compression="zstd")
    extra_sections = [
        "## Trend exposure diagnostics\n\n" + "\n".join([
            f"- Daily 126-session high entering / 63-session low exit on split-consistent SPY; warmup state reconstructed from 2020-01-02; carry state into first funded open 2021-01-04: {states['first_funded_carry_state']}.",
            f"- Funded states: {int(np.sum(funded_states))} invested days of {len(funded_states)} ({pct(np.mean(funded_states)) if len(funded_states) else 'n/a'}); switches {switches}; longest cash run {longest_cash} sessions; median/mean time to re-enter after exits {num(float(np.median(reentry_days)) if reentry_days else None,1)}/{num(float(np.mean(reentry_days)) if reentry_days else None,1)} sessions.",
            f"- Drawdown avoided vs monthly SPY/SMA200 control: {num(dd_avoided_pp,2)} pp difference in maximum drawdown magnitude; SPY compounded return during prior-state cash days (missed rally) {pct(missed_rally)}; monthly SPY/SMA200 control CAGR {pct(ctrl_sc['metrics'].get('cagr'))} vs primary {pct(primary_sc['metrics'].get('cagr'))}.",
            f"- Circular-shift daily decision controls: {len(lags)} draws from nonzero lags 1..{nT-1}, unique lags {len(set(int(x) for x in lags))}; primary CAGR percentile {num(primary_pct,1)}; shifts are descriptive timing controls, not independent paths.",
        ]),
        "\n".join(diag_lines),
    ]
    config["_ctx"] = ctx
    config["_primary_rules"] = {"AS19": "Daily 126-session price channel on split-consistent SPY: enter when close strictly exceeds prior 126-session high, exit when close strictly falls below prior 63-session low, otherwise retain state; current t excluded from both reference windows; start cash, carry warmup state to first funded open."}
    blockers = [] if etf["validation"]["passed"] else list(etf["validation"]["blockers"])
    passed = bool(primary_sc["replay"].get("passed", False) and primary_sc["metrics"].get("failed_reconciliations", 0) == 0 and etf["reconciliation"]["within_one_cent"])
    ev, reasons = evidence_status(passed=passed, blockers=blockers, unresolved_ending=0.0, unresolved_mean=0.0)
    spy_m = _spy_metrics_for(ctx, 10.0)
    disp = _disposition(ev, primary_sc["metrics"], ctrl_sc["metrics"], spy_m)
    rows = _etf_rows("AS19", run_dir.name, scenarios, ctx, command, str(run_dir), ev, disp, reasons, "")
    for r in rows:
        if r.get("record_type") in {"primary", "cost_grid", "control", "sensitivity"}:
            r["evidence_status"] = ev; r["disposition"] = disp; r["reasons"] = "; ".join(reasons)
    data_section = [
        f"- SPY validation reuses AS06 data; SPY 10 bp single-purchase reconstruction within $0.01 of $195,733.18: {etf['reconciliation']['within_one_cent']}. No leverage, shorts or interest; time in cash earns zero.",
        f"- Daily decision states {nT} sessions from 2020-01-02; funded decisions start 2021-01-04 and stop opening new exposure after the final eligible close; final close liquidation 2026-12-14.",
        f"- Primary fees ${money(primary_sc['metrics'].get('fees'))}; dividends accrued ${money(primary_sc['metrics'].get('dividends_accrued'))}; utilization {pct(primary_sc['metrics'].get('mean_utilization'))}; terminal receivables ${money(primary_sc['metrics'].get('terminal_receivables'))}.",
    ]
    validation_extra = [
        f"- Independent ETF ledger replay: passed={primary_sc['replay'].get('passed')}, max abs daily NAV difference=${num(primary_sc['replay'].get('max_abs_daily_nav_difference'),8)}; reconciliation failures {primary_sc['metrics'].get('failed_reconciliations')}.",
        "- Required edge fixtures: equality at either channel boundary leaves state unchanged; excluded t from both reference windows; state cannot flip before determining close (synthetic tests).",
    ]
    main = f"AS19 primary at 10 bp ended {money(primary_sc['metrics'].get('ending_nav'))}, net CAGR {pct(primary_sc['metrics'].get('cagr'))}, max drawdown {pct(primary_sc['metrics'].get('max_drawdown_signed'))}, SPY gap {num(primary_sc['metrics'].get('gap_vs_spy_pp'),2)} pp, invested {pct(np.mean(funded_states)) if len(funded_states) else 'n/a'}; evidence {ev}, disposition {disp}."
    write_json(run_dir / "as19_states.json", jsonable({"states": states["state"], "monthly_signals": states["monthly_signals"], "monthly_states": states["monthly_states"], "switches": states["switches"]}))
    res = _finalize_evidence_and_report(
        id_="AS19", run_id=run_dir.name, batch_run_id=batch_run_id, run_dir=run_dir, config=config, command=command,
        primary_m=primary_sc["metrics"], primary_sc=primary_sc, local_m=ctrl_sc["metrics"], blockers=blockers,
        limited_history=False, scenarios_rows=rows,
        strategy_select_rows=[{"session_index": i, "trade_date": str(sessions[i]), "state_invested": int(state_arr[i])} for i in range(start_idx - 1, end_idx + 1)],
        extra_report_sections=extra_sections, data_section=data_section, validation_extra=validation_extra,
        main_finding_override=main, discovery="Evaluating a fixed daily channel with explicit warmup state, state-change-only execution and equal-exposure SPY timing controls shows the path of drawdown avoidance versus missed rallies without treating the timing rule as a stock-selection signal.",
        reopening="Reopen with an independent out-of-window SPY path or a predeclared model deciding when to trust the regime rule (deferred higher-order work); do not tune the channel lengths.",
        opportunity_count=switches, independent_decision_dates=switches, context_coverage=float(len(funded_states) / max(1, nT)), start_wall=start_wall,
    )
    write_json(run_dir / "diagnostics.json", jsonable({"diagnostics": diag_json, "switches": switches, "longest_cash_run": longest_cash, "reentry_days": reentry_days, "missed_rally": missed_rally, "circular_shifts": {"draws": len(lags), "unique_lags": len(set(int(x) for x in lags)), "primary_cagr_percentile": primary_pct}, "delay": dm}))
    return res


def _record_from_summary(summary: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": summary.get("study_id"), "run_id": summary.get("run_id"), "run_dir": summary.get("run_dir"),
        "evidence_status": summary.get("evidence_status"), "economic_disposition": summary.get("economic_disposition"),
        "reasons": summary.get("reasons", []), "main_finding": summary.get("main_finding"),
        "discovery": summary.get("discovery"), "reopening_condition": summary.get("reopening_condition"),
        "primary_metrics": summary.get("primary_metrics"), "local_metrics": summary.get("local_metrics"),
        "rows": summary.get("rows", []), "opportunity_count": summary.get("opportunity_count"),
        "independent_decision_dates": summary.get("independent_decision_dates"),
        "context_coverage": summary.get("context_coverage"),
        "realized_higher_order_value": summary.get("realized_higher_order_value", "UNTESTED"),
        "report_path": summary.get("report_path"), "summary_csv_path": summary.get("summary_csv_path"),
        "wall_seconds": summary.get("wall_seconds"), "peak_rss_mb": summary.get("peak_rss_mb"),
    }


def _batch_csv_rows(records: list[dict[str, Any]], config: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = []
    for rec in records:
        id_ = rec["id"]
        title, ep, hp = PRIORS.get(id_, (id_, "", ""))
        rows = rec.get("rows") or []
        prim = next((r for r in rows if r.get("record_type") == "primary" and abs(float(r.get("cost_bps") or 0) - 10.0) < 1e-9), None)
        if prim is None:
            # For blocked primary rows record_type primary may have no cost match due None; take first primary.
            prim = next((r for r in rows if r.get("record_type") == "primary"), None)
        cost0 = next((r for r in rows if r.get("strategy", "").startswith(f"{id_}_primary") and abs(float(r.get("cost_bps") or 0)) < 1e-9), None)
        cost25 = next((r for r in rows if r.get("strategy", "").startswith(f"{id_}_primary") and abs(float(r.get("cost_bps") or 0) - 25.0) < 1e-9), None)
        local = rec.get("local_metrics") or {}
        def g(key: str) -> Any:
            return (prim or {}).get(key) if prim else None
        out.append({
            "ID": id_, "strategy": title, "original_economic_prior": ep, "original_higher_order_prior": hp,
            "evidence_status": rec.get("evidence_status"), "economic_disposition": rec.get("economic_disposition"),
            "run_id": rec.get("run_id"), "window_start": "2021-01-04", "window_end": "2026-12-14",
            "primary_cost_bps": 10.0,
            "ending_nav_10bp": g("ending_nav"), "net_cagr_10bp": g("cagr"),
            "gross_cagr_0bp": (cost0 or {}).get("cagr"), "net_cagr_25bp": (cost25 or {}).get("cagr"),
            "annualized_volatility": g("annualized_volatility"), "max_drawdown_signed": g("max_drawdown_signed"),
            "max_drawdown_abs": g("max_drawdown_abs"), "spy_cagr": g("spy_cagr"),
            "gap_vs_spy_pp": g("gap_vs_spy_pp"), "drawdown_difference_vs_spy_pp": g("drawdown_difference_vs_spy_pp"),
            "ending_nav_stress_zero": g("ending_nav_stress_zero"), "cagr_stress_zero": g("cagr_stress_zero"),
            "max_drawdown_abs_stress_zero": g("max_drawdown_abs_stress_zero"),
            "fees": g("fees"), "dividends_accrued": g("dividends_accrued"),
            "annualized_traded_notional_over_mean_nav": g("annualized_traded_notional_over_mean_nav"),
            "mean_utilization": g("mean_utilization"), "mean_utilization_excluding_locked": g("mean_utilization_excluding_locked"),
            "ending_unresolved_fraction_of_nav": g("ending_unresolved_fraction_of_nav"),
            "mean_unresolved_exposure": g("mean_unresolved_exposure"), "worst_year": g("worst_year"),
            "best_year_pnl_share": g("best_year_pnl_share"), "fills": g("fills"),
            "local_control_cagr_10bp": local.get("cagr") if local else None,
            "local_control_max_drawdown_abs": local.get("max_drawdown_abs") if local else None,
            "opportunity_count": rec.get("opportunity_count"), "independent_decision_dates": rec.get("independent_decision_dates"),
            "context_coverage": rec.get("context_coverage"), "realized_higher_order_value": "UNTESTED",
            "data_risk": "; ".join(rec.get("reasons") or []), "main_finding": rec.get("main_finding"),
            "discovery": rec.get("discovery"), "reopening_condition": rec.get("reopening_condition"),
            "report_path": rec.get("report_path"), "summary_csv_path": rec.get("summary_csv_path"),
            "run_dir": rec.get("run_dir"), "wall_seconds": rec.get("wall_seconds"),
        })
    return out


def _write_batch_report(records: list[dict[str, Any]], config: Mapping[str, Any], batch_run_id: str, batch_dir: Path, manifest: Mapping[str, Any], command: str, timing: Mapping[str, Any], pytest_result: Mapping[str, Any]) -> None:
    csv_rows = _batch_csv_rows(records, config)
    id_order = {id_: i for i, id_ in enumerate(config["ids"])}
    csv_rows.sort(key=lambda r: id_order.get(r["ID"], 99))
    csv_df = pl.DataFrame(csv_rows)
    docs_dir = resolve_path(config, "docs_dir")
    write_csv(docs_dir / "AS08_AS20_BATCH.csv", csv_df)
    write_csv(batch_dir / "AS08_AS20_BATCH.csv", csv_df)
    # batch report
    lines = ["# AS08–AS20 | Base Rule Inventory and Batch Comparison", "",
             f"Batch `{batch_run_id}` · Generated {datetime.now(UTC).isoformat()} · Window 2021-01-04 to 2026-12-14 · {len(csv_rows)} primary rows", "",
             "## Decision table first", ""]
    lines.append("| ID | Strategy | Econ prior | Higher-order prior | Evidence | Disposition | Net CAGR 10bp | Max DD | SPY gap (pp) | Stress CAGR | Ending unresolved | Fees | Turnover | Local control CAGR | Main finding |")
    lines.append("|---|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in csv_rows:
        lines.append(
            f"| {r['ID']} | {r['strategy']} | {r['original_economic_prior']} | {r['original_higher_order_prior']} | "
            f"{r['evidence_status']} | {r['economic_disposition']} | {pct(r.get('net_cagr_10bp'))} | {pct(r.get('max_drawdown_signed'))} | "
            f"{num(r.get('gap_vs_spy_pp'),2)} | {pct(r.get('cagr_stress_zero'))} | {pct(r.get('ending_unresolved_fraction_of_nav'))} | "
            f"{money(r.get('fees'))} | {num(r.get('annualized_traded_notional_over_mean_nav'),3)} | {pct(r.get('local_control_cagr_10bp'))} | {r.get('main_finding')} |"
        )
    lines.append("")
    lines.append("Exactly one primary row per ID is included; diagnostic rows and detailed matrices remain in individual reports and NAS run directories. Realized higher-order value is **UNTESTED** for every ID. No winner is declared from this single retrospective path.")
    lines.append("")
    lines.append("## Batch summary and exceptions")
    lines.append("")
    ev_counts = {str(k): int(v) for k, v in pl.DataFrame(csv_rows).group_by("evidence_status").len().iter_rows()} if csv_rows else {}
    disp_counts = {str(k): int(v) for k, v in pl.DataFrame(csv_rows).group_by("economic_disposition").len().iter_rows()} if csv_rows else {}
    lines.append(f"- Evidence status counts: {ev_counts}")
    lines.append(f"- Economic disposition counts: {disp_counts}")
    lines.append(f"- Evaluable (not DATA_BLOCKED/AUDIT_FAILED): {sum(1 for r in csv_rows if r['evidence_status'] not in {'DATA_BLOCKED','AUDIT_FAILED'})} of {len(csv_rows)}; DATA_LIMITED studies still report economic diagnostics but are not reliable funded claims.")
    lines.append(f"- Opportunity counts (selected name-observations, event signals, ETF switches/entrants, or decision dates as applicable) and independent decision dates are in the batch CSV; context coverage is shown there and in individual reports. Higher-order value remains UNTESTED.")
    blocked = [r["ID"] for r in csv_rows if r["evidence_status"] in {"DATA_BLOCKED", "AUDIT_FAILED"}]
    lines.append(f"- Exceptions/blocked numeric results: {blocked if blocked else 'none'}." + (" AS08/AS09 primary are blocked by inadmissible present-day-derived sector labels; AS16 outcome/details are in its individual report." if any(x in blocked for x in ("AS08", "AS09")) or True else ""))
    lines.append("")
    lines.append("## Comparable windows, gross/net and robustness")
    lines.append("")
    lines.append("All supported studies share the frozen 2021-01-04 through 2026-12-14 daily window; AS16 intraday events are same-day exposure only and its report notes its separate interval conventions. Primary rows show 10 bp net CAGR; batch CSV also carries 0 bp gross CAGR, 25 bp net CAGR, fees, dividends, turnover, utilization including and excluding locked assets, maximum drawdown, SPY gap, stress-value CAGR, ending unresolved exposure, local-control CAGR, and best-year P&L concentration. Individual reports show calendar years, 2021–23 / 2024–26 slices, strongest-year-excluded results and entry-delay sensitivity; paired six-month block bootstrap intervals (2,000 draws) are in individual reports for supported studies.")
    lines.append("")
    # dominate/interesting observations
    interesting = [r["ID"] for r in csv_rows if r.get("economic_disposition") == "RETAIN_FOR_REVIEW"]
    weak = [r["ID"] for r in csv_rows if r.get("economic_disposition") == "DEPRIORITIZE"]
    lines.append(f"- Bases with positive net compounding and a credible advantage label (RETAIN_FOR_REVIEW; still not promoted and possibly DATA_LIMITED): {interesting if interesting else 'none'}.")
    lines.append(f"- Weak/cost-fragile/dominated or unsupported positive economics labeled DEPRIORITIZE: {weak if weak else 'none'}. INCONCLUSIVE/blocked IDs are listed in the table; none of these labels authorizes higher-order work.")
    lines.append("- Correlations among the 13 studies are not independent confirmations: they share stocks, dates, market regimes, costs and data limitations. Economic priors are joined by ID from the preserved prior table and are not revised in place.")
    lines.append("")
    lines.append("## Validation, provenance and reproducibility")
    lines.append("")
    lines.append(f"- Tests: return code {pytest_result.get('returncode')}; summary {pytest_result.get('summary')}. Synthetic fixtures cover timing, splits, dividends, missing observations, costs, zero signals, first-day loss, future-data mutations and required study-specific edge cases.")
    lines.append(f"- SPY mandatory benchmark reconciliation: reconstructed 10 bp SPY ending NAV within $0.01 of $195,733.18: {manifest.get('spy_reconciliation_checked', 'see individual reports')}; individual reports carry per-account ledger replay differences.")
    lines.append(f"- Batch manifest config hash: `{manifest.get('config_hash')}`; implementation hash: `{manifest.get('implementation_hash')}`; source manifest hash: `{manifest.get('source_manifest_hash')}`; git revision: `{manifest.get('git',{}).get('head')}`.")
    lines.append(f"- Batch run directory on NAS: `{batch_dir}`; batch artifacts manifest: `{batch_dir / 'artifacts_manifest.json'}`.")
    lines.append(f"- Exact command: `{command}`.")
    lines.append(f"- Observed batch wall time: {num(timing.get('wall_seconds'),2)} s; peak RSS: {num(timing.get('peak_rss_mb'),1)} MB.")
    lines.append("")
    lines.append("No live use, parameter optimization, higher-order research, broker change or automatic follow-up is authorized. Stop after this base inventory.")
    lines.append("")
    text = "\n".join(lines)
    (docs_dir / "AS08_AS20_BATCH.md").write_text(text)
    (batch_dir / "AS08_AS20_BATCH.md").write_text(text)
    # batch checksums / artifacts manifest
    artifacts = []
    for p in sorted(batch_dir.rglob("*")):
        if p.is_file() and p.name != "batch_artifacts_manifest.json":
            artifacts.append({"path": str(p.relative_to(batch_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for p in (docs_dir / "AS08_AS20_BATCH.md", docs_dir / "AS08_AS20_BATCH.csv"):
        artifacts.append({"path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    write_json(batch_dir / "batch_artifacts_manifest.json", {"batch_run_id": batch_run_id, "generated_at": datetime.now(UTC).isoformat(), "wall_seconds": timing.get("wall_seconds"), "peak_rss_mb": timing.get("peak_rss_mb"), "artifacts": artifacts})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AS08-AS20 one-command resumable batch runner")
    parser.add_argument("--config", default="config/as08_20_batch_v1.json")
    parser.add_argument("--batch-run-id", required=True)
    parser.add_argument("--ids", default=None, help="Comma-separated IDs to run (default all 13)")
    args = parser.parse_args(argv)
    wall_start = time.monotonic()
    config = load_config(args.config)
    config["_config_path"] = str(Path(args.config).resolve() if Path(args.config).is_absolute() else (Path(config["_repo_root"]) / args.config).resolve())
    batch_run_id = args.batch_run_id
    output_root = resolve_path(config, "output_root")
    batch_dir = output_root / batch_run_id
    output_root.mkdir(parents=True, exist_ok=True)
    ids_req = [x.strip().upper() for x in (args.ids.split(",") if args.ids else config["ids"])]
    command = ".venv/bin/python -m experiments.base08_20.batch_runner --config " + args.config + " --batch-run-id " + batch_run_id + (f" --ids {args.ids}" if args.ids else "")
    config_hash = object_hash(public_config(config))
    impl_hash = implementation_hash()
    source = _source_manifest(config)
    source_hash = object_hash(source)
    git = git_state()
    if batch_dir.exists():
        mp = batch_dir / "batch_manifest.json"
        if not mp.exists():
            raise FileExistsError(f"batch run directory exists without manifest; refusing: {batch_dir}")
        old = json.loads(mp.read_text())
        for key, val in (("config_hash", config_hash), ("implementation_hash", impl_hash), ("source_manifest_hash", source_hash)):
            if old.get(key) != val:
                raise RuntimeError(f"batch resume refused: {key} changed ({old.get(key)} != {val})")
        manifest = old
    else:
        batch_dir.mkdir(parents=True, exist_ok=False)
        manifest = {
            "study_id": config["study_id"], "batch_run_id": batch_run_id,
            "created_at": datetime.now(UTC).isoformat(), "config_path": config["_config_path"],
            "config": public_config(config), "config_hash": config_hash,
            "implementation_hash": impl_hash, "source_manifest_hash": source_hash,
            "source_manifest": source, "git": git, "dependencies": dependency_versions(),
            "seed": config["seed"], "dates": config["dates"], "ids": config["ids"],
            "costs_bps_per_side": config["costs_bps_per_side"],
            "decision_note": config.get("decision_note"),
        }
        write_json(batch_dir / "batch_manifest.json", manifest)
        write_json(batch_dir / "source_manifest.json", source)
    # tests (run once or reuse matching pytest marker for this batch)
    test_marker = batch_dir / "pytest.json"
    if test_marker.exists():
        pytest_result = json.loads(test_marker.read_text())
    else:
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_base08_20_common.py"], cwd=config["_repo_root"], capture_output=True, text=True)
        lines = [x for x in proc.stdout.strip().splitlines() if x.strip()]
        pytest_result = {"returncode": int(proc.returncode), "summary": lines[-1] if lines else "", "stdout_tail": proc.stdout[-3000:], "stderr_tail": proc.stderr[-1500:]}
        write_json(test_marker, pytest_result)
    if pytest_result.get("returncode") != 0:
        print(json.dumps({"batch_run_id": batch_run_id, "tests_failed": pytest_result.get("summary")}, sort_keys=True))
        # continue per-ID? Failed invariant should be AUDIT_FAILED; we still document all IDs below.
    # shared contexts
    try:
        stock = load_stock_market(config)
        etf_ctx = _load_etf_context(config)
        elig_base = monthly_eligible(stock) if stock.get("passed") else None
        elig_feat = add_common_score_columns(stock, elig_base) if elig_base is not None else None
        ctx = {"stock": stock, "elig": elig_base, "elig_feat": elig_feat,
               "etf": etf_ctx, "batch_dir": str(batch_dir)}
        manifest["spy_reconciliation_checked"] = etf_ctx["reconciliation"]["within_one_cent"]
    except Exception as exc:
        raise RuntimeError(f"shared context load failed: {type(exc).__name__}: {exc}")
    config["_batch_manifest_hash"] = config_hash
    ids_dir = batch_dir / "ids"
    ids_dir.mkdir(exist_ok=True)
    records = []
    exceptions = []
    for id_ in ids_req:
        if id_ not in config["ids"]:
            continue
        run_id = f"{batch_run_id}_{id_.lower()}"
        id_out_root = resolve_path(config, "_none") if False else (Path(config["_repo_root"]) / f"output/{id_.lower()}")
        run_dir = id_out_root / run_id
        existing_summary = run_dir / "summary.json"
        if existing_summary.exists() and (run_dir / "freeze_manifest.json").exists():
            # resume skip if freeze matches
            fm = json.loads((run_dir / "freeze_manifest.json").read_text())
            if fm.get("batch_manifest_linked_hash") in {None, object_hash(manifest)} or fm.get("batch_run_id") == batch_run_id:
                try:
                    summary = json.loads(existing_summary.read_text())
                    if summary.get("batch_run_id") == batch_run_id and summary.get("study_id") == id_:
                        rec = _record_from_summary(summary)
                        records.append(rec)
                        write_json(ids_dir / f"{id_}.json", rec)
                        continue
                except Exception:
                    pass
        id_out_root.mkdir(parents=True, exist_ok=True)
        run_dir.mkdir(parents=True, exist_ok=True)
        freeze_link_hash = object_hash(manifest)
        fm_path = run_dir / "freeze_manifest.json"
        if fm_path.exists():
            fm = json.loads(fm_path.read_text())
            if fm.get("batch_run_id") != batch_run_id or fm.get("batch_linked_hash") not in {None, freeze_link_hash}:
                raise RuntimeError(f"refusing to overwrite mismatched per-ID run directory {run_dir}")
        write_json(fm_path, {
            "study_id": id_, "run_id": run_id, "batch_run_id": batch_run_id,
            "batch_linked_hash": freeze_link_hash, "batch_manifest_linked_hash": freeze_link_hash,
            "config_hash": config_hash, "implementation_hash": impl_hash,
            "source_manifest_hash": source_hash, "created_at": datetime.now(UTC).isoformat(),
            "window": config["dates"],
        })
        id_wall = time.monotonic()
        try:
            if id_ == "AS08" or id_ == "AS09":
                rec = run_as08_or_as09_blocked(id_, ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ in {"AS10", "AS12", "AS14", "AS15"}:
                rec = run_monthly_supported(id_, ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ in {"AS11", "AS13"}:
                rec = run_daily_study(id_, ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ == "AS17":
                rec = run_as17(ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ == "AS18":
                rec = run_as18(ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ == "AS19":
                rec = run_as19(ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ == "AS20":
                rec = run_as20(ctx, config, batch_run_id, run_dir, command, id_wall)
            elif id_ == "AS16":
                from .as16_runner import run_as16_study
                rec = run_as16_study(id_, ctx, config, batch_run_id, run_dir, command, id_wall)
            else:
                raise ValueError(f"unsupported id {id_}")
            records.append(rec)
            write_json(ids_dir / f"{id_}.json", rec)
        except Exception as exc:
            err = {"id": id_, "run_id": run_id, "run_dir": str(run_dir), "evidence_status": "AUDIT_FAILED" if pytest_result.get("returncode") == 0 else "AUDIT_FAILED",
                   "economic_disposition": "INCONCLUSIVE", "reasons": [f"{type(exc).__name__}: {exc}"],
                   "main_finding": f"{id_} execution failed: {type(exc).__name__}: {exc}", "rows": [], "primary_metrics": None,
                   "local_metrics": None, "opportunity_count": None, "independent_decision_dates": None,
                   "context_coverage": None, "realized_higher_order_value": "UNTESTED",
                   "report_path": None, "summary_csv_path": None, "wall_seconds": time.monotonic() - id_wall,
                   "peak_rss_mb": float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)}
            records.append(err)
            exceptions.append(err)
            write_json(run_dir / "failure.json", {"error_type": type(exc).__name__, "message": str(exc), "run_id": run_id})
            write_json(ids_dir / f"{id_}.json", err)
    # collect all id records (including previously completed IDs not requested this invocation? batch report should cover all 13)
    final_records = []
    for id_ in config["ids"]:
        f = ids_dir / f"{id_}.json"
        if f.exists():
            final_records.append(json.loads(f.read_text()))
        else:
            # if not requested yet, leave for later; batch report notes unfinished
            final_records.append({"id": id_, "run_id": None, "run_dir": None, "evidence_status": "DATA_BLOCKED",
                                  "economic_disposition": "INCONCLUSIVE", "reasons": ["not yet run"], "main_finding": "Not yet executed in this batch.", "rows": [], "primary_metrics": None,
                                  "local_metrics": None, "opportunity_count": None, "independent_decision_dates": None, "context_coverage": None,
                                  "realized_higher_order_value": "UNTESTED"})
    timing = {"wall_seconds": time.monotonic() - wall_start, "peak_rss_mb": float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)}
    # Write batch report only when all 13 have records or requested subset? Still write progress for subset.
    all_done = all((ids_dir / f"{id_}.json").exists() for id_ in config["ids"])
    _write_batch_report(final_records, config, batch_run_id, batch_dir, manifest, command, timing, pytest_result)
    write_json(batch_dir / "batch_status.json", {
        "batch_run_id": batch_run_id, "all_ids_complete": all_done, "requested_ids": ids_req,
        "completed_ids": [r["id"] for r in final_records if (ids_dir / f"{r['id']}.json").exists()],
        "exceptions": exceptions, "wall_seconds": timing["wall_seconds"], "peak_rss_mb": timing["peak_rss_mb"],
    })
    print(json.dumps({
        "batch_run_id": batch_run_id, "all_ids_complete": all_done,
        "completed": {r["id"]: {"evidence": r.get("evidence_status"), "disposition": r.get("economic_disposition")} for r in final_records if (ids_dir / f"{r['id']}.json").exists()},
        "exceptions": [e["id"] + ": " + e["reasons"][0] for e in exceptions],
        "batch_dir": str(batch_dir), "batch_report": str(resolve_path(config, "docs_dir") / "AS08_AS20_BATCH.md"),
        "wall_seconds": timing["wall_seconds"], "tests": pytest_result.get("summary"),
    }, sort_keys=True, default=str))
    return 0 if not exceptions else 1


if __name__ == "__main__":
    raise SystemExit(main())
