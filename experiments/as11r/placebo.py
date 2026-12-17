"""AS11R Step 4: deterministic opportunity-count-matched placebo paths."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
import multiprocessing as mp
import os
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import jsonable
from .placebo_worker import init_worker_globals, run_one_seed

_PATH_METRIC_FIELDS = [
    "ending_nav", "cagr", "max_drawdown_signed", "max_drawdown_abs",
    "ending_nav_stress_zero", "cagr_stress_zero", "max_drawdown_abs_stress_zero",
    "fills", "buys", "sells", "filled_entries", "signals",
    "skipped_full", "skipped_held", "skipped_missing_open",
    "skipped_insufficient_cash", "skipped_exit_past_end",
    "mean_utilization", "mean_utilization_excluding_locked", "mean_cash_fraction",
    "mean_positions", "annualized_traded_notional_over_mean_nav",
    "fees", "dividends_accrued", "terminal_receivables",
    "ending_unresolved_fraction_of_nav", "mean_unresolved_exposure",
]


def extract_path_row(res: Mapping[str, Any], *, seed: int, starting_capital: float) -> dict[str, Any]:
    from experiments.base08_20.metrics import compute_account_metrics
    m = compute_account_metrics(res, starting_capital=starting_capital)
    return {
        "seed": int(seed),
        "ending_nav": float(m["ending_nav"]), "cagr": float(m["cagr"]),
        "max_drawdown_signed": float(m["max_drawdown_signed"]),
        "max_drawdown_abs": float(m["max_drawdown_abs"]),
        "ending_nav_stress_zero": float(m["ending_nav_stress_zero"]),
        "cagr_stress_zero": float(m["cagr_stress_zero"]),
        "max_drawdown_abs_stress_zero": float(m["max_drawdown_abs_stress_zero"]),
        "fills": int(res["fills"]), "buys": int(res["buys"]), "sells": int(res["sells"]),
        "filled_entries": int(res["filled"]), "signals": int(res["signals"]),
        "skipped_full": int(res["skipped_full"]), "skipped_held": int(res["skipped_held"]),
        "skipped_missing_open": int(res["skipped_missing_open"]),
        "skipped_insufficient_cash": int(res["skipped_insufficient_cash"]),
        "skipped_exit_past_end": int(res["skipped_exit_past_end"]),
        "mean_utilization": float(m["mean_utilization"]),
        "mean_utilization_excluding_locked": float(m.get("mean_utilization_excluding_locked", 0.0)),
        "mean_cash_fraction": float(m["mean_cash_fraction"]),
        "mean_positions": float(m["mean_positions"]),
        "annualized_traded_notional_over_mean_nav": float(m["annualized_traded_notional_over_mean_nav"]),
        "fees": float(m["fees"]), "dividends_accrued": float(m["dividends_accrued"]),
        "terminal_receivables": float(m["terminal_receivables"]),
        "ending_unresolved_fraction_of_nav": float(m["ending_unresolved_fraction_of_nav"]),
        "mean_unresolved_exposure": float(m["mean_unresolved_exposure"]),
    }


def _ensure_placebo_stock(cfg: Mapping[str, Any]) -> Mapping[str, Any]:
    from experiments.base08_20.stock_data import load_stock_market
    from experiments.base08_20.common import load_config as load_batch_config
    batch_cfg = load_batch_config(cfg["base_batch_config"])
    return load_stock_market(batch_cfg)


def _seed_task(seed: int) -> dict[str, Any]:
    return run_one_seed(seed)


def run_placebo_paths(ctx: Mapping[str, Any], cfg: Mapping[str, Any], log: Any) -> dict[str, Any]:
    stock = ctx["stock"]
    fctx = ctx["AS11"]
    primary_map = fctx["primary_map"]
    control_map = fctx["control_map"]
    seeds = list(range(int(cfg["placebo"]["seeds_start"]), int(cfg["placebo"]["seeds_end"]) + 1))
    if len(seeds) != int(cfg["placebo"]["draws"]):
        raise ValueError("placebo seeds range does not match draws")
    for t, lst in primary_map.items():
        if len(lst) > len(control_map.get(t, [])):
            raise RuntimeError(f"primary signal count exceeds unfiltered set at session {t}")
    init_worker_globals(
        stock=stock, control_map=control_map, primary_map=primary_map,
        start_date=cfg["dates"]["first_entry_open"], end_date=cfg["dates"]["end"],
        holding_sessions=int(cfg["portfolio"]["holding_sessions"]["AS11"]),
        cost_bps=float(cfg["portfolio"]["cost_bps_per_side"]),
        starting_capital=float(cfg["portfolio"]["starting_capital"]),
        max_slots=int(cfg["portfolio"]["max_slots"]), slot_weight=float(cfg["portfolio"]["slot_weight"]),
    )
    workers = max(1, min(int(cfg["placebo"].get("workers", 4)), os.cpu_count() or 1, len(seeds)))
    rows = []
    if workers == 1:
        for i, seed in enumerate(seeds):
            rows.append(run_one_seed(seed))
            if (i + 1) % 50 == 0:
                log.log(f"AS11R Step4 placebo paths {i+1}/{len(seeds)}")
    else:
        # Fork shares the large frozen panel without copying; each seed is independent.
        mp_ctx = mp.get_context("fork")
        with ProcessPoolExecutor(max_workers=workers, mp_context=mp_ctx) as ex:
            for i, row in enumerate(ex.map(_seed_task, seeds, chunksize=1)):
                rows.append(row)
                if (i + 1) % 50 == 0:
                    log.log(f"AS11R Step4 placebo paths {i+1}/{len(seeds)}")
    df = pl.DataFrame(rows).sort("seed")
    out = {"paths": df, "rows": df.to_dicts(), "seeds": [int(s) for s in seeds], "workers": workers}
    log.log(f"AS11R Step4: completed {len(rows)} deterministic placebo paths with {workers} fork workers")
    return out


def summarize_placebo(paths_df: pl.DataFrame, actual_row: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows = []
    by_metric = {}
    for metric in _PATH_METRIC_FIELDS:
        if metric not in paths_df.columns:
            continue
        v = paths_df[metric].to_numpy().astype(float)
        v = v[np.isfinite(v)]
        actual = actual_row.get(metric)
        if actual is not None:
            actual = float(actual)
        dist = {
            "metric": metric, "actual": actual, "placebo_n": int(len(v)),
            "placebo_mean": float(np.mean(v)), "placebo_std": float(np.std(v)),
            "placebo_min": float(np.min(v)), "placebo_p5": float(np.percentile(v, 5)),
            "placebo_p25": float(np.percentile(v, 25)), "placebo_median": float(np.median(v)),
            "placebo_p75": float(np.percentile(v, 75)), "placebo_p95": float(np.percentile(v, 95)),
            "placebo_max": float(np.max(v)),
            "actual_percentile_le": float(np.mean(v <= actual) * 100.0) if actual is not None else None,
            "actual_percentile_lt": float(np.mean(v < actual) * 100.0) if actual is not None else None,
            "actual_minus_placebo_mean": float(actual - np.mean(v)) if actual is not None else None,
            "actual_minus_placebo_median": float(actual - np.median(v)) if actual is not None else None,
        }
        rows.append(dist)
        by_metric[metric] = dist
    # Deployed-capital remainder on identical opportunity count.
    deployed = {}
    for metric in ("filled_entries", "fills", "mean_utilization", "mean_cash_fraction", "mean_positions",
                   "annualized_traded_notional_over_mean_nav", "fees"):
        if metric in by_metric:
            d = by_metric[metric]
            deployed[metric] = {
                "actual": d["actual"], "placebo_mean": d["placebo_mean"],
                "difference_actual_minus_placebo_mean": d["actual_minus_placebo_mean"],
                "actual_percentile_le": d["actual_percentile_le"],
            }
    return rows, by_metric | {"_deployed_capital_difference": deployed}
