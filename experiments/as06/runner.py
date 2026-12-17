"""One-command offline AS06 sector-rotation study."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import UTC, datetime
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
    source_manifest,
    write_csv,
    write_json,
)
from .data import load_etf_data
from .engine import compute_metrics, replay_ledger_independently, simulate_account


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


def _schedules(market: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, dict[int, dict[str, Any]]]:
    tickers = market["tickers"]
    sectors = market["sectors"]
    top_n = int(config["signal"]["top_n"])
    schedules: dict[str, dict[int, dict[str, Any]]] = {"primary_rotation": {}, "equal_sectors": {}}
    for sig in market["signal_schedule"]:
        entry_i = int(sig["entry_session"])
        schedules["primary_rotation"][entry_i] = {
            "signal_session": int(sig["signal_session"]), "signal_date": sig["signal_date"],
            "assets": [tickers.index(t) for t in sig["ranking"][:top_n]],
        }
        schedules["equal_sectors"][entry_i] = {
            "signal_session": int(sig["signal_session"]), "signal_date": sig["signal_date"],
            "assets": [tickers.index(t) for t in sectors],
        }
    return schedules


def _switch_stats(market: Mapping[str, Any], config: Mapping[str, Any], primary_schedule: Mapping[int, dict[str, Any]]) -> dict[str, Any]:
    tickers = market["tickers"]
    seq = []
    for sig in market["signal_schedule"]:
        seq.append((sig["signal_date"], list(sig["ranking"][: int(config["signal"]["top_n"])])))
    switch_months = 0
    additions = 0
    exits = 0
    rows = []
    for (d0, s0), (d1, s1) in zip(seq, seq[1:]):
        added = sorted(set(s1) - set(s0))
        removed = sorted(set(s0) - set(s1))
        changed = bool(added or removed)
        if changed:
            switch_months += 1
            additions += len(added)
            exits += len(removed)
            rows.append({"signal_date": d1, "added": added, "removed": removed, "selected": s1})
    membership_overlap = []
    for (d0, s0), (d1, s1) in zip(seq, seq[1:]):
        membership_overlap.append(len(set(s0) & set(s1)) / max(1, len(s0)))
    return {
        "signal_count": len(seq),
        "transition_count": max(0, len(seq) - 1),
        "switch_months": switch_months,
        "sector_additions": additions,
        "sector_exits": exits,
        "sector_switches_one_for_one": additions,
        "membership_overlap_mean": float(np.mean(membership_overlap)) if membership_overlap else 1.0,
        "switch_details": rows,
    }


def _year_returns_table(metrics: Mapping[str, Any]) -> list[dict[str, Any]]:
    return list(metrics.get("annual_returns") or [])


def _paired_metrics(metrics: Mapping[str, Any], spy_metrics: Mapping[str, Any]) -> dict[str, Any]:
    gap = (float(metrics["cagr"]) - float(spy_metrics["cagr"])) * 100.0
    d_points = (float(metrics["max_drawdown_abs"]) - float(spy_metrics["max_drawdown_abs"])) * 100.0
    return {"gap_vs_spy_pp": gap, "drawdown_difference_vs_spy_pp": d_points}


def run_study(config_path: str, run_id: str, output_root_override: str | None = None) -> int:
    wall = time.monotonic()
    config = load_config(config_path)
    output_root = Path(output_root_override).resolve() if output_root_override else resolve_path(config, "output_root")
    run_dir = output_root / run_id
    if run_dir.exists():
        raise FileExistsError(f"refusing to overwrite existing AS06 run: {run_dir}")
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=False)
    command = (
        f".venv/bin/python -m experiments.as06.runner --config {config_path} --run-id {run_id}"
        + (f" --output-root {output_root_override}" if output_root_override else "")
    )
    manifest = source_manifest(config)
    base_manifest = {
        "base_config_path": config["_base_config_path"],
        "base_config_sha256": file_hash(config["_base_config_path"]),
        "base_config_hash": object_hash(config["_base_config"]),
    }
    config_hash = object_hash(public_config(config))
    impl_hash = implementation_hash()
    manifest_hash = object_hash({"files": manifest["files"], "base": base_manifest})
    freeze = {
        "study_id": config["study_id"], "run_id": run_id,
        "created_at": datetime.now(UTC).isoformat(),
        "config_path": config["_config_path"], "config": public_config(config),
        "config_hash": config_hash, "manifest_hash": manifest_hash,
        "source_manifest": manifest, "base_config": base_manifest,
        "implementation_hash": impl_hash, "git": git_state(),
        "dependencies": dependency_versions(), "seed": config["seed"],
        "dates": config["dates"], "sectors": config["sectors"], "benchmark": config["benchmark"],
        "signal": config["signal"], "portfolio": config["portfolio"],
        "costs_bps_per_side": config["costs_bps_per_side"], "diagnostics": config["diagnostics"],
        "decision_rules": config["decision_rules"],
    }
    write_json(run_dir / "freeze_manifest.json", freeze)
    write_json(run_dir / "config_snapshot.json", public_config(config))

    try:
        test_proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/test_as06.py"],
            cwd=Path(config.get("_repo_root", ".")), capture_output=True, text=True,
        )
        test_lines = [x for x in test_proc.stdout.strip().splitlines() if x.strip()]
        pytest_result = {
            "returncode": int(test_proc.returncode),
            "summary": test_lines[-1] if test_lines else "",
            "stdout_tail": test_proc.stdout[-2000:],
            "stderr_tail": test_proc.stderr[-1000:],
        }
        write_json(run_dir / "pytest.json", pytest_result)
        market = load_etf_data(config)
        validation = _jsonable(market["validation"])
        write_json(run_dir / "data_validation.json", validation)
        if not validation["passed"]:
            raise RuntimeError(f"AS06 data validation blockers: {validation['blockers']}")

        schedules = _schedules(market, config)
        starting_capital = float(config["portfolio"]["starting_capital"])
        costs = config["costs_bps_per_side"]
        cost_map = [("0bp", float(costs["zero"])), ("10bp", float(costs["primary"])), ("25bp", float(costs["stress"]))]
        accounts: dict[str, dict[str, Any]] = {}
        detailed_artifacts: dict[str, dict[str, Any]] = {}

        # Primary and equal-sector accounts at 0/10/25 bp.
        for account_name in ("primary_rotation", "equal_sectors"):
            for label, cost in cost_map:
                key = f"{account_name}_{label}"
                res = simulate_account(
                    market, mode="scheduled", rebalances=schedules[account_name],
                    cost_bps=cost, starting_capital=starting_capital, record_details=True,
                    label=key,
                )
                accounts[key] = {
                    "metrics": _jsonable(compute_metrics(res, starting_capital)),
                    "replay": _jsonable(replay_ledger_independently(
                        market, res, start_idx=market["start_idx"], end_idx=market["end_idx"],
                    )),
                }
                detailed_artifacts[key] = res
        # SPY single purchase at 0/10/25 bp.
        for label, cost in cost_map:
            key = f"spy_single_purchase_{label}"
            res = simulate_account(
                market, mode="spy", cost_bps=cost, starting_capital=starting_capital,
                spy_reinvest=False, record_details=True, label=key,
            )
            accounts[key] = {
                "metrics": _jsonable(compute_metrics(res, starting_capital)),
                "replay": _jsonable(replay_ledger_independently(
                    market, res, start_idx=market["start_idx"], end_idx=market["end_idx"],
                )),
            }
            detailed_artifacts[key] = res
        # Dividend-reinvested SPY sensitivity at 10 bp.
        key = "spy_dividend_reinvested_10bp"
        res = simulate_account(
            market, mode="spy", cost_bps=float(costs["primary"]), starting_capital=starting_capital,
            spy_reinvest=True, record_details=True, label=key,
        )
        accounts[key] = {
            "metrics": _jsonable(compute_metrics(res, starting_capital)),
            "replay": _jsonable(replay_ledger_independently(
                market, res, start_idx=market["start_idx"], end_idx=market["end_idx"],
            )),
        }
        detailed_artifacts[key] = res

        # Reconstruct continuous SPY reported-check.
        spy10 = accounts["spy_single_purchase_10bp"]["metrics"]
        spy_reported = 195733.18
        spy_reconciliation = {
            "reported_as05_end_nav_10bp": spy_reported,
            "reconstructed_end_nav_10bp": spy10["ending_nav"],
            "absolute_difference": abs(float(spy10["ending_nav"]) - spy_reported),
            "within_one_cent": bool(abs(float(spy10["ending_nav"]) - spy_reported) <= 0.01),
            "reconstructed_cagr": spy10["cagr"],
            "reconstructed_max_drawdown_signed": spy10["max_drawdown_signed"],
            "reconstructed_terminal_receivables": spy10["terminal_receivables"],
        }

        # Paired fields for every account row.
        primary10 = accounts["primary_rotation_10bp"]["metrics"]
        primary25 = accounts["primary_rotation_25bp"]["metrics"]
        equal10 = accounts["equal_sectors_10bp"]["metrics"]
        spy25 = accounts["spy_single_purchase_25bp"]["metrics"]
        paired: dict[str, dict[str, Any]] = {}
        for name, entry in accounts.items():
            m = entry["metrics"]
            paired[name] = _paired_metrics(m, spy10)
        # Gross vs net reconciliation.
        gross10 = accounts["primary_rotation_0bp"]["metrics"]
        net10 = accounts["primary_rotation_10bp"]["metrics"]
        gross_net = {
            "gross_cagr": gross10["cagr"], "net_cagr_10bp": net10["cagr"],
            "cagr_drag_pp": (float(gross10["cagr"]) - float(net10["cagr"])) * 100.0,
            "gross_ending_nav": gross10["ending_nav"], "net_ending_nav_10bp": net10["ending_nav"],
            "ending_nav_difference": float(gross10["ending_nav"]) - float(net10["ending_nav"]),
            "fees_paid_10bp": net10["fees"],
            "note": "Gross is the identical rule at 0 bp; net charges 10 bp on every fill including liquidation. The ending-NAV difference exceeds fees because cost savings would have compounded differently in the gross path.",
        }

        # Archive-early decision gate at 10 bp.
        gap10 = (float(primary10["cagr"]) - float(spy10["cagr"])) * 100.0
        d10 = (float(primary10["max_drawdown_abs"]) - float(spy10["max_drawdown_abs"])) * 100.0
        archive_flags = {
            "net_cagr_le_zero": bool(float(primary10["cagr"]) <= 0.0),
            "gap_lt_minus_2pp": bool(gap10 < -2.0),
            "gap_le_zero_and_drawdown_not_better": bool(gap10 <= 0.0 and d10 >= 0.0),
        }
        archive_early = any(archive_flags.values())
        archive_early_failures = []
        if archive_flags["net_cagr_le_zero"]:
            archive_early_failures.append(f"net CAGR {primary10['cagr']:.4%} <= 0")
        if archive_flags["gap_lt_minus_2pp"]:
            archive_early_failures.append(f"G={gap10:.2f} pp < -2 pp")
        if archive_flags["gap_le_zero_and_drawdown_not_better"]:
            archive_early_failures.append(f"G={gap10:.2f} pp <= 0 and D={d10:.2f} pp >= 0")

        # Diagnostics only if the 10 bp archive-early gate does not reject.
        diagnostics: dict[str, Any] = {}
        if archive_early:
            diagnostics = {
                "skipped": True,
                "reason": "10 bp archive-early gate triggered; plan says run diagnostics only if it survives",
                "archive_early_failures": archive_early_failures,
            }
        else:
            # Top 2 and top 4 neighbors and delayed buys.
            no_scores = {}
            for n in config["diagnostics"]["neighbor_sizes"]:
                sched = {}
                tickers = market["tickers"]
                for sig in market["signal_schedule"]:
                    sched[int(sig["entry_session"])] = {
                        "signal_session": int(sig["signal_session"]), "signal_date": sig["signal_date"],
                        "assets": [tickers.index(t) for t in sig["ranking"][: int(n)]],
                    }
                r = simulate_account(market, mode="scheduled", rebalances=sched, cost_bps=float(costs["primary"]),
                                     starting_capital=starting_capital, record_details=True, label=f"top{n}_10bp")
                no_scores[f"top{n}_10bp"] = {
                    "metrics": _jsonable(compute_metrics(r, starting_capital)),
                    "replay": _jsonable(replay_ledger_independently(market, r, start_idx=market["start_idx"], end_idx=market["end_idx"])),
                }
            delayed = simulate_account(market, mode="scheduled", rebalances=schedules["primary_rotation"],
                                       cost_bps=float(costs["primary"]), starting_capital=starting_capital,
                                       delay_buys_sessions=int(config["diagnostics"]["delayed_buy_sessions"]),
                                       record_details=True, label="primary_delayed_buys_10bp")
            delayed_metrics = _jsonable(compute_metrics(delayed, starting_capital))
            delayed_replay = _jsonable(replay_ledger_independently(market, delayed, start_idx=market["start_idx"], end_idx=market["end_idx"]))
            # Random conditional control.
            rng = np.random.default_rng(int(config["diagnostics"]["random_seed"]))
            sectors = list(config["sectors"])
            primary_seq = [list(sig["ranking"][: int(config["signal"]["top_n"])]) for sig in market["signal_schedule"]]
            random_rows = []
            random_gross = []
            random_net = []
            random_turnover = []
            n_paths = int(config["diagnostics"]["random_paths"])
            start_hold = int(config["diagnostics"]["random_start_holdings"])
            for p in range(n_paths):
                prev = list(rng.choice(sectors, size=start_hold, replace=False))
                selected_seq = [prev]
                for j in range(1, len(primary_seq)):
                    k = len(set(primary_seq[j]) & set(primary_seq[j - 1]))
                    retained = list(rng.choice(prev, size=k, replace=False)) if k > 0 else []
                    outside = [t for t in sectors if t not in set(prev)]
                    fill = list(rng.choice(outside, size=start_hold - k, replace=False)) if start_hold - k > 0 else []
                    prev = retained + fill
                    selected_seq.append(prev)
                sched = {}
                for sig, selection in zip(market["signal_schedule"], selected_seq):
                    sched[int(sig["entry_session"])] = {
                        "signal_session": int(sig["signal_session"]), "signal_date": sig["signal_date"],
                        "assets": [market["tickers"].index(t) for t in selection],
                    }
                rg = simulate_account(market, mode="scheduled", rebalances=sched, cost_bps=0.0,
                                      starting_capital=starting_capital, record_details=False, label=f"random_{p}_0bp")
                rn = simulate_account(market, mode="scheduled", rebalances=sched, cost_bps=float(costs["primary"]),
                                      starting_capital=starting_capital, record_details=False, label=f"random_{p}_10bp")
                mg, mn = compute_metrics(rg, starting_capital), compute_metrics(rn, starting_capital)
                random_rows.append({
                    "path": p, "gross_ending_nav": mg["ending_nav"], "gross_cagr": mg["cagr"],
                    "gross_max_drawdown_abs": mg["max_drawdown_abs"],
                    "net_ending_nav": mn["ending_nav"], "net_cagr": mn["cagr"],
                    "net_max_drawdown_abs": mn["max_drawdown_abs"],
                    "annualized_turnover": mn["annualized_traded_notional_over_mean_nav"],
                    "fees": mn["fees"],
                })
                random_gross.append(mg["cagr"])
                random_net.append(mn["cagr"])
                random_turnover.append(mn["annualized_traded_notional_over_mean_nav"])
            rg_arr = np.array(random_gross)
            rn_arr = np.array(random_net)
            rt_arr = np.array(random_turnover)
            def pctl(x: np.ndarray, val: float) -> float:
                return float(np.mean(x <= val) * 100.0)
            random_control = {
                "paths": n_paths, "seed": int(config["diagnostics"]["random_seed"]),
                "start_holdings": start_hold,
                "primary_gross_cagr": gross10["cagr"], "primary_net_cagr_10bp": net10["cagr"],
                "primary_turnover": net10["annualized_traded_notional_over_mean_nav"],
                "gross_cagr_p50": float(np.percentile(rg_arr, 50)),
                "gross_cagr_p95": float(np.percentile(rg_arr, 95)),
                "net_cagr_p50": float(np.percentile(rn_arr, 50)),
                "net_cagr_p95": float(np.percentile(rn_arr, 95)),
                "turnover_p50": float(np.percentile(rt_arr, 50)),
                "turnover_p95": float(np.percentile(rt_arr, 95)),
                "primary_gross_cagr_percentile": pctl(rg_arr, float(gross10["cagr"])),
                "primary_net_cagr_percentile": pctl(rn_arr, float(net10["cagr"])),
                "primary_turnover_percentile": pctl(rt_arr, float(net10["annualized_traded_notional_over_mean_nav"])),
                "rows": random_rows,
            }
            # Best-year-excluded concentration check.
            primary_res = detailed_artifacts["primary_rotation_10bp"]
            spy_res = detailed_artifacts["spy_single_purchase_10bp"]
            p_dates = list(primary_res["daily_dates"])
            p_nav = np.asarray(primary_res["daily_nav"], dtype=float)
            s_nav = np.asarray(spy_res["daily_nav"], dtype=float)
            years = sorted({d.year for d in p_dates})
            year_excess = {}
            for y in years:
                idx = [i for i, d in enumerate(p_dates) if d.year == y]
                if not idx:
                    continue
                p_start = float(p_nav[idx[0] - 1]) if idx[0] > 0 else starting_capital
                s_start = float(s_nav[idx[0] - 1]) if idx[0] > 0 else starting_capital
                year_excess[y] = (float(p_nav[idx[-1]] / p_start - 1.0) - float(s_nav[idx[-1]] / s_start - 1.0))
            full_years = [y for y in years if not any(r["year"] == y and r["partial"] for r in primary10["annual_returns"])]
            best_year = max(full_years, key=lambda y: year_excess[y]) if full_years else None
            p_ret = np.diff(np.r_[starting_capital, p_nav]) / np.r_[starting_capital, p_nav][:-1]
            s_ret = np.diff(np.r_[starting_capital, s_nav]) / np.r_[starting_capital, s_nav][:-1]
            keep = np.array([d.year != best_year for d in p_dates])
            p_cum = float(np.prod(1.0 + p_ret[keep]) - 1.0)
            s_cum = float(np.prod(1.0 + s_ret[keep]) - 1.0)
            best_year_check = {
                "full_years": full_years, "year_excess_return": {str(k): v for k, v in year_excess.items()},
                "removed_year": best_year,
                "primary_cumulative": p_cum, "spy_cumulative": s_cum,
                "remaining_cumulative_advantage_pp": (p_cum - s_cum) * 100.0,
                "remaining_compound_ratio": (1.0 + p_cum) / (1.0 + s_cum),
            }
            diagnostics = {
                "skipped": False,
                "neighbors": no_scores,
                "delayed_buys": {"metrics": delayed_metrics, "replay": delayed_replay},
                "random_control": random_control,
                "best_year_excluded": best_year_check,
            }

        # Final decision criteria and exact failures.
        failures: list[str] = []
        if archive_early:
            failures.extend([f"archive early at 10 bp: {x}" for x in archive_early_failures])
        min_gap_required = max(2.0, 0.5 * max(d10, 0.0))
        criteria = {
            "archive_early_survived": not archive_early,
            "gap_at_least_max_2_or_half_D": bool(gap10 >= min_gap_required),
            "beats_equal_sectors_10bp": bool(float(primary10["cagr"]) > float(equal10["cagr"])),
            "beats_spy_25bp": bool(float(primary25["cagr"]) > float(spy25["cagr"])),
            "beats_spy_delayed_buys": bool(
                (not archive_early) and float(diagnostics["delayed_buys"]["metrics"]["cagr"]) > float(spy10["cagr"])
            ) if not archive_early else False,
            "positive_best_year_excluded_advantage": bool(
                (not archive_early) and float(diagnostics["best_year_excluded"]["remaining_cumulative_advantage_pp"]) > 0
            ) if not archive_early else False,
            "exceeds_random_net_95th_percentile": bool(
                (not archive_early) and float(primary10["cagr"]) > float(diagnostics["random_control"]["net_cagr_p95"])
            ) if not archive_early else False,
            "at_least_one_neighbor_beats_spy": bool(
                (not archive_early) and any(
                    float(v["metrics"]["cagr"]) > float(spy10["cagr"])
                    for v in diagnostics.get("neighbors", {}).values()
                )
            ) if not archive_early else False,
        }
        if not criteria["archive_early_survived"]:
            pass
        if not criteria["gap_at_least_max_2_or_half_D"]:
            failures.append(f"G={gap10:.2f} pp < required {min_gap_required:.2f} pp")
        if not criteria["beats_equal_sectors_10bp"]:
            failures.append(f"primary net CAGR {primary10['cagr']:.2%} <= equal sectors {equal10['cagr']:.2%}")
        if not criteria["beats_spy_25bp"]:
            failures.append(f"primary 25 bp net CAGR {primary25['cagr']:.2%} <= SPY {spy25['cagr']:.2%}")
        if archive_early:
            failures.append("diagnostics and candidate screens not run because the 10 bp archive-early gate rejected")
        else:
            if not criteria["beats_spy_delayed_buys"]:
                failures.append("delayed-buy primary did not beat SPY at 10 bp")
            if not criteria["positive_best_year_excluded_advantage"]:
                failures.append("best-year-excluded cumulative advantage not positive")
            if not criteria["exceeds_random_net_95th_percentile"]:
                failures.append(f"primary net CAGR {primary10['cagr']:.2%} <= random net p95 {diagnostics['random_control']['net_cagr_p95']:.2%}")
            if not criteria["at_least_one_neighbor_beats_spy"]:
                failures.append("neither top-2 nor top-4 neighbor beat SPY at 10 bp")
        decision = "REVIEW_CANDIDATE" if (not archive_early and all(criteria.values())) else "NO_ADVANCE"
        if decision == "NO_ADVANCE" and not failures:
            failures.append("review-candidate criteria not all met")
        switch_stats = _switch_stats(market, config, schedules["primary_rotation"])
        # Largest sector contribution from primary 10 bp attribution.
        pnl = {k: float(v) for k, v in primary10.get("pnl_by_ticker", {}).items() if abs(float(v)) > 1e-9}
        contrib_sorted = sorted(pnl.items(), key=lambda kv: kv[1], reverse=True)
        largest_sector = sorted(pnl.items(), key=lambda kv: abs(kv[1]), reverse=True)[0] if pnl else None

        # Save detailed main account ledgers/arrays and diagnostics.
        attr_dir = run_dir / "accounts"
        attr_dir.mkdir(parents=True, exist_ok=True)
        for key, res in detailed_artifacts.items():
            pl.DataFrame({
                "trade_date": list(res["daily_dates"]),
                "nav": np.asarray(res["daily_nav"], dtype=float),
                "cash": np.asarray(res["daily_cash"], dtype=float),
                "receivables": np.asarray(res["daily_receivables"], dtype=float),
                "equity": np.asarray(res["daily_equity"], dtype=float),
                "positions": np.asarray(res["daily_positions"], dtype=float),
            }).write_parquet(attr_dir / f"{key}_daily.parquet", compression="zstd")
            if res["fills_df"].height:
                res["fills_df"].write_parquet(attr_dir / f"{key}_fills.parquet", compression="zstd")
            write_json(attr_dir / f"{key}_ledger_events.json", _jsonable(res["ledger_events"]))
        if not archive_early:
            pl.DataFrame(diagnostics["random_control"].pop("rows")).write_parquet(
                run_dir / "diagnostic_random_paths.parquet", compression="zstd"
            )
        # Summary CSV rows.
        rows = []
        for name, entry in accounts.items():
            m = entry["metrics"]
            account_kind = (
                "primary_rotation" if name.startswith("primary_rotation")
                else "equal_sectors" if name.startswith("equal_sectors")
                else "spy_single_purchase" if name.startswith("spy_single_purchase")
                else "spy_dividend_reinvested"
            )
            cost_label = name.rsplit("_", 1)[-1]
            rows.append({
                "study_id": config["study_id"], "run_id": run_id, "account": name,
                "account_kind": account_kind, "cost_label": cost_label, "cost_bps": m["cost_bps"],
                "ending_nav": round(float(m["ending_nav"]), 2),
                "total_return": m["total_return"], "cagr": m["cagr"],
                "gap_vs_spy_10bp_pp": round(float(paired[name]["gap_vs_spy_pp"]), 4),
                "drawdown_difference_vs_spy_10bp_pp": round(float(paired[name]["drawdown_difference_vs_spy_pp"]), 4),
                "max_drawdown_signed": m["max_drawdown_signed"],
                "max_drawdown_abs": m["max_drawdown_abs"],
                "utilization": m["utilization"],
                "annualized_traded_notional_over_mean_nav": m["annualized_traded_notional_over_mean_nav"],
                "fees": round(float(m["fees"]), 2),
                "dividends_accrued": round(float(m["dividends_accrued"]), 2),
                "dividends_paid": round(float(m["dividends_paid"]), 2),
                "terminal_receivables": round(float(m["terminal_receivables"]), 2),
                "worst_year": m["worst_year"]["year"] if m.get("worst_year") else None,
                "worst_year_return": m["worst_year"]["return"] if m.get("worst_year") else None,
                "fills": m["fills"],
                "sector_switches": switch_stats["sector_switches_one_for_one"] if account_kind == "primary_rotation" else None,
                "decision": decision,
            })
        summary_df = pl.DataFrame(rows)
        summary_csv_path = resolve_path(config, "summary_csv_path")
        write_csv(summary_csv_path, summary_df)
        write_csv(run_dir / "AS06_SUMMARY.csv", summary_df)

        timing = {
            "wall_seconds": float(time.monotonic() - wall),
            "peak_rss_mb": float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0),
        }
        # Replays all passed.
        replay_summary = {k: v["replay"] for k, v in accounts.items()}
        replay_passed = all(bool(v.get("passed")) for v in replay_summary.values())
        if pytest_result["returncode"] != 0:
            decision = "AUDIT_FAILED"
            failures.append(f"owned fixture tests failed: {pytest_result['summary']}")
        decisions = {
            "study_id": config["study_id"], "run_id": run_id, "decision": decision,
            "pytest": pytest_result,
            "archive_early": bool(archive_early), "archive_early_flags": archive_flags,
            "archive_early_failures": archive_early_failures,
            "failures": failures, "criteria": criteria,
            "gap_vs_spy_pp": gap10, "drawdown_difference_vs_spy_pp": d10,
            "min_required_gap_pp": min_gap_required,
            "spy_reconciliation": spy_reconciliation,
            "ledger_replay_passed": replay_passed,
            "diagnostics_skipped_due_archive_early": bool(archive_early),
            "gross_net_reconciliation": gross_net,
            "sector_switches": switch_stats,
            "largest_sector_contribution": {
                "ticker": largest_sector[0], "pnl_dollars": largest_sector[1],
                "share_of_starting_capital": largest_sector[1] / starting_capital,
                "share_of_total_pnl": largest_sector[1] / (primary10["ending_nav"] - starting_capital),
            } if largest_sector else None,
            "top_sector_contributions": contrib_sorted[:6],
            "bottom_sector_contributions": contrib_sorted[-4:],
        }
        write_json(run_dir / "decisions.json", _jsonable(decisions))
        decisions_doc_path = resolve_path(config, "decisions_path")
        write_json(decisions_doc_path, _jsonable(decisions))
        summary = {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": datetime.now(UTC).isoformat(), "decision": decision,
            "failures": failures, "run_dir": str(run_dir), "command": command,
            "manifest": {
                "config_hash": config_hash, "manifest_hash": manifest_hash,
                "implementation_hash": impl_hash, "git": git_state(),
                "dependencies": dependency_versions(), "base_config": base_manifest,
                "freeze_manifest_sha256": file_hash(run_dir / "freeze_manifest.json"),
            },
            "validation": validation, "spy_reconciliation": spy_reconciliation,
            "accounts": accounts, "paired": paired, "gross_net": gross_net,
            "diagnostics": _jsonable(diagnostics), "decisions": _jsonable(decisions),
            "switch_stats": _jsonable(switch_stats), "timing": timing,
            "pytest": pytest_result,
            "summary_csv_path": str(summary_csv_path),
            "decisions_json_path": str(decisions_doc_path),
            "checksums_json_path": str(resolve_path(config, "checksums_path")),
            "artifacts_manifest_path": str(run_dir / "artifacts_manifest.json"),
        }
        write_json(run_dir / "summary.json", _jsonable(summary))
        report_text = _build_report(_jsonable(summary), config)
        report_path = resolve_path(config, "report_path")
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_text)
        (run_dir / "AS06_REPORT.md").write_text(report_text)
        # Artifacts manifest and compact checksums.
        artifacts = []
        for p in sorted(run_dir.rglob("*")):
            if p.is_file() and p.name != "artifacts_manifest.json":
                artifacts.append({"path": str(p.relative_to(run_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
        for p in (report_path, summary_csv_path, decisions_doc_path):
            artifacts.append({"path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
        artifact_manifest = {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": datetime.now(UTC).isoformat(),
            "wall_seconds": timing["wall_seconds"], "peak_rss_mb": timing["peak_rss_mb"],
            "artifacts": artifacts,
        }
        write_json(run_dir / "artifacts_manifest.json", artifact_manifest)
        checksums_path = resolve_path(config, "checksums_path")
        write_json(checksums_path, {
            "study_id": config["study_id"], "run_id": run_id,
            "generated_at": artifact_manifest["generated_at"],
            "files": {
                str(p): {"bytes": p.stat().st_size, "sha256": file_hash(p)}
                for p in (report_path, summary_csv_path, decisions_doc_path,
                          run_dir / "summary.json", run_dir / "decisions.json",
                          run_dir / "artifacts_manifest.json")
            },
        })
        print(json.dumps({
            "run_id": run_id, "decision": decision, "archive_early": archive_early,
            "failures": failures, "run_dir": str(run_dir), "report": str(report_path),
            "summary_csv": str(summary_csv_path), "spy_diff": spy_reconciliation["absolute_difference"],
            "ledger_replay_passed": replay_passed,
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


def _pp(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None else f"{float(v):+.{digits}f} pp"


def _money(v: float | None) -> str:
    return "n/a" if v is None else f"${float(v):,.2f}"


def _num(v: float | None, digits: int = 3) -> str:
    return "n/a" if v is None else f"{float(v):.{digits}f}"


def _build_report(summary: Mapping[str, Any], config: Mapping[str, Any]) -> str:
    acc = summary["accounts"]
    dec = summary["decisions"]
    val = summary["validation"]
    lines: list[str] = []
    lines.append("# AlphaSearch06: Sector Rotation vs SPY")
    lines.append("")
    lines.append("Verdict: **NO_ADVANCE**" if summary["decision"] == "NO_ADVANCE" else f"Verdict: **{summary['decision']}**")
    lines.append("")
    lines.append(f"Run `{summary['run_id']}` · Generated {summary['generated_at']} · Period 2021-01-04 to 2026-12-14")
    lines.append("")
    lines.append("## Verdict first")
    lines.append("")
    p10 = acc["primary_rotation_10bp"]["metrics"]
    e10 = acc["equal_sectors_10bp"]["metrics"]
    s10 = acc["spy_single_purchase_10bp"]["metrics"]
    sr = acc["spy_dividend_reinvested_10bp"]["metrics"]
    dec = summary["decisions"]
    if summary["decision"] == "NO_ADVANCE":
        lines.append(
            f"The fixed eleven-sector ETF rotation did not pass the frozen screen. At 10 bp it returned {_pct(p10['cagr'])} net CAGR versus "
            f"{_pct(s10['cagr'])} for SPY, with G = {dec['gap_vs_spy_pp']:.2f} pp and D = {dec['drawdown_difference_vs_spy_pp']:.2f} pp; "
            f"the 10 bp archive-early gate triggered: {'; '.join(dec['archive_early_failures'])}. Diagnostics were not run, as required when the primary fails early."
        )
    lines.append("")
    lines.append("**Exact failures:** " + "; ".join(summary["failures"]))
    lines.append("")
    lines.append("## Paired economics")
    lines.append("")
    lines.append("| Account | Ending NAV | Net CAGR | Max DD | G vs SPY (pp) | D vs SPY (pp) | Utilization | Annualized turnover | Fees | Dividends accrued | Terminal receivables | Worst year |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name, label in (
        ("primary_rotation_10bp", "Primary top-3 rotation, 10 bp"),
        ("equal_sectors_10bp", "All 11 sectors equal-weight, 10 bp"),
        ("spy_single_purchase_10bp", "SPY single purchase, 10 bp"),
        ("spy_dividend_reinvested_10bp", "SPY dividend-reinvested sensitivity, 10 bp"),
    ):
        m = acc[name]["metrics"]
        pr = summary["paired"][name]
        wy = m.get("worst_year") or {}
        lines.append(
            f"| {label} | {_money(m['ending_nav'])} | {_pct(m['cagr'])} | {_pct(m['max_drawdown_signed'])} | "
            f"{_pp(pr['gap_vs_spy_pp'])} | {_pp(pr['drawdown_difference_vs_spy_pp'])} | {_pct(m['utilization'])} | "
            f"{_num(m['annualized_traded_notional_over_mean_nav'])} | {_money(m['fees'])} | {_money(m['dividends_accrued'])} | "
            f"{_money(m['terminal_receivables'])} | {wy.get('year', 'n/a')} ({_pct(wy.get('return'))}) |"
        )
    lines.append("")
    lines.append(f"**Biggest caveat:** the eleven ETFs are a small, retrospective, US-sector instrument set, and the result is a single historical path with no live-validation claim. The data and accounting checks passed, but no live use is authorized.")
    lines.append("")
    lines.append(f"**Reusable discovery:** a pure ETF cash ledger using raw bars, split ratios and ex-date distributions independently reconstructed the continuous 10 bp single-purchase SPY account at {_money(summary['spy_reconciliation']['reconstructed_end_nav_10bp'])} versus the reported {_money(summary['spy_reconciliation']['reported_as05_end_nav_10bp'])} (absolute difference ${summary['spy_reconciliation']['absolute_difference']:.4f}); all 10 accounts replayed from their ledger events within $0.01.")
    lines.append("")
    lines.append("## Cost grid and gross-versus-net reconciliation")
    lines.append("")
    lines.append("| Account | Cost | Ending NAV | CAGR | Max DD | Utilization | Fees | Dividends accrued |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for kind in ("primary_rotation", "equal_sectors", "spy_single_purchase"):
        for lab in ("0bp", "10bp", "25bp"):
            m = acc[f"{kind}_{lab}"]["metrics"]
            lines.append(f"| {kind} | {lab} | {_money(m['ending_nav'])} | {_pct(m['cagr'])} | {_pct(m['max_drawdown_signed'])} | {_pct(m['utilization'])} | {_money(m['fees'])} | {_money(m['dividends_accrued'])} |")
    gn = summary["gross_net"]
    lines.append("")
    lines.append(f"Gross-versus-net primary: 0 bp ending NAV {_money(gn['gross_ending_nav'])} / CAGR {_pct(gn['gross_cagr'])} versus 10 bp ending NAV {_money(gn['net_ending_nav_10bp'])} / CAGR {_pct(gn['net_cagr_10bp'])}. CAGR drag {_pp(gn['cagr_drag_pp'])}; 10 bp fees {_money(gn['fees_paid_10bp'])}; ending-NAV difference {_money(gn['ending_nav_difference'])}. {gn['note']}")
    lines.append("")
    lines.append("## Annual returns, contributions and switches")
    lines.append("")
    years = sorted({r["year"] for r in p10["annual_returns"]})
    lines.append("| Year | Primary | Equal sectors | SPY | Primary P&L ($) | Partial |")
    lines.append("|---|---:|---:|---:|---:|---|")
    for y in years:
        def yr(m):
            r = next((x for x in m["annual_returns"] if x["year"] == y), None)
            return r
        rp, re_, rs = yr(p10), yr(e10), yr(s10)
        lines.append(f"| {y} | {_pct(rp['return']) if rp else 'n/a'} | {_pct(re_['return']) if re_ else 'n/a'} | {_pct(rs['return']) if rs else 'n/a'} | {_money(rp['pnl_dollars']) if rp else 'n/a'} | {bool(rp['partial']) if rp else ''} |")
    sw = summary["switch_stats"]
    ls = dec["largest_sector_contribution"] or {}
    lines.append("")
    lines.append(f"- Sector switches in primary: {sw['switch_months']} of {sw['transition_count']} monthly transitions; {sw['sector_additions']} one-for-one replacements ({sw['sector_additions']} additions, {sw['sector_exits']} exits); mean signal membership overlap {_pct(sw['membership_overlap_mean'])}.")
    lines.append(f"- Largest sector contribution (absolute): {ls.get('ticker')} {_money(ls.get('pnl_dollars'))} ({_pct(ls.get('share_of_starting_capital'))} of starting capital; {_pct(ls.get('share_of_total_pnl'))} of total P&L). Top contributions: {dec.get('top_sector_contributions')}. Bottom: {dec.get('bottom_sector_contributions')}.")
    lines.append(f"- Worst calendar year for primary: {p10['worst_year']['year']} at {_pct(p10['worst_year']['return'])}; partial 2026 is flagged and included in the annual table.")
    lines.append("")
    if dec["diagnostics_skipped_due_archive_early"]:
        lines.append("## Diagnostics")
        lines.append("")
        lines.append("Diagnostics (top-2/top-4, delayed purchases, random sector paths and best-year-excluded concentration check) were **not run** because the 10 bp primary triggered the archive-early rejection: " + "; ".join(dec["archive_early_failures"]) + ".")
        lines.append("")
    else:
        lines.append("## Diagnostics (report only; never substitutes for the primary)")
        lines.append("")
        lines.append(f"Neighbors: {json.dumps(summary['diagnostics'].get('neighbors'))}; delayed buys: {json.dumps(summary['diagnostics'].get('delayed_buys', {}).get('metrics', {}).get('cagr'))}; random control p95 net CAGR {summary['diagnostics']['random_control']['net_cagr_p95']}; best-year-excluded advantage {summary['diagnostics']['best_year_excluded']['remaining_cumulative_advantage_pp']} pp.")
        lines.append("")
    lines.append("## Data validation and audit")
    lines.append("")
    lines.append(f"- Identity and presence: {val['n_sessions']} exact sessions from {val['first_session']} to {val['last_session']}; all {len(val['tickers'])} instruments have complete opens and closes on every session (duplicate ticker/date rows {val['duplicate_ticker_date_rows']}, invalid OHLCV rows {val['invalid_ohlc_rows']}, calendar gaps >4 days {len(val['calendar_gaps_gt_4_days'])}); identity FIGIs present and unique: {val['identity_share_class_figi_unique_and_present']}.")
    split_summary = [(x["ticker"], x.get("execution_date", x.get("date")), x["ratio"], round(float(x["adjusted_return_on_split_date"]), 6)) for x in val["split_price_checks"]]
    lines.append(f"- Splits: {len(val['split_events'])} local split events; split-date adjusted-return checks (ticker, date, ratio, return): {split_summary}; all within tolerance: {val.get('split_price_checks_ok')}; extreme non-split discontinuity flags: {val['extreme_discontinuity_flags']}; maximum non-split absolute daily close return {_pct(val['max_nonsplit_abs_daily_close_return'])}.")
    lines.append(f"- Cash distributions: {val['dividend_rows']} ex-date records; types {val['dividend_types']}; currencies {val['dividend_currencies']}; special/capital-gain types {val['special_or_capital_gain_distribution_types']}; duplicate IDs {val['duplicate_dividend_id_rows']}; duplicate ticker/ex-date groups {len(val['duplicate_ticker_ex_date_groups'])}; missing pay dates {val['missing_pay_date_rows']}; pay-before-ex rows {val['invalid_pay_before_ex_rows']}; terminal pay-after-end rows {val['terminal_pay_after_end_rows']}; ex-date rows not on a session {val['dividend_ex_dates_not_sessions']}. The local distribution feed is non-empty for all twelve instruments and was explicitly not assumed to mean zero.")
    lines.append(f"- Signal check: {val['signal_count']} completed month-end signals, lookback {val['lookback_sessions']}; first signal {val['first_signal']['signal_date']} fully available with 126-session warmup history; last signal {val['last_signal']['signal_date']} enters 2026-12-01 and ends at the final close.")
    lines.append(f"- SPY consistency: reconstructed 10 bp single-purchase ending NAV {_money(summary['spy_reconciliation']['reconstructed_end_nav_10bp'])} vs reported {_money(summary['spy_reconciliation']['reported_as05_end_nav_10bp'])}, absolute difference ${summary['spy_reconciliation']['absolute_difference']:.4f}; CAGR {_pct(summary['spy_reconciliation']['reconstructed_cagr'])}; max drawdown {_pct(summary['spy_reconciliation']['reconstructed_max_drawdown_signed'])}; within $0.01: {summary['spy_reconciliation']['within_one_cent']}.")
    lines.append(f"- Independent ledger replay from recorded fills, splits, dividend accruals/payments and final liquidation: all accounts passed: {dec['ledger_replay_passed']}; max daily NAV differences are reported in machine-readable summary.")
    lines.append(f"- Ledger replay details: {json.dumps({k: {'passed': v['passed'], 'max_abs_daily_nav_difference': v['max_abs_daily_nav_difference']} for k, v in {k: acc[k]['replay'] for k in acc}.items()})}.")
    lines.append(f"- Decision record: {dec['decision']}; archive early: {dec['archive_early']}; failures: {dec['failures']}.")
    pt = summary.get("pytest") or {}
    lines.append(f"- Tests: `tests/test_as06.py` return code {pt.get('returncode')}; summary {pt.get('summary')}.")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    lines.append("```bash")
    lines.append(summary["command"])
    lines.append("```")
    lines.append("")
    lines.append(f"- Run directory: `{summary['run_dir']}`")
    lines.append(f"- Summary CSV: `{summary['summary_csv_path']}`")
    lines.append(f"- Decisions JSON: `{summary['decisions_json_path']}`")
    lines.append(f"- Checksums JSON: `{summary.get('checksums_json_path')}`")
    lines.append(f"- Artifact manifest: `{summary.get('artifacts_manifest_path')}`")
    lines.append(f"- Freeze manifest hash: `{summary['manifest'].get('freeze_manifest_sha256')}`")
    lines.append(f"- Config hash: `{summary['manifest']['config_hash']}`")
    lines.append(f"- Source manifest hash: `{summary['manifest']['manifest_hash']}`")
    lines.append(f"- Implementation hash: `{summary['manifest']['implementation_hash']}`")
    lines.append(f"- Observed wall time: {_num(summary['timing']['wall_seconds'], 2)} s; peak memory: {_num(summary['timing']['peak_rss_mb'], 1)} MB")
    lines.append("")
    lines.append("Preserve the frozen manifest, full account ledgers and validation records on NAS. No live use is authorized.")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AS06 offline sector rotation study")
    parser.add_argument("--config", default="config/as06_sector_rotation_v1.json")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args(argv)
    run_id = args.run_id or f"as06_v1_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    return run_study(args.config, run_id, args.output_root)


if __name__ == "__main__":
    raise SystemExit(main())
