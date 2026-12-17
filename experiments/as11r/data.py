"""Frozen input loading and split/distribution price helpers for AS11R."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import resolve_path


def _load_signal_log(path: Path) -> tuple[pl.DataFrame, dict[int, list[int]], dict[tuple[int, int], str]]:
    df = pl.read_parquet(path)
    df = df.sort(["signal_session", "rank"])
    signals: dict[int, list[int]] = defaultdict(list)
    status: dict[tuple[int, int], str] = {}
    for r in df.iter_rows(named=True):
        t = int(r["signal_session"]); a = int(r["asset_id"])
        signals[t].append(a)
        status[(t, a)] = str(r["status"])
    return df, dict(signals), status


def load_frozen_context(cfg: Mapping[str, Any]) -> dict[str, Any]:
    # Import only existing frozen readers/data; never write to original run dirs.
    from experiments.base08_20.common import load_config as load_batch_config
    from experiments.base08_20.stock_data import load_stock_market

    batch_cfg = load_batch_config(cfg["base_batch_config"])
    stock = load_stock_market(batch_cfg)
    if not stock.get("passed", False):
        raise RuntimeError(f"Frozen AS05R stock panel validation failed: {stock.get('issues')}")
    paths = cfg["paths"]
    context: dict[str, Any] = {"cfg": cfg, "batch_cfg": batch_cfg, "stock": stock}
    for study, key in (("AS11", "as11_run_dir"), ("AS13", "as13_run_dir")):
        base = resolve_path(paths[key])
        acc = base / "accounts"
        primary_log, primary_map, primary_status = _load_signal_log(acc / "primary_10bp_signal_log.parquet")
        control_log, control_map, control_status = _load_signal_log(acc / "control_10bp_signal_log.parquet")
        summary = json.loads((base / "summary.json").read_text()) if (base / "summary.json").exists() else {}
        opp = json.loads((base / "opportunity_screen.json").read_text()) if (base / "opportunity_screen.json").exists() else {}
        cases = pl.read_parquet(acc / "primary_10bp_cases.parquet")
        daily = pl.read_parquet(acc / "primary_10bp_daily.parquet")
        control_daily = pl.read_parquet(acc / "control_10bp_daily.parquet")
        fills = pl.read_parquet(acc / "primary_10bp_fills.parquet")
        control_fills = pl.read_parquet(acc / "control_10bp_fills.parquet")
        context[study] = {
            "run_dir": base,
            "primary_log": primary_log, "primary_map": primary_map, "primary_status": primary_status,
            "control_log": control_log, "control_map": control_map, "control_status": control_status,
            "summary": summary, "opportunity_saved": opp,
            "cases": cases, "daily": daily, "control_daily": control_daily,
            "fills": fills, "control_fills": control_fills,
        }
    return context


def build_price_helpers(stock: Mapping[str, Any]) -> dict[str, Any]:
    """Build split-consistent opens, adjusted dividend matrix and last-valid-close index."""
    opens = np.asarray(stock["opens"], dtype=np.float64)
    closes = np.asarray(stock["closes"], dtype=np.float64)
    P = np.asarray(stock["P"], dtype=np.float64)
    A, T = opens.shape
    cum_split = np.ones((A, T), dtype=np.float64)
    for s, lst in stock["splits_by_session"].items():
        s = int(s)
        for item in lst:
            a = int(item[0]); ratio = float(item[1])
            if 0 <= a < A and ratio > 0 and np.isfinite(ratio):
                cum_split[a, s:] *= ratio
    O_adj = opens * cum_split
    div_adj = np.zeros((A, T), dtype=np.float64)
    for s, evs in stock["dividends_by_ex_session"].items():
        s = int(s)
        for ev in evs:
            a = int(ev["asset_id"])
            amt = float(ev["cash_per_share"])
            if 0 <= a < A and np.isfinite(amt) and amt > 0:
                div_adj[a, s] += cum_split[a, s] * amt
    valid_p = np.isfinite(P) & (P > 0)
    idx = np.where(valid_p, np.arange(T, dtype=np.int16)[None, :], np.int16(-1))
    last_valid_idx = np.maximum.accumulate(idx, axis=1)
    # Validation: P should equal raw close * cumulative split factor where both prices valid.
    with np.errstate(invalid="ignore"):
        calc_p = closes * cum_split
    both = np.isfinite(P) & np.isfinite(calc_p)
    max_p_diff = float(np.max(np.abs(P[both] - calc_p[both]))) if np.any(both) else None
    return {
        "O_adj": O_adj, "div_adj": div_adj, "last_valid_idx": last_valid_idx,
        "cum_split": None, "max_abs_split_adjusted_close_difference": max_p_diff,
        "spy_asset": int(stock["spy_asset"]),
    }


def signal_rows(log: pl.DataFrame, holding_sessions: int, *, end_idx: int,
                start_idx: int = 0, entry_offset_sessions: int = 1) -> dict[str, np.ndarray]:
    """Return ordered signal rows with entry/exit indices and window mask."""
    df = log.sort(["signal_session", "rank"])
    t = df["signal_session"].to_numpy().astype(np.int64)
    a = df["asset_id"].to_numpy().astype(np.int64)
    entry = t + int(entry_offset_sessions)
    exit_ = entry + int(holding_sessions)
    window_ok = (exit_ <= end_idx) & (entry >= start_idx) & (entry >= 0) & (t >= 0)
    return {
        "signal_session": t, "asset_id": a, "entry_session": entry, "exit_session": exit_,
        "window_ok": window_ok, "rank": df["rank"].to_numpy().astype(np.int64),
        "ticker": df["ticker"].to_list(),
        "signal_date": [str(x) for x in df["signal_date"].to_list()] if "signal_date" in df.columns else [""] * df.height,
        "status": df["status"].to_list() if "status" in df.columns else [""] * df.height,
    }


def dividend_adjusted_sum(div_adj: np.ndarray, asset_ids: np.ndarray, entry_sessions: np.ndarray,
                          holding_sessions: int) -> np.ndarray:
    """Sum adjusted dividend cash over ex-dates (entry, entry+H] inclusive."""
    out = np.zeros(len(asset_ids), dtype=np.float64)
    for k in range(1, int(holding_sessions) + 1):
        s = entry_sessions + k
        valid = s >= 0
        # Caller ensures exit within end, but guard against out-of-range sessions.
        valid &= s < div_adj.shape[1]
        if np.any(valid):
            out[valid] += div_adj[asset_ids[valid], s[valid]]
    return out
