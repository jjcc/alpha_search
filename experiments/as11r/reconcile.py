"""AS11R Step 1: reproduce frozen AS11 accounts and reconcile accounting details."""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import jsonable, money, pct, resolve_path


def load_spy_nav(cfg: Mapping[str, Any]) -> tuple[list[date], np.ndarray]:
    p = resolve_path(cfg["paths"]["as05r_run_dir"]) / "attribution" / "spy_10bp_daily.parquet"
    df = pl.read_parquet(p)
    dates = [d if isinstance(d, date) else date.fromisoformat(str(d)[:10]) for d in df["trade_date"].to_list()]
    return dates, df["nav"].to_numpy().astype(float)


def _compare_fills(orig: pl.DataFrame, new: pl.DataFrame) -> dict[str, Any]:
    om = {(int(r["session_index"]), int(r["asset_id"]), str(r["side"]), str(r["reason"])): r for r in orig.to_dicts()}
    nm = {(int(r["session_index"]), int(r["asset_id"]), str(r["side"]), str(r["reason"])): r for r in new.to_dicts()}
    keys = set(om) | set(nm)
    max_q = max_p = max_fee = max_notional = 0.0
    missing = 0
    for k in keys:
        ro, rn = om.get(k), nm.get(k)
        if ro is None or rn is None:
            missing += 1
            continue
        max_q = max(max_q, abs(float(ro["quantity"]) - float(rn["quantity"])))
        max_p = max(max_p, abs(float(ro["price"]) - float(rn["price"])))
        max_fee = max(max_fee, abs(float(ro["fee"]) - float(rn["fee"])))
        max_notional = max(max_notional, abs(float(ro["notional"]) - float(rn["notional"])))
    passed = (orig.height == new.height and missing == 0 and max_q <= 1e-8 and max_p <= 1e-8
              and max_fee <= 1e-5 and max_notional <= 1e-4)
    return {"status": "PASSED" if passed else "FAILED", "original_fills": int(orig.height),
            "fresh_fills": int(new.height), "key_missing": missing,
            "max_abs_diff": {"quantity": max_q, "price": max_p, "fee": max_fee, "notional": max_notional}}


