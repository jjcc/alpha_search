"""Daily event signal builders for AS11 and AS13 and pure edge-case detectors."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Mapping

import numpy as np
import polars as pl


# Pure single-asset detectors (used by synthetic fixtures and conceptually mirrored in builders).
def as11_trigger_on_series(P: np.ndarray, t: int, *, require_trend: bool = True) -> bool:
    if t < 200 or t < 6:
        return False
    if not np.isfinite(P[t]) or not np.isfinite(P[t - 5]) or not np.isfinite(P[t - 6]):
        return False
    sma50 = np.mean(P[t - 49 : t + 1])
    sma200 = np.mean(P[t - 199 : t + 1])
    if not np.isfinite(sma50) or not np.isfinite(sma200):
        return False
    if require_trend and not (P[t] > sma200 and sma50 > sma200):
        return False
    r5_prev = P[t - 1] / P[t - 6] - 1.0
    r5_now = P[t] / P[t - 5] - 1.0
    return bool(r5_prev > -0.05 and r5_now <= -0.05)


def as13_trigger_on_series(P: np.ndarray, t: int, *, require_contraction: bool = True) -> bool:
    if t < 61 or not np.isfinite(P[t]) or not np.isfinite(P[t - 1]):
        return False
    rets = P[1:] / P[:-1] - 1.0  # rets[j] corresponds to session j+1 return
    # daily return at t is P[t]/P[t-1]-1; prior windows end at t-1: returns sessions t-10..t-1 and t-60..t-1
    r = np.full(len(P), np.nan)
    r[1:] = rets
    prior10 = r[t - 9 : t + 1] if False else r[t - 10 : t]  # wait r[session] indexed; r[t] is return at t, prior ends t-1 -> r[t-10:t]
    prior60 = r[t - 60 : t]
    if len(prior10) != 10 or len(prior60) != 60 or not np.isfinite(prior10).all() or not np.isfinite(prior60).all():
        return False
    std10 = float(np.std(prior10, ddof=1)); std60 = float(np.std(prior60, ddof=1))
    if std60 <= 0 or std10 < 0:
        return False
    if require_contraction and std10 / std60 > 0.60 + 1e-15:
        return False
    daily_ret = float(r[t])
    if not (daily_ret > 2.0 * std10):
        return False
    prev20 = P[t - 20 : t]
    if len(prev20) != 20 or not np.isfinite(prev20).all():
        return False
    return bool(P[t] > float(np.max(prev20)))


def build_daily_universe(stock: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    P = stock["P"]; opens = stock["opens"]; closes = stock["closes"]; volumes = stock["volumes"]
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    A, T = P.shape
    u_ids = np.array(sorted(int(x) for x in elig["asset_id"].unique().to_list()), dtype=np.int64)
    U = len(u_ids)
    pos_of = np.full(A, -1, dtype=np.int64)
    pos_of[u_ids] = np.arange(U, dtype=np.int64)
    P_u = np.asarray(P[u_ids], dtype=np.float64)
    closes_u = np.asarray(closes[u_ids], dtype=np.float64)
    opens_u = np.asarray(opens[u_ids], dtype=np.float64)
    volumes_u = np.asarray(volumes[u_ids], dtype=np.float64)
    # Base membership mask from monthly eligible candidates: latest month-end snapshot <= t.
    base_mask = np.zeros((U, T), dtype=bool)
    sd_list = sorted(elig["signal_date"].unique().to_list())
    change_sessions = []
    for sd in sd_list:
        si = s_idx.get(sd)
        if si is not None:
            ids = elig.filter(pl.col("signal_date") == sd)["asset_id"].to_numpy().astype(np.int64)
            p = pos_of[ids]; p = p[p >= 0]
            change_sessions.append((si, p))
    for k, (si, p) in enumerate(change_sessions):
        end_i = change_sessions[k + 1][0] if k + 1 < len(change_sessions) else T
        base_mask[p, si:end_i] = True
    # Rolling history/liquidity conditions.
    good_close = np.isfinite(closes_u) & (closes_u > 0)
    bad = ~good_close
    cs_bad = np.ones((U, T + 1), dtype=np.int32)
    cs_bad[:, 1:] = np.cumsum(bad, axis=1, dtype=np.int32)
    dv = np.where(good_close & np.isfinite(volumes_u) & (volumes_u >= 0), closes_u * volumes_u, np.nan)
    dv_good = np.isfinite(dv)
    dv_zero = np.where(dv_good, dv, 0.0)
    cs_dv = np.zeros((U, T + 1), dtype=np.float64); cs_dv[:, 1:] = np.cumsum(dv_zero, axis=1)
    cs_dvc = np.zeros((U, T + 1), dtype=np.int32); cs_dvc[:, 1:] = np.cumsum(dv_good.astype(np.int32), axis=1)
    # P cumsum for moving averages.
    P_finite = np.isfinite(P_u) & (P_u > 0)
    P_zero = np.where(P_finite, P_u, 0.0)
    cs_P = np.zeros((U, T + 1), dtype=np.float64); cs_P[:, 1:] = np.cumsum(P_zero, axis=1)
    # returns matrix with column t = P[t]/P[t-1]-1 (col0 = nan)
    rets = np.full((U, T), np.nan, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        rets[:, 1:] = np.where(P_finite[:, 1:] & P_finite[:, :-1] & (P_u[:, :-1] > 0), P_u[:, 1:] / P_u[:, :-1] - 1.0, np.nan)
    return {
        "u_ids": u_ids, "U": U, "pos_of": pos_of, "P_u": P_u, "closes_u": closes_u,
        "opens_u": opens_u, "volumes_u": volumes_u, "base_mask": base_mask,
        "cs_bad": cs_bad, "cs_dv": cs_dv, "cs_dvc": cs_dvc, "cs_P": cs_P, "rets": rets,
    }


def _daily_eligible_mask(du: Mapping[str, Any], start_idx: int, end_idx: int) -> np.ndarray:
    U = du["U"]; T = du["T"] if "T" in du else du["cs_bad"].shape[1] - 1
    P_u = du["P_u"]; closes_u = du["closes_u"]; volumes_u = du["volumes_u"]
    cs_bad, cs_dv, cs_dvc = du["cs_bad"], du["cs_dv"], du["cs_dvc"]
    # Loop days and store mask only for evaluation range? Return function per day maybe.
    mask = np.zeros((U, end_idx - start_idx + 1), dtype=bool)
    for j, t in enumerate(range(start_idx, end_idx + 1)):
        col = du["base_mask"][:, t]
        if not col.any() or t < 252:
            continue
        bad253 = cs_bad[:, t + 1] - cs_bad[:, t + 1 - 253]
        hist_ok = bad253 == 0
        dvsum = cs_dv[:, t + 1] - cs_dv[:, t + 1 - 20]
        dvcnt = cs_dvc[:, t + 1] - cs_dvc[:, t + 1 - 20]
        adv_ok = (dvcnt == 20) & (dvsum / 20.0 >= 10_000_000.0)
        close_ok = np.isfinite(closes_u[:, t]) & (closes_u[:, t] >= 5.0)
        vol = volumes_u[:, t]
        vol_ok = np.isfinite(vol) & (vol > 300_000.0)
        mask[:, j] = col & hist_ok & adv_ok & close_ok & vol_ok
    return mask


def build_as11_signals(stock: Mapping[str, Any], elig: pl.DataFrame, config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    du = build_daily_universe(stock, elig)
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    start_date = date.fromisoformat((config or {}).get("dates", {}).get("first_entry_open", "2021-01-04"))
    end_date = date.fromisoformat((config or {}).get("dates", {}).get("end", "2026-12-14"))
    start = s_idx[start_date]; end = s_idx[end_date]
    T = len(sessions)
    U = du["U"]; P_u = du["P_u"]; cs_P = du["cs_P"]
    base_mask = du["base_mask"]; cs_bad = du["cs_bad"]; cs_dv = du["cs_dv"]; cs_dvc = du["cs_dvc"]
    closes_u = du["closes_u"]; volumes_u = du["volumes_u"]
    u_ids = du["u_ids"]; tickers = stock["tickers"]
    stable = stock["econ_assets"].set_index("asset_id")["ticker"].to_dict() if False else {}
    # stable_id lookup from candidates first row per asset
    el = stock["candidates"].filter(pl.col("eligible")).group_by("asset_id").first().select("asset_id", "stable_id")
    stable_map = {int(r["asset_id"]): str(r["stable_id"]) for r in el.iter_rows(named=True)}
    primary = {}; control = {}; meta = []
    forward_daily_returns = []
    for t in range(start, end + 1):
        if t < 252:
            continue
        col = base_mask[:, t]
        if not col.any():
            continue
        bad253 = cs_bad[:, t + 1] - cs_bad[:, t + 1 - 253]
        hist_ok = bad253 == 0
        dvsum = cs_dv[:, t + 1] - cs_dv[:, t + 1 - 20]
        dvcnt = cs_dvc[:, t + 1] - cs_dvc[:, t + 1 - 20]
        adv_ok = (dvcnt == 20) & (dvsum / 20.0 >= 10_000_000.0)
        close_t = closes_u[:, t]; vol_t = volumes_u[:, t]
        liq = col & hist_ok & adv_ok & np.isfinite(close_t) & (close_t >= 5.0) & np.isfinite(vol_t) & (vol_t > 300_000.0)
        if not liq.any():
            continue
        P_t = P_u[:, t]; P_5 = P_u[:, t - 5]; P_6 = P_u[:, t - 6]; P_prev = P_u[:, t - 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            r5 = np.where(np.isfinite(P_t) & np.isfinite(P_5) & (P_5 > 0), P_t / P_5 - 1.0, np.nan)
            r5_prev = np.where(np.isfinite(P_prev) & np.isfinite(P_6) & (P_6 > 0), P_prev / P_6 - 1.0, np.nan)
        sma200 = (cs_P[:, t + 1] - cs_P[:, t + 1 - 200]) / 200.0
        sma50 = (cs_P[:, t + 1] - cs_P[:, t + 1 - 50]) / 50.0
        trend = np.isfinite(P_t) & np.isfinite(sma200) & np.isfinite(sma50) & (P_t > sma200) & (sma50 > sma200)
        cross = liq & np.isfinite(r5) & np.isfinite(r5_prev) & (r5_prev > -0.05) & (r5 <= -0.05)
        prim_mask = cross & trend
        ctrl_mask = cross
        for mask, target in ((prim_mask, primary), (ctrl_mask, control)):
            idx = np.flatnonzero(mask)
            if len(idx):
                # most negative R5 first; tie stable_id then asset_id
                order = sorted(idx.tolist(), key=lambda i: (float(r5[i]), stable_map.get(int(u_ids[i]), str(tickers[int(u_ids[i])])), int(u_ids[i])))
                target[t] = [int(u_ids[i]) for i in order]
        meta.append({"session": int(t), "date": str(sessions[t]), "liquid_eligible": int(liq.sum()),
                     "crossings": int(ctrl_mask.sum()), "primary_triggered": int(prim_mask.sum()),
                     "uptrend_liquid": int((liq & trend).sum())})
        # Unconditional forward 5-session return among same-day liquid uptrend stocks (diagnostic outcome).
        if t + 5 <= end:
            up_idx = np.flatnonzero(liq & trend & np.isfinite(P_t) & (P_t > 0))
            if len(up_idx):
                fut = P_u[up_idx, t + 5] / P_u[up_idx, t] - 1.0
                fut = fut[np.isfinite(fut)]
                if len(fut):
                    forward_daily_returns.append((t, float(np.mean(fut)), int(len(fut))))
    fw_vals = np.array([x[1] for x in forward_daily_returns], dtype=float)
    fw_summary = {
        "dates": len(fw_vals), "mean_5d_return": float(np.mean(fw_vals)) if len(fw_vals) else None,
        "median_5d_return": float(np.median(fw_vals)) if len(fw_vals) else None,
        "positive_fraction": float(np.mean(fw_vals > 0)) if len(fw_vals) else None,
        "mean_names_per_date": float(np.mean([x[2] for x in forward_daily_returns])) if forward_daily_returns else None,
    }
    return {"study": "AS11", "primary_signals": primary, "control_signals": control, "meta": meta,
            "forward_uptrend_5d_summary": fw_summary, "holding_sessions": 5,
            "universe_size": int(U)}


def build_as13_signals(stock: Mapping[str, Any], elig: pl.DataFrame, config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    du = build_daily_universe(stock, elig)
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    start_date = date.fromisoformat((config or {}).get("dates", {}).get("first_entry_open", "2021-01-04"))
    end_date = date.fromisoformat((config or {}).get("dates", {}).get("end", "2026-12-14"))
    start = s_idx[start_date]; end = s_idx[end_date]
    U = du["U"]; P_u = du["P_u"]; rets = du["rets"]; base_mask = du["base_mask"]
    cs_bad, cs_dv, cs_dvc = du["cs_bad"], du["cs_dv"], du["cs_dvc"]
    closes_u = du["closes_u"]; volumes_u = du["volumes_u"]
    u_ids = du["u_ids"]; tickers = stock["tickers"]
    el = stock["candidates"].filter(pl.col("eligible")).group_by("asset_id").first().select("asset_id", "stable_id")
    stable_map = {int(r["asset_id"]): str(r["stable_id"]) for r in el.iter_rows(named=True)}
    # rolling sums of returns; fill non-finite as zero; eligible windows are finite.
    rfill = np.where(np.isfinite(rets), rets, 0.0)
    r2fill = rfill * rfill
    csR = np.zeros((U, P_u.shape[1] + 1), dtype=np.float64); csR[:, 1:] = np.cumsum(rfill, axis=1)
    csR2 = np.zeros_like(csR); csR2[:, 1:] = np.cumsum(r2fill, axis=1)
    primary = {}; control = {}; meta = []
    for t in range(start, end + 1):
        if t < 61 or t < 20:
            continue
        col = base_mask[:, t]
        if not col.any():
            continue
        hist_ok = (cs_bad[:, t + 1] - cs_bad[:, t + 1 - 253]) == 0 if t >= 252 else np.zeros(U, dtype=bool)
        # For t<252, daily event studies may still have 253 history from monthly universe; require exact 253 only when t>=252.
        if t < 252:
            hist_ok = col.copy()
            # still require 61 returns finite via finite P check
        dvsum = cs_dv[:, t + 1] - cs_dv[:, t + 1 - 20]
        dvcnt = cs_dvc[:, t + 1] - cs_dvc[:, t + 1 - 20]
        adv_ok = (dvcnt == 20) & (dvsum / 20.0 >= 10_000_000.0)
        close_t = closes_u[:, t]; vol_t = volumes_u[:, t]
        liq = col & hist_ok & adv_ok & np.isfinite(close_t) & (close_t >= 5.0) & np.isfinite(vol_t) & (vol_t > 300_000.0)
        if not liq.any():
            continue
        # prior 10/60 return std ending t-1
        sum10 = csR[:, t] - csR[:, t - 10]
        sum210 = csR2[:, t] - csR2[:, t - 10]
        var10 = (sum210 - sum10 * sum10 / 10.0) / 9.0
        std10 = np.sqrt(np.maximum(var10, 0.0))
        sum60 = csR[:, t] - csR[:, t - 60]
        sum260 = csR2[:, t] - csR2[:, t - 60]
        var60 = (sum260 - sum60 * sum60 / 60.0) / 59.0
        std60 = np.sqrt(np.maximum(var60, 0.0))
        daily_ret = rets[:, t]
        P_t = P_u[:, t]
        prev20 = P_u[:, t - 20 : t]
        prev_ok = np.isfinite(prev20).all(axis=1)
        prior_high = np.max(prev20, axis=1)
        high = np.isfinite(P_t) & prev_ok & (P_t > prior_high)
        base_ok = liq & np.isfinite(daily_ret) & (std60 > 0) & np.isfinite(std60) & np.isfinite(std10)
        expansion = base_ok & (daily_ret > 2.0 * std10)
        contraction = expansion & (std10 / np.where(std60 > 0, std60, 1.0) <= 0.60) & high
        ctrl = expansion & high
        score = np.where(base_ok & (std60 > 0), daily_ret / std60, np.nan)
        for mask, target in ((contraction, primary), (ctrl, control)):
            idx = np.flatnonzero(mask & np.isfinite(score))
            if len(idx):
                order = sorted(idx.tolist(), key=lambda i: (-float(score[i]), stable_map.get(int(u_ids[i]), str(tickers[int(u_ids[i])])), int(u_ids[i])))
                target[t] = [int(u_ids[i]) for i in order]
        meta.append({"session": int(t), "date": str(sessions[t]), "liquid_eligible": int(liq.sum()),
                     "contraction_triggered": int(contraction.sum()), "control_triggered": int(ctrl.sum())})
    return {"study": "AS13", "primary_signals": primary, "control_signals": control, "meta": meta,
            "holding_sessions": 10, "universe_size": int(U)}
