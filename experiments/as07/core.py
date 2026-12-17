"""AS07 original AS05 panel verifier, rule ranking and cohort opportunity engine."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import file_hash, object_hash, resolve_path


def _average_ranks(values: np.ndarray) -> np.ndarray:
    n = len(values)
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    sorted_vals = values[order]
    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_vals[j] == sorted_vals[i]:
            j += 1
        avg = (i + 1 + j) / 2.0
        ranks[order[i:j]] = avg
        i = j
    return ranks


def load_panel(config: Mapping[str, Any]) -> dict[str, Any]:
    run_dir = resolve_path(config, "as05_run_dir")
    missing_paths = []
    cache_dirs = sorted(run_dir.glob("cache/panel_*"))
    cache_dir = None
    manifest = None
    for cd in cache_dirs:
        mp = cd / "panel_manifest.json"
        if mp.exists():
            m = json.loads(mp.read_text())
            if m.get("complete"):
                cache_dir = cd
                manifest = m
                break
    root_manifest_path = run_dir / "panel_manifest.json"
    stage_marker_path = run_dir / "stages" / "panel_cache.json"
    if cache_dir is None:
        missing_paths.append(str(run_dir / "cache" / "panel_*" / "panel_manifest.json"))
    for p in [root_manifest_path, stage_marker_path]:
        if not p.exists():
            missing_paths.append(str(p))
    required = [
        "sessions.parquet", "assets.parquet", "monthly_candidates.parquet", "splits_clean.parquet",
        "dividends_clean.parquet", "spinoffs_clean.parquet", "asset_opens.npy", "asset_closes.npy",
    ]
    if cache_dir is not None:
        for f in required:
            if not (cache_dir / f).exists():
                missing_paths.append(str(cache_dir / f))
    if missing_paths:
        return {"blockers": [f"missing panel inputs: {missing_paths}"], "missing_paths": missing_paths}
    # Verify manifest file checksums.
    file_checks = []
    issues = []
    for name, meta in (manifest.get("files") or {}).items():
        p = cache_dir / name
        if not p.exists():
            issues.append(f"missing manifest file {name}")
            continue
        sha = file_hash(p)
        ok = sha == meta.get("sha256") and p.stat().st_size == int(meta.get("bytes", p.stat().st_size))
        file_checks.append({"file": name, "bytes": p.stat().st_size, "sha256": sha, "matches_manifest": ok})
        if not ok:
            issues.append(f"manifest checksum mismatch {name}")
    root_manifest = json.loads(root_manifest_path.read_text())
    stage_marker = json.loads(stage_marker_path.read_text())
    manifest_hash = object_hash({k: manifest.get(k) for k in ("fingerprint", "panel_version", "complete", "config_hash", "manifest_hash", "implementation_hash", "files")})
    if root_manifest.get("fingerprint") != manifest.get("fingerprint"):
        issues.append("root panel_manifest fingerprint differs from cache manifest")
    if not stage_marker.get("fingerprint"):
        issues.append("stage panel_cache marker missing fingerprint")
    sessions = pl.read_parquet(cache_dir / "sessions.parquet").sort("session_no")["trade_date"].to_list()
    assets = pl.read_parquet(cache_dir / "assets.parquet").sort("asset_id")
    candidates = pl.read_parquet(cache_dir / "monthly_candidates.parquet")
    splits_clean = pl.read_parquet(cache_dir / "splits_clean.parquet")
    dividends_clean = pl.read_parquet(cache_dir / "dividends_clean.parquet")
    spinoffs_clean = pl.read_parquet(cache_dir / "spinoffs_clean.parquet")
    opens = np.load(cache_dir / "asset_opens.npy", mmap_mode="r")
    closes = np.load(cache_dir / "asset_closes.npy", mmap_mode="r")
    selections_path = run_dir / "stage_a" / "primary_selections.parquet"
    if not selections_path.exists():
        missing_paths.append(str(selections_path))
        return {"blockers": [f"missing original AS05 selections: {selections_path}"], "missing_paths": missing_paths}
    primary_selections = pl.read_parquet(selections_path)
    if opens.shape != closes.shape or opens.shape != (assets.height, len(sessions)):
        issues.append(f"array shape mismatch: {opens.shape} vs assets={assets.height}, sessions={len(sessions)}")
    splits_by_session: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for r in splits_clean.iter_rows(named=True):
        if r.get("session_index") is not None:
            splits_by_session[int(r["session_index"])].append((int(r["asset_id"]), float(r["ratio"])))
    dividends_by_ex_session: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for r in dividends_clean.iter_rows(named=True):
        if r.get("ex_session") is not None and float(r.get("cash_amount") or 0) > 0:
            dividends_by_ex_session[int(r["ex_session"])].append((int(r["asset_id"]), float(r["cash_amount"])))
    spinoffs_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in spinoffs_clean.iter_rows(named=True):
        ev = dict(r)
        ev["children_parsed"] = json.loads(r["children_json"]) if r.get("children_json") else []
        spinoffs_by_session[int(r["ex_session"])].append(ev)
    # validation.json is a panel diagnostic sidecar, not a scoring input; record its mismatch
    # separately while requiring every material scoring input file to match the manifest.
    material_issues = [x for x in issues if "validation.json" not in x]
    return {
        "blockers": [], "issues": issues, "manifest_issues": issues,
        "material_issues": material_issues,
        "passed": not material_issues, "material_inputs_match_manifest": not material_issues,
        "run_dir": run_dir, "cache_dir": cache_dir, "manifest": manifest,
        "root_manifest": root_manifest, "stage_marker": stage_marker,
        "panel_manifest_hash": manifest_hash, "file_checks": file_checks,
        "sessions": sessions, "s_idx": {d: i for i, d in enumerate(sessions)},
        "assets": assets, "candidates": candidates, "primary_selections": primary_selections,
        "splits_clean": splits_clean, "dividends_clean": dividends_clean, "spinoffs_clean": spinoffs_clean,
        "opens": opens, "closes": closes,
        "splits_by_session": dict(splits_by_session),
        "dividends_by_ex_session": dict(dividends_by_ex_session),
        "spinoffs_by_session": dict(spinoffs_by_session),
        "A": int(opens.shape[0]), "T": int(opens.shape[1]),
    }


def build_rule_selections(panel: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    sessions = panel["sessions"]
    s_idx = panel["s_idx"]
    closes = panel["closes"]
    cand = panel["candidates"]
    signal_dates = sorted(cand["signal_date"].unique().to_list())
    signals = []
    for sd in signal_dates:
        si = s_idx.get(sd)
        if si is None:
            continue
        if si + 1 >= len(sessions):
            continue
        entry_i = si + 1
        signals.append({"signal_date": sd, "signal_session": int(si), "entry_session": int(entry_i)})
    rules = list(config["rules"])
    selections: dict[str, dict[Any, list[int]]] = {r: {} for r in rules}
    selection_rows: list[dict[str, Any]] = []
    population: dict[Any, list[int]] = {}
    lowvol_missing = 0
    signal_scored_rows = []
    n_lookback = int(config["signal"]["lowvol_return_window"])
    size = int(config["signal"]["portfolio_size"])
    for idx, sig in enumerate(signals):
        sd = sig["signal_date"]
        si = sig["signal_session"]
        sub = cand.filter((pl.col("signal_date") == sd) & pl.col("eligible")).sort("asset_id")
        E = sub["asset_id"].to_numpy().astype(np.int64)
        nE = len(E)
        population[sd] = [int(x) for x in E]
        # LOWVOL: negative sample std of last 63 split-consistent daily simple returns through t.
        if si - n_lookback < 0:
            lowvol = np.full(nE, np.nan, dtype=np.float64)
        else:
            cols = np.arange(si - n_lookback, si + 1)
            cw = np.asarray([closes[int(a), cols] for a in E], dtype=np.float64)
            ratios = np.ones((nE, n_lookback), dtype=np.float64)
            pos_map = {int(a): i for i, a in enumerate(E)}
            for s in range(si - n_lookback + 1, si + 1):
                col = s - (si - n_lookback + 1)
                for a, ratio in panel["splits_by_session"].get(s, []):
                    row = pos_map.get(int(a))
                    if row is not None:
                        ratios[row, col] *= ratio
            ret = cw[:, 1:] * ratios / cw[:, :-1] - 1.0
            finite = np.isfinite(ret).all(axis=1)
            lowvol = np.full(nE, np.nan, dtype=np.float64)
            if finite.any():
                lowvol[finite] = -np.std(ret[finite], axis=1, ddof=1)
            lowvol_missing += int((~finite).sum())
        df = sub.with_columns([
            pl.Series("lowvol_score", lowvol),
            pl.Series("pullback_score", np.full(nE, np.nan, dtype=np.float64)),
        ])
        mom = df["mom_12_1"].to_numpy().astype(np.float64)
        ret21 = df["return_21"].to_numpy().astype(np.float64)
        neg_ret21 = -ret21
        r_mom = _average_ranks(mom) / max(1, nE)
        r_rev = _average_ranks(neg_ret21) / max(1, nE)
        pullback = 0.5 * (r_mom + r_rev)
        df = df.with_columns([
            pl.Series("pullback_score", pullback),
            (-pl.col("return_21")).alias("score_REV"),
            pl.col("mom_12_1").alias("score_M12"),
            pl.col("mom_6_1").alias("score_M6"),
            pl.col("lowvol_score").alias("score_LOWVOL"),
            pl.col("pullback_score").alias("score_PULLBACK"),
            pl.col("avg_dollar_volume_20d").alias("score_LIQUID"),
        ])
        score_cols = {r: f"score_{r}" for r in rules}
        for rule in rules:
            col = score_cols[rule]
            ranked = df.sort(
                [col, "stable_id", "asset_id"], descending=[True, False, False], nulls_last=True,
            ).head(size)
            ids = [int(x) for x in ranked["asset_id"].to_list()]
            selections[rule][sd] = ids
            for rank_i, row in enumerate(ranked.iter_rows(named=True), 1):
                selection_rows.append({
                    "signal_date": sd, "rule": rule, "rank": rank_i,
                    "asset_id": int(row["asset_id"]), "ticker": str(row["ticker"]),
                    "stable_id": str(row["stable_id"]), "score": float(row[col]) if row[col] is not None else None,
                })
        # Keep compact score columns for audit/summary (not all raw candidate columns).
        signal_scored_rows.append({
            "signal_date": sd, "eligible_count": nE,
            "lowvol_missing": int(np.isnan(lowvol).sum()),
            "eligible_ids": E,
            "scores": {r: df[f"score_{r}"].to_numpy().astype(np.float64) for r in rules},
            "tickers": df["ticker"].to_list(),
        })
    # Match M12 top 100 against original primary selections on every date.
    sel_df = panel["primary_selections"].sort(["signal_date", "rank"])
    mismatches = []
    for sd in signal_dates:
        orig = [int(x) for x in sel_df.filter(pl.col("signal_date") == sd).sort("rank")["asset_id"].to_list()]
        ours = selections["M12"].get(sd, [])
        if orig != ours:
            mismatches.append({
                "signal_date": str(sd), "original_count": len(orig), "recomputed_count": len(ours),
                "missing_from_recomputed": sorted(set(orig) - set(ours))[:20],
                "extra_in_recomputed": sorted(set(ours) - set(orig))[:20],
                "same_set": set(orig) == set(ours),
            })
    # Intervals.
    first_entry = panel["s_idx"][__import__("datetime").date.fromisoformat(config["dates"]["first_entry_open"])]
    end_idx = panel["s_idx"][__import__("datetime").date.fromisoformat(config["dates"]["end"])]
    intervals = []
    for j, sig in enumerate(signals):
        entry_i = int(sig["entry_session"])
        if entry_i < first_entry or entry_i > end_idx:
            continue
        if j + 1 < len(signals):
            exit_i = int(signals[j + 1]["entry_session"])
            partial = False
        else:
            exit_i = end_idx
            partial = True
        intervals.append({
            "period_index": len(intervals),
            "signal_date": sig["signal_date"],
            "signal_session": int(sig["signal_session"]),
            "entry_session": entry_i, "entry_date": sessions[entry_i],
            "exit_session": exit_i, "exit_date": sessions[exit_i],
            "exit_type": "final_close" if j + 1 >= len(signals) else "next_rebalance_open",
            "partial": partial,
        })
    return {
        "signals": signals, "intervals": intervals, "rules": rules,
        "selections": selections, "selection_rows": selection_rows, "population": population,
        "m12_mismatches": mismatches, "lowvol_missing": lowvol_missing,
        "signal_scored_rows": signal_scored_rows,
    }


def _split_product_by_asset(panel: Mapping[str, Any]) -> dict[int, list[tuple[int, float]]]:
    out: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for r in panel["splits_clean"].iter_rows(named=True):
        if r.get("session_index") is not None:
            out[int(r["asset_id"])].append((int(r["session_index"]), float(r["ratio"])))
    for k in out:
        out[k].sort()
    return dict(out)


def _split_product_between(splits_asset: list[tuple[int, float]], lo: int, hi: int) -> float:
    prod = 1.0
    for s, ratio in splits_asset:
        if s > lo and s <= hi:
            prod *= ratio
    return prod


def compute_interval_slot_returns(
    panel: Mapping[str, Any],
    config: Mapping[str, Any],
    selections: Mapping[str, Any],
    *,
    diagnostics: bool = False,
) -> dict[str, Any]:
    """Compute per-period per-rule slot returns and cases for base/stress policies and costs.

    Returns arrays per rule/cost/policy/period; population reference; case rows.
    """
    sessions = panel["sessions"]
    opens = panel["opens"]
    closes = panel["closes"]
    T = panel["T"]
    A = panel["A"]
    splits_by_session = panel["splits_by_session"]
    div_by_session = panel["dividends_by_ex_session"]
    spin_by_session = panel["spinoffs_by_session"]
    splits_asset = _split_product_by_asset(panel)
    rules = list(config["rules"])
    costs = config["costs_bps_per_side"]
    cost_map = {"0bp": float(costs["zero"]), "10bp": float(costs["primary"]), "25bp": float(costs["stress"])}
    intervals = selections["intervals"]
    population = selections["population"]
    tickers = panel["assets"]["ticker"].to_list()
    # Build data structures for returns.
    out: dict[str, Any] = {
        "rules": {}, "population": {}, "cases": [], "periods": intervals,
        "missing_entry_count": 0, "missing_exit_count": 0,
    }
    for r in rules:
        out["rules"][r] = {
            f"base_{c}": np.zeros(len(intervals), dtype=np.float64) for c in cost_map
        }
        out["rules"][r].update({
            f"stress_{c}": np.zeros(len(intervals), dtype=np.float64) for c in cost_map
        })
        out["rules"][r]["filled_count"] = np.zeros(len(intervals), dtype=np.int64)
        out["rules"][r]["unresolved_base_value"] = np.zeros(len(intervals), dtype=np.float64)
        out["rules"][r]["ending_value_base_10bp"] = np.zeros(len(intervals), dtype=np.float64)
        out["rules"][r]["cost_dollars_10bp"] = np.zeros(len(intervals), dtype=np.float64)
        out["rules"][r]["cost_dollars_25bp"] = np.zeros(len(intervals), dtype=np.float64)
    for c in cost_map:
        out["population"][f"base_{c}"] = np.zeros(len(intervals), dtype=np.float64)
        out["population"][f"stress_{c}"] = np.zeros(len(intervals), dtype=np.float64)
    out["population"]["filled_count"] = np.zeros(len(intervals), dtype=np.int64)
    out["population"]["size"] = np.zeros(len(intervals), dtype=np.int64)
    # Daily utilization/drawdown inputs at 10 bp (computed separately if requested).
    daily_stats: dict[str, dict[str, Any]] = {}
    if diagnostics:
        for r in rules:
            daily_stats[r] = {"utilization_sum": 0.0, "day_count": 0, "worst_cohort_dd": 0.0}
    global_pos = np.full(A, -1, dtype=np.int64)
    for period in intervals:
        j = int(period["period_index"])
        sd = period["signal_date"]
        entry_i = int(period["entry_session"])
        exit_i = int(period["exit_session"])
        is_final_close = period["exit_type"] == "final_close"
        E = np.array(population[sd], dtype=np.int64)
        nE = len(E)
        global_pos[E] = np.arange(nE, dtype=np.int64)
        # Entry opens and validation.
        entry_px = np.asarray(opens[E, entry_i], dtype=np.float64)
        valid_entry = np.isfinite(entry_px) & (entry_px > 0)
        qty_per_notional = np.zeros(nE, dtype=np.float64)
        qty_per_notional[valid_entry] = 1.0 / entry_px[valid_entry]
        split_mult = np.ones(nE, dtype=np.float64)
        div_per_notional = np.zeros(nE, dtype=np.float64)
        child_per_notional: list[dict[str, Any]] = [dict() for _ in range(nE)]
        # Process corporate actions in (entry, exit].
        for s in range(entry_i + 1, exit_i + 1):
            for a, ratio in splits_by_session.get(s, []):
                row = global_pos[int(a)]
                if row >= 0:
                    split_mult[row] *= ratio
            for a, amount in div_by_session.get(s, []):
                row = global_pos[int(a)]
                if row >= 0 and valid_entry[row]:
                    div_per_notional[row] += qty_per_notional[row] * split_mult[row] * amount
            for ev in spin_by_session.get(s, []):
                pa = int(ev["parent_asset"])
                row = global_pos[pa]
                if row < 0 or not valid_entry[row]:
                    continue
                old_mult = split_mult[row]
                parent_mult = float(ev.get("parent_multiplier") or 1.0)
                if parent_mult != 1.0:
                    split_mult[row] *= parent_mult
                for ch in ev.get("children_parsed", []):
                    ca = int(ch["asset_id"])
                    per_share = float(ch.get("per_share") or 0.0)
                    if per_share <= 0:
                        continue
                    child_qty_per_notional = qty_per_notional[row] * old_mult * per_share
                    child_per_notional[row][ca] = child_per_notional[row].get(ca, 0.0) + child_qty_per_notional
        # Exit prices and stale marks.
        if is_final_close:
            exit_px = np.asarray(closes[E, exit_i], dtype=np.float64)
        else:
            exit_px = np.asarray(opens[E, exit_i], dtype=np.float64)
        valid_exit = np.isfinite(exit_px) & (exit_px > 0)
        stale_mark = np.zeros(nE, dtype=np.float64)
        missing_exit_idx = np.flatnonzero(valid_entry & ~valid_exit)
        for row in missing_exit_idx:
            a = int(E[row])
            # last valid close strictly before intended exit session
            last_j = -1
            last_c = np.nan
            for k in range(exit_i - 1, entry_i - 1, -1):
                val = float(closes[a, k])
                if np.isfinite(val) and val > 0:
                    last_j = k
                    last_c = val
                    break
            if last_j < 0:
                stale_mark[row] = 0.0
            else:
                split_after = _split_product_between(splits_asset.get(a, []), last_j, exit_i)
                # Current-share-terms stale mark: last close / splits after that close up to exit.
                stale_mark[row] = last_c / split_after if split_after > 0 else last_c
        # Child exit values per notional (known economic consideration once).
        child_val_per_notional = np.zeros(nE, dtype=np.float64)
        for row in range(nE):
            if not child_per_notional[row]:
                continue
            for ca, child_qty_notional in child_per_notional[row].items():
                cpx = np.nan
                if is_final_close:
                    cpx = float(closes[ca, exit_i])
                else:
                    cpx = float(opens[ca, exit_i])
                if not (np.isfinite(cpx) and cpx > 0):
                    # fallback last valid close strictly before exit
                    for k in range(exit_i - 1, entry_i - 1, -1):
                        val = float(closes[ca, k])
                        if np.isfinite(val) and val > 0:
                            cpx = val
                            break
                if np.isfinite(cpx) and cpx > 0:
                    child_val_per_notional[row] += child_qty_notional * cpx
        # Base/stress multipliers (per dollar notional before entry fee).
        id_be = valid_entry & valid_exit
        id_mx = valid_entry & ~valid_exit
        M_base_10bp = None
        M_stress_10bp = None
        for cname, c in cost_map.items():
            cr = c / 10000.0
            M_base = np.zeros(nE, dtype=np.float64)
            M_stress = np.zeros(nE, dtype=np.float64)
            # Valid exit: equity and child exit value bear exit fee; dividends are cash.
            M_base[id_be] = (
                (qty_per_notional[id_be] * split_mult[id_be] * exit_px[id_be] + child_val_per_notional[id_be])
                * (1.0 - cr)
                + div_per_notional[id_be]
            )
            M_stress[id_be] = M_base[id_be]
            # Missing exit: base retains stale marked equity without an exit fill fee; stress zeroes equity.
            M_base[id_mx] = (
                qty_per_notional[id_mx] * split_mult[id_mx] * stale_mark[id_mx]
                + div_per_notional[id_mx]
                + child_val_per_notional[id_mx]
            )
            M_stress[id_mx] = div_per_notional[id_mx]
            if cname == "10bp":
                M_base_10bp = M_base.copy()
                M_stress_10bp = M_stress.copy()
            ret_base = np.zeros(nE, dtype=np.float64)
            ret_stress = np.zeros(nE, dtype=np.float64)
            ret_base[valid_entry] = M_base[valid_entry] / (1.0 + cr) - 1.0
            ret_stress[valid_entry] = M_stress[valid_entry] / (1.0 + cr) - 1.0
            # Missing entry stays in cash -> return 0.
            for r in rules:
                sel_ids = np.array(selections["selections"][r][sd], dtype=np.int64)
                rows = global_pos[sel_ids]
                rows = rows[rows >= 0]
                out["rules"][r][f"base_{cname}"][j] = float(np.mean(ret_base[rows]))
                out["rules"][r][f"stress_{cname}"][j] = float(np.mean(ret_stress[rows]))
                if cname in ("10bp", "25bp"):
                    be_rows = rows[valid_entry[rows] & valid_exit[rows]]
                    filled_rows = rows[valid_entry[rows]]
                    entry_notional = 1000.0 / (1.0 + cr)
                    entry_fee = 1000.0 - entry_notional
                    exit_notional = entry_notional * np.sum(
                        qty_per_notional[be_rows] * split_mult[be_rows] * exit_px[be_rows]
                    )
                    out["rules"][r][f"cost_dollars_{cname}"][j] = len(filled_rows) * entry_fee + exit_notional * cr
                    if cname == "10bp":
                        out["rules"][r]["filled_count"][j] = int(len(filled_rows))
                        mx_rows = rows[valid_entry[rows] & ~valid_exit[rows]]
                        out["rules"][r]["unresolved_base_value"][j] = float(
                            1000.0 / (1.0 + cr) * np.sum(M_base[mx_rows])
                        )
                        out["rules"][r]["ending_value_base_10bp"][j] = float(
                            np.sum(1000.0 / (1.0 + cr) * M_base[filled_rows]) + 1000.0 * np.sum(~valid_entry[rows])
                        )
            out["population"][f"base_{cname}"][j] = float(np.mean(ret_base))
            out["population"][f"stress_{cname}"][j] = float(np.mean(ret_stress))
            if cname == "10bp":
                out["population"]["filled_count"][j] = int(np.sum(valid_entry))
                out["population"]["size"][j] = int(nE)
        # Cases and counts at 10bp (missing entry and missing exit per selected rule).
        cr10 = cost_map["10bp"] / 10000.0
        for r in rules:
            sel_ids = np.array(selections["selections"][r][sd], dtype=np.int64)
            rows = global_pos[sel_ids]
            rows = rows[rows >= 0]
            for row in rows:
                a = int(E[row])
                if not valid_entry[row]:
                    out["cases"].append({
                        "period_index": j, "signal_date": str(sd), "rule": r,
                        "asset_id": a, "ticker": tickers[a], "issue": "missing_entry",
                        "entry_date": str(period["entry_date"]), "exit_date": str(period["exit_date"]),
                        "quantity": 0.0, "last_mark": None, "base_value": 1000.0, "stress_value": 1000.0,
                        "dividends_cash": 0.0, "base_return": 0.0, "stress_return": 0.0,
                    })
                elif not valid_exit[row]:
                    out["cases"].append({
                        "period_index": j, "signal_date": str(sd), "rule": r,
                        "asset_id": a, "ticker": tickers[a], "issue": "missing_exit",
                        "entry_date": str(period["entry_date"]), "exit_date": str(period["exit_date"]),
                        "quantity": float(1000.0 / (1.0 + cr10) * qty_per_notional[row] * split_mult[row]),
                        "last_mark": float(stale_mark[row]),
                        "base_value": float(1000.0 / (1.0 + cr10) * M_base_10bp[row]),
                        "stress_value": float(1000.0 / (1.0 + cr10) * M_stress_10bp[row]),
                        "dividends_cash": float(1000.0 / (1.0 + cr10) * div_per_notional[row]),
                        "base_return": float(M_base_10bp[row] / (1.0 + cr10) - 1.0),
                        "stress_return": float(M_stress_10bp[row] / (1.0 + cr10) - 1.0),
                    })
        # Daily marked utilization and worst within-cohort drawdown for diagnostics mode.
        if diagnostics:
            day_end = exit_i if is_final_close else exit_i - 1
            day_sessions = list(range(entry_i, day_end + 1))
            nd = len(day_sessions)
            # Pre-fill day events for selected rule sets.
            for rname, sel_ids in list((r, np.array(selections["selections"][r][sd], dtype=np.int64)) for r in rules):
                rows = global_pos[sel_ids]
                rows = rows[rows >= 0]
                S = E[rows]
                m = len(rows)
                if m == 0:
                    continue
                shares0 = np.where(valid_entry[rows], (1000.0 / (1.0 + cr10)) * qty_per_notional[rows], 0.0)
                cash_unfilled = float(np.sum(~valid_entry[rows]) * 1000.0)
                mult_days = np.ones((m, nd), dtype=np.float64)
                div_cum = np.zeros((m, nd), dtype=np.float64)
                pos_sel = {int(a): i for i, a in enumerate(S)}
                for di, s in enumerate(day_sessions):
                    if di > 0:
                        mult_days[:, di] = mult_days[:, di - 1]
                    if s > entry_i:
                        for a, ratio in splits_by_session.get(s, []):
                            ri = pos_sel.get(int(a))
                            if ri is not None:
                                mult_days[ri, di:] *= ratio
                        for a, amount in div_by_session.get(s, []):
                            ri = pos_sel.get(int(a))
                            if ri is not None:
                                div_cum[ri, di:] += mult_days[ri, di] * amount
                # Price matrix, forward fill last mark from entry open.
                px = np.empty((m, nd), dtype=np.float64)
                last = np.where(valid_entry[rows], entry_px[rows], 0.0)
                for di, s in enumerate(day_sessions):
                    vals = np.asarray(closes[S, s], dtype=np.float64)
                    good = np.isfinite(vals) & (vals > 0)
                    last = np.where(good, vals, last)
                    px[:, di] = last
                shares_days = shares0[:, None] * mult_days
                equity_days = np.sum(shares_days * px, axis=0)
                div_days = np.sum(shares0[:, None] * div_cum, axis=0)
                nav_days = cash_unfilled + equity_days + div_days
                valid_nav = nav_days > 1e-9
                util = np.where(valid_nav, equity_days / nav_days, 0.0)
                daily_stats[rname]["utilization_sum"] += float(np.sum(util))
                daily_stats[rname]["day_count"] += int(nd)
                ending_val = float(np.sum(1000.0 / (1.0 + cr10) * M_base_10bp[rows][valid_entry[rows]]) + np.sum(~valid_entry[rows]) * 1000.0)
                seq = np.r_[100000.0, nav_days, ending_val]
                peaks = np.maximum.accumulate(seq)
                dd = float(np.min(seq / peaks - 1.0))
                daily_stats[rname]["worst_cohort_dd"] = min(daily_stats[rname]["worst_cohort_dd"], dd)
        # reset global pos for E to -1
        global_pos[E] = -1
    out["missing_entry_count"] = sum(1 for c in out["cases"] if c["issue"] == "missing_entry")
    out["missing_exit_count"] = sum(1 for c in out["cases"] if c["issue"] == "missing_exit")
    out["daily_stats"] = daily_stats
    return out


def continuous_spy_account(panel: Mapping[str, Any], config: Mapping[str, Any], cost_bps: float) -> dict[str, Any]:
    sessions = panel["sessions"]
    s_idx = panel["s_idx"]
    closes = panel["closes"]
    opens = panel["opens"]
    start = s_idx[__import__("datetime").date.fromisoformat(config["dates"]["first_entry_open"])]
    end = s_idx[__import__("datetime").date.fromisoformat(config["dates"]["end"])]
    spy_row = panel["assets"].filter(pl.col("ticker") == "SPY")
    if spy_row.height != 1:
        raise RuntimeError("SPY benchmark row not unique in cached assets")
    spy_id = int(spy_row["asset_id"][0])
    cr = float(cost_bps) / 10000.0
    start_open = float(opens[spy_id, start])
    notional = 100000.0 / (1.0 + cr)
    shares = notional / start_open
    entry_fee = 100000.0 - notional
    # Dividends after purchase open through each session.
    divs = panel["dividends_clean"].filter(
        (pl.col("asset_id") == spy_id)
        & (pl.col("ex_session") > start)
        & (pl.col("ex_session") <= end)
        & (pl.col("cash_amount") > 0)
    ).sort("ex_session")
    div_by_session = defaultdict(float)
    for r in divs.iter_rows(named=True):
        div_by_session[int(r["ex_session"])] += float(r["cash_amount"])
    cum_div_per_share = 0.0
    daily_dates = []
    daily_nav = []
    cum_div_by_session_ps = {}
    for t in range(start, end + 1):
        cum_div_per_share += div_by_session.get(t, 0.0)
        cum_div_by_session_ps[t] = cum_div_per_share
        close_px = float(closes[spy_id, t])
        nav = shares * close_px + shares * cum_div_per_share
        if t == end:
            sale_notional = shares * close_px
            sale_fee = sale_notional * cr
            nav = sale_notional - sale_fee + shares * cum_div_per_share
        daily_dates.append(sessions[t])
        daily_nav.append(float(nav))
    final_nav = daily_nav[-1]
    # Boundary NAVs at opening times before new trades; initial boundary is starting cash.
    def boundary_nav_at_open(t: int) -> float:
        if t == start:
            return 100000.0
        return float(shares * float(opens[spy_id, t]) + shares * cum_div_by_session_ps.get(t, 0.0))
    intervals = []
    # derives intervals same way as selection intervals: entry sessions list and final close.
    sig_dates = sorted(panel["candidates"]["signal_date"].unique().to_list())
    entries = []
    for sd in sig_dates:
        si = s_idx.get(sd)
        if si is None or si + 1 >= len(sessions):
            continue
        if si + 1 >= start and si + 1 <= end:
            entries.append((sd, si + 1))
    for j, (sd, entry_i) in enumerate(entries):
        if j + 1 < len(entries):
            exit_i = entries[j + 1][1]
            exit_type = "open"
            exit_nav = boundary_nav_at_open(exit_i)
            start_nav = boundary_nav_at_open(entry_i)
            ret = exit_nav / start_nav - 1.0
        else:
            exit_i = end
            exit_type = "final_close"
            start_nav = boundary_nav_at_open(entry_i)
            ret = final_nav / start_nav - 1.0
        intervals.append({
            "period_index": j, "signal_date": sd, "entry_session": int(entry_i), "exit_session": int(exit_i),
            "exit_type": exit_type, "partial": exit_type == "final_close",
            "start_nav": float(start_nav), "end_nav": float(exit_nav if exit_type == "open" else final_nav),
            "return": float(ret),
        })
    # Metrics of continuous SPY daily account.
    nav = np.asarray(daily_nav, dtype=float)
    elapsed = (daily_dates[-1] - daily_dates[0]).days + 1
    cagr = (final_nav / 100000.0) ** (365.25 / elapsed) - 1.0
    peaks = np.maximum.accumulate(np.r_[100000.0, nav])[1:]
    mdd = float(np.min(nav / peaks - 1.0))
    return {
        "asset_id": spy_id, "cost_bps": float(cost_bps), "ending_nav": float(final_nav),
        "final_liquidated_nav": float(final_nav), "cagr": float(cagr),
        "max_drawdown_signed": mdd, "max_drawdown_abs": abs(mdd),
        "entry_fee": float(entry_fee), "shares": float(shares),
        "dividends_accrued": float(shares * cum_div_per_share),
        "interval_returns": intervals, "daily_dates": daily_dates, "daily_nav": daily_nav,
        "final_liquidation_fee": float(shares * float(closes[spy_id, end]) * cr),
    }


def matched_spy_interval_returns(panel: Mapping[str, Any], config: Mapping[str, Any], cost_bps: float) -> np.ndarray:
    """Matched round-trip SPY return for each selection interval at a cost."""
    sessions = panel["sessions"]
    s_idx = panel["s_idx"]
    opens = panel["opens"]
    closes = panel["closes"]
    spy_id = int(panel["assets"].filter(pl.col("ticker") == "SPY")["asset_id"][0])
    cr = float(cost_bps) / 10000.0
    div_ps = defaultdict(float)
    for r in panel["dividends_clean"].filter((pl.col("asset_id") == spy_id) & (pl.col("cash_amount") > 0)).iter_rows(named=True):
        if r.get("ex_session") is not None:
            div_ps[int(r["ex_session"])] += float(r["cash_amount"])
    sig_dates = sorted(panel["candidates"]["signal_date"].unique().to_list())
    entries = []
    first_entry = s_idx[__import__("datetime").date.fromisoformat(config["dates"]["first_entry_open"])]
    end = s_idx[__import__("datetime").date.fromisoformat(config["dates"]["end"])]
    for sd in sig_dates:
        si = s_idx.get(sd)
        if si is None or si + 1 >= len(sessions):
            continue
        if first_entry <= si + 1 <= end:
            entries.append((sd, si + 1))
    rets = []
    for j, (sd, entry_i) in enumerate(entries):
        if j + 1 < len(entries):
            exit_i = entries[j + 1][1]
            exit_px = float(opens[spy_id, exit_i])
        else:
            exit_i = end
            exit_px = float(closes[spy_id, exit_i])
        entry_px = float(opens[spy_id, entry_i])
        divs = sum(div_ps.get(s, 0.0) for s in range(entry_i + 1, exit_i + 1))
        M = (exit_px * (1.0 - cr) + divs) / entry_px
        rets.append(M / (1.0 + cr) - 1.0)
    return np.array(rets, dtype=np.float64)