def step1_reproduce(ctx: Mapping[str, Any], cfg: Mapping[str, Any], log: Any,
                    spy_dates: list[date], spy_nav: np.ndarray) -> dict[str, Any]:
    from experiments.base08_20.event_engine import simulate_daily_events
    from experiments.base08_20.metrics import compute_account_metrics
    stock = ctx["stock"]
    fctx = ctx["AS11"]
    start_date = date.fromisoformat(cfg["dates"]["first_entry_open"])
    end_date = date.fromisoformat(cfg["dates"]["end"])
    H = int(cfg["portfolio"]["holding_sessions"]["AS11"])
    cap = float(cfg["portfolio"]["starting_capital"])
    cost = float(cfg["portfolio"]["cost_bps_per_side"])
    results = {}
    checks = []
    targets = {"primary": float(cfg["frozen_reconciliation_targets"]["AS11_primary_10bp_ending_nav"]),
               "control": float(cfg["frozen_reconciliation_targets"]["AS11_unfiltered_control_10bp_ending_nav"])}
    for kind in ("primary", "control"):
        signals = fctx[f"{kind}_map"]
        res = simulate_daily_events(
            stock, signals, holding_sessions=H, cost_bps=cost, starting_capital=cap,
            max_slots=int(cfg["portfolio"]["max_slots"]), slot_weight=float(cfg["portfolio"]["slot_weight"]),
            start_date=start_date, end_date=end_date, record_details=True, label=f"AS11_{kind}_10bp",
        )
        results[kind] = res
        # Align SPY daily nav to result dates.
        spy_map = {str(d): float(v) for d, v in zip(spy_dates, spy_nav)}
        aligned_spy = np.array([spy_map[str(d)] for d in res["daily_dates"]], dtype=float)
        metrics = compute_account_metrics(res, starting_capital=cap, spy_nav=aligned_spy)
        orig_daily = fctx["daily"] if kind == "primary" else fctx["control_daily"]
        orig_dates = [str(d) for d in orig_daily["trade_date"].to_list()]
        new_dates = [str(d) for d in res["daily_dates"]]
        dates_match = orig_dates == new_dates
        max_nav_diff = float(np.max(np.abs(orig_daily["nav"].to_numpy() - res["daily_nav"]))) if dates_match else None
        max_stress_diff = float(np.max(np.abs(orig_daily["nav_stress_zero"].to_numpy() - res["daily_nav_stress_zero"]))) if dates_match else None
        orig_fills = fctx["fills"] if kind == "primary" else fctx["control_fills"]
        fill_cmp = _compare_fills(orig_fills, res["fills_df"])
        orig_log = fctx[f"{kind}_log"]
        saved_status = {str(r["status"]): int(r["len"]) for r in orig_log.group_by("status").len().iter_rows(named=True)}
        fresh_log = res["signal_log_df"]
        fresh_status = {str(r["status"]): int(r["len"]) for r in fresh_log.group_by("status").len().iter_rows(named=True)} if fresh_log.height else {}
        status_match = saved_status == fresh_status
        target = targets[kind]
        target_diff = abs(float(res["ending_nav"]) - target)
        within_cent = target_diff <= 0.01
        # Distinguish filled entries from total buy/sell fills.
        filled_entries = int(res["filled"])
        buys = int(res["buys"]); sells = int(res["sells"]); total_fills = int(res["fills"])
        signals_count = int(res["signals"])
        skipped = {
            "skipped_full": int(res["skipped_full"]), "skipped_held": int(res["skipped_held"]),
            "skipped_missing_open": int(res["skipped_missing_open"]),
            "skipped_insufficient_cash": int(res["skipped_insufficient_cash"]),
            "skipped_exit_past_end": int(res["skipped_exit_past_end"]),
        }
        skipped_total = sum(skipped.values())
        # Unresolved positions and reconciliation.
        cases = res["cases_df"]
        case_rows = cases.to_dicts() if cases.height else []
        ending_unresolved_daily = float(res["daily"][-1]["unresolved_total_value"])
        ending_case_rows = [r for r in case_rows if (not bool(r.get("resumed", False))) and str(r.get("end_date")) == str(end_date)]
        case_value_sum = float(sum(float(r.get("end_value") or 0.0) for r in ending_case_rows))
        daily_metrics = compute_account_metrics(res, starting_capital=cap, spy_nav=aligned_spy)
        ending_unresolved_frac = float(daily_metrics.get("ending_unresolved_fraction_of_nav") or 0.0)
        mean_unresolved_frac = float(daily_metrics.get("mean_unresolved_exposure") or 0.0)
        checks.extend([
            {"name": f"AS11_{kind}_10bp_ending_nav_reconcile", "status": "PASSED" if within_cent else "FAILED",
             "details": f"fresh {money(res['ending_nav'])} vs frozen target {money(target)}; abs diff {target_diff:.6f}",
             "value": float(res["ending_nav"]), "target": target, "abs_difference": target_diff},
            {"name": f"AS11_{kind}_10bp_daily_identity", "status": "PASSED" if dates_match and max_nav_diff is not None and max_nav_diff <= 0.01 and max_stress_diff is not None and max_stress_diff <= 0.01 else "FAILED",
             "details": f"dates_match={dates_match}, max nav diff={max_nav_diff}, max stress diff={max_stress_diff}"},
            {"name": f"AS11_{kind}_10bp_fills_rebuild", "status": fill_cmp["status"],
             "details": f"original={fill_cmp['original_fills']} fresh={fill_cmp['fresh_fills']} missing={fill_cmp['key_missing']} max_diff={fill_cmp['max_abs_diff']}",
             "evidence": fill_cmp},
            {"name": f"AS11_{kind}_signal_status_counts", "status": "PASSED" if status_match else "FAILED",
             "details": f"saved={saved_status} fresh={fresh_status}"},
            {"name": f"AS11_{kind}_fills_entry_vs_buy_sell_identity", "status": "PASSED" if (total_fills == buys + sells and filled_entries == buys) else "FAILED",
             "details": f"filled_entries={filled_entries}, buys={buys}, sells={sells}, total_fills={total_fills}, signals={signals_count}, skipped_total={skipped_total}, sum_signals={filled_entries + skipped_total}"},
            {"name": f"AS11_{kind}_skipped_reasons_reconcile", "status": "PASSED" if (filled_entries + skipped_total == signals_count and {k: saved_status.get(k, 0) for k in skipped} == skipped) else "FAILED",
             "details": f"skipped={skipped}; filled={filled_entries}; total={filled_entries + skipped_total}; signals={signals_count}"},
            {"name": f"AS11_{kind}_unresolved_positions_reconcile", "status": "PASSED" if abs(case_value_sum - ending_unresolved_daily) <= 0.01 else "FAILED",
             "details": f"all_cases={cases.height}, ending_unresolved_cases={len(ending_case_rows)}, case_end_value_sum={case_value_sum:.2f}, daily_ending_unresolved_total={ending_unresolved_daily:.2f}, ending_fraction={pct(ending_unresolved_frac)}, mean_fraction={pct(mean_unresolved_frac)}"},
        ])
        # Add case details and account summary into result metadata.
        res["_metrics"] = metrics
        res["_summary"] = {
            "kind": kind, "ending_nav": float(res["ending_nav"]), "target_ending_nav": target,
            "abs_difference": target_diff, "within_one_cent": bool(within_cent),
            "cagr": float(metrics["cagr"]), "max_drawdown_signed": float(metrics["max_drawdown_signed"]),
            "max_drawdown_abs": float(metrics["max_drawdown_abs"]),
            "ending_nav_stress_zero": float(metrics["ending_nav_stress_zero"]),
            "cagr_stress_zero": float(metrics["cagr_stress_zero"]),
            "signals_logged": signals_count, "filled_entries": filled_entries,
            "buys": buys, "sells": sells, "total_buy_sell_fills": total_fills,
            "skipped_reasons": skipped, "skipped_total": skipped_total,
            "filled_plus_skipped_matches_signals": bool(filled_entries + skipped_total == signals_count),
            "ending_unresolved_total": ending_unresolved_daily,
            "ending_unresolved_fraction_of_nav": ending_unresolved_frac,
            "mean_unresolved_exposure": mean_unresolved_frac,
            "unresolved_1pct_tolerance_passed": bool(ending_unresolved_frac <= 0.01 and mean_unresolved_frac <= 0.01),
            "evidence_status": "DATA_LIMITED" if (ending_unresolved_frac > 0.01 or mean_unresolved_frac > 0.01) else "VERIFIED_REPLAY",
            "cases": jsonable(case_rows), "ending_unresolved_cases": jsonable(ending_case_rows),
            "daily_nav_max_abs_diff": max_nav_diff, "daily_stress_max_abs_diff": max_stress_diff,
            "fills_reconciliation": fill_cmp, "saved_status_counts": saved_status, "fresh_status_counts": fresh_status,
            "case_value_sum": case_value_sum,
        }
        log.log(f"AS11R Step1 {kind}: ending_nav={money(res['ending_nav'])} target={money(target)} "
                f"filled={filled_entries} buys={buys} sells={sells} total_fills={total_fills} "
                f"unresolved_end={pct(ending_unresolved_frac)} mean={pct(mean_unresolved_frac)}")
    reproduction_passed = all(c["status"] == "PASSED" for c in checks)
    out = {"checks": checks, "reproduction_passed": reproduction_passed,
           "primary": results["primary"]["_summary"], "control": results["control"]["_summary"],
           "results": results}
    if not reproduction_passed:
        raise RuntimeError("AS11 frozen reproduction failed; economic interpretation stopped per AS11R plan")
    return out
