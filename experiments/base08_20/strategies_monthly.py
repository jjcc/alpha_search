"""Monthly cross-sectional signal builders for AS08, AS09, AS10, AS12, AS14, AS15 and controls."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import math
from typing import Any, Mapping

import numpy as np
import polars as pl

from .stock_data import attach_sector_labels, historical_sector_coverage, signal_dates


def average_ranks(values: np.ndarray) -> np.ndarray:
    n = len(values)
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(n, dtype=np.float64)
    sorted_v = values[order]
    i = 0
    while i < n:
        j = i + 1
        while j < n and sorted_v[j] == sorted_v[i]:
            j += 1
        ranks[order[i:j]] = (i + 1 + j) / 2.0
        i = j
    return ranks


def percentile_ranks(values: np.ndarray) -> np.ndarray:
    finite = np.isfinite(values)
    out = np.full(len(values), np.nan, dtype=np.float64)
    if finite.sum() == 0:
        return out
    ranks = average_ranks(values[finite])
    out[finite] = ranks / float(finite.sum())
    return out


def proximity_52w_score(window: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Score P[t]/max(P[t-251..t]), most-recent-peak age, and tied-peak flag."""
    w = np.asarray(window, dtype=np.float64)
    if w.ndim == 1:
        w = w[None, :]
    finite = np.isfinite(w).all(axis=1) & (w > 0).all(axis=1)
    score = np.full(len(w), np.nan); age = np.full(len(w), np.nan); tied = np.zeros(len(w), dtype=bool)
    if finite.any():
        ww = w[finite]; mx = ww.max(axis=1)
        score[finite] = ww[:, -1] / mx
        peak_pos = ww.shape[1] - 1 - np.argmax(ww[:, ::-1], axis=1)
        age[finite] = (ww.shape[1] - 1) - peak_pos
        tied[finite] = (ww == mx[:, None]).sum(axis=1) > 1
    return score, age, tied


def acceleration_score(p_t: np.ndarray, p_21: np.ndarray, p_42: np.ndarray) -> np.ndarray:
    p_t = np.asarray(p_t, dtype=np.float64); p_21 = np.asarray(p_21, dtype=np.float64); p_42 = np.asarray(p_42, dtype=np.float64)
    out = np.full(len(p_t), np.nan)
    ok = np.isfinite(p_t) & np.isfinite(p_21) & np.isfinite(p_42) & (p_t > 0) & (p_21 > 0) & (p_42 > 0)
    out[ok] = np.log(p_t[ok] / p_21[ok]) - np.log(p_21[ok] / p_42[ok])
    return out


def two_factor_residual_scores(y_est: np.ndarray, x1_est: np.ndarray, x2_est: np.ndarray,
                               y_score: np.ndarray, x1_score: np.ndarray, x2_score: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    y_est = np.asarray(y_est, dtype=np.float64); x1_est = np.asarray(x1_est, dtype=np.float64); x2_est = np.asarray(x2_est, dtype=np.float64)
    y_score = np.asarray(y_score, dtype=np.float64); x1_score = np.asarray(x1_score, dtype=np.float64); x2_score = np.asarray(x2_score, dtype=np.float64)
    X = np.column_stack([np.ones(len(x1_est)), x1_est, x2_est])
    scores = np.full(len(y_est), np.nan); b1 = np.full(len(y_est), np.nan); b2 = np.full(len(y_est), np.nan)
    if np.isfinite(X).all() and np.isfinite(x1_score).all() and np.isfinite(x2_score).all() and np.linalg.matrix_rank(X) == 3:
        valid = np.isfinite(y_est).all(axis=1) & np.isfinite(y_score).all(axis=1)
        if valid.any():
            coef = np.linalg.lstsq(X, y_est[valid].T, rcond=None)[0]
            pred = coef[0][None, :] + coef[1][None, :] * x1_score[:, None] + coef[2][None, :] * x2_score[:, None]
            scores[valid] = (y_score[valid].T - pred).sum(axis=0)
            b1[valid] = coef[1]; b2[valid] = coef[2]
    return scores, b1, b2


def market_only_residual_scores(y_est: np.ndarray, x_est: np.ndarray, y_score: np.ndarray, x_score: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """OLS with intercept on estimation window; sum out-of-estimation residuals. Shapes assets x time."""
    y_est = np.asarray(y_est, dtype=np.float64); x_est = np.asarray(x_est, dtype=np.float64)
    y_score = np.asarray(y_score, dtype=np.float64); x_score = np.asarray(x_score, dtype=np.float64)
    X = np.column_stack([np.ones(len(x_est)), x_est])
    scores = np.full(len(y_est), np.nan); betas = np.full(len(y_est), np.nan)
    if np.isfinite(X).all() and np.isfinite(x_score).all() and np.linalg.matrix_rank(X) == 2:
        valid = np.isfinite(y_est).all(axis=1) & np.isfinite(y_score).all(axis=1)
        if valid.any():
            coef = np.linalg.lstsq(X, y_est[valid].T, rcond=None)[0]
            pred = coef[0][None, :] + coef[1][None, :] * x_score[:, None]
            scores[valid] = (y_score[valid].T - pred).sum(axis=0)
            betas[valid] = coef[1]
    return scores, betas


def _top_schedule(df: pl.DataFrame, score_col: str, *, top_n: int = 100, ascending: bool = False) -> tuple[list[int], pl.DataFrame]:
    if df.height == 0:
        return [], df.head(0)
    d = df.filter(pl.col(score_col).is_not_null() & pl.col(score_col).is_finite())
    d = d.sort([score_col, "stable_id", "asset_id"], descending=[not ascending, False, False])
    return [int(x) for x in d.head(top_n)["asset_id"].to_list()], d


def _base_elig(stock: Mapping[str, Any]) -> pl.DataFrame:
    return stock["candidates"].filter(pl.col("eligible")).sort(["signal_date", "asset_id"])


def _asset_p(stock: Mapping[str, Any], asset_ids: np.ndarray, session_idx: int) -> np.ndarray:
    ids = np.asarray(asset_ids, dtype=np.int64)
    return np.asarray(stock["P"][ids, session_idx], dtype=np.float64)


def _price_return(stock: Mapping[str, Any], asset_ids: np.ndarray, si: int, k: int) -> np.ndarray:
    if si - k < 0:
        return np.full(len(asset_ids), np.nan)
    a = np.asarray(stock["P"][np.asarray(asset_ids, dtype=np.int64), si], dtype=np.float64)
    b = np.asarray(stock["P"][np.asarray(asset_ids, dtype=np.int64), si - k], dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where((np.isfinite(a) & np.isfinite(b) & (a > 0) & (b > 0)), a / b - 1.0, np.nan)


def add_common_score_columns(stock: Mapping[str, Any], elig: pl.DataFrame) -> pl.DataFrame:
    s_idx = stock["s_idx"]
    out_parts = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        si = s_idx.get(sd[0])
        if si is None:
            continue
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        r21 = _price_return(stock, ids, si, 21)
        r63 = _price_return(stock, ids, si, 63)
        r126 = _price_return(stock, ids, si, 126)
        r252 = _price_return(stock, ids, si, 252)
        p_t21 = np.asarray(stock["P"][ids, si - 21], dtype=float) if si >= 21 else np.full(len(ids), np.nan)
        p_t126 = np.asarray(stock["P"][ids, si - 126], dtype=float) if si >= 126 else np.full(len(ids), np.nan)
        p_t252 = np.asarray(stock["P"][ids, si - 252], dtype=float) if si >= 252 else np.full(len(ids), np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            mom121 = np.where(np.isfinite(p_t21) & np.isfinite(p_t252) & (p_t252 > 0), p_t21 / p_t252 - 1.0, np.nan)
            mom61 = np.where(np.isfinite(p_t21) & np.isfinite(p_t126) & (p_t126 > 0), p_t21 / p_t126 - 1.0, np.nan)
        dm = grp.with_columns([
            pl.Series("R21", r21), pl.Series("R63", r63), pl.Series("R126", r126), pl.Series("R252", r252),
            pl.Series("mom_12_1", mom121), pl.Series("mom_6_1", mom61),
        ])
        out_parts.append(dm)
    return pl.concat(out_parts).sort(["signal_date", "asset_id"]) if out_parts else elig.head(0)


def local_control_schedule(elig: pl.DataFrame, top_n: int = 100) -> tuple[dict[date, list[int]], dict[str, Any]]:
    schedule = {}
    selected = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        ids, ranked = _top_schedule(grp, "avg_dollar_volume_20d", top_n=top_n)
        schedule[sd[0]] = ids
        selected.extend(ranked.head(top_n)["asset_id"].to_list())
    return schedule, {"selected_count": len(selected)}


def controls_for_returns(elig: pl.DataFrame, score_col: str, *, top_n: int = 100) -> dict[date, list[int]]:
    sched = {}
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        ids, _ = _top_schedule(grp, score_col, top_n=top_n)
        sched[sd[0]] = ids
    return sched


def build_as10(stock: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    s_idx = stock["s_idx"]
    sched = {}
    meta_rows = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        si = s_idx.get(sd[0])
        if si is None or si < 251:
            continue
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        window = np.asarray(stock["P"][ids, si - 251 : si + 1], dtype=np.float64)
        finite = np.isfinite(window).all(axis=1) & (window > 0).all(axis=1)
        score, age, tie_flag = proximity_52w_score(window)
        # use signal_date Date value
        grp2 = grp.drop([c for c in ("R252",) if c in grp.columns])
        d = grp2.with_columns([
            pl.Series("score", score), pl.Series("peak_age_sessions", age), pl.Series("peak_tie", tie_flag),
            pl.Series("R252", _price_return(stock, ids, si, 252)),
        ])
        top_ids, ranked = _top_schedule(d, "score", top_n=100)
        sched[sd[0]] = top_ids
        meta_rows.append({
            "signal_date": str(sd[0]), "eligible": int(d.height), "valid": int(finite.sum()),
            "selected": len(top_ids), "mean_peak_age_selected": float(np.mean([age[ids.tolist().index(int(i))] for i in top_ids if int(i) in set(ids.tolist())])) if top_ids else None,
            "tied_peak_scores_valid": int(tie_flag.sum()),
        })
    control = controls_for_returns(elig, "R252", top_n=100)
    return {"name": "PRIMARY", "schedule": sched, "control_schedule": control, "meta": meta_rows, "description": "52-week high proximity P[t]/max(P[t-251..t])"}


def build_as12(stock: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    s_idx = stock["s_idx"]
    sched = {}
    meta = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        si = s_idx.get(sd[0])
        if si is None or si < 252:
            continue
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        r21 = _price_return(stock, ids, si, 21)
        r63 = _price_return(stock, ids, si, 63)
        r126 = _price_return(stock, ids, si, 126)
        with np.errstate(divide="ignore", invalid="ignore"):
            mom121 = np.where(
                (np.asarray(stock["P"][ids, si - 21], dtype=float) > 0) & (np.asarray(stock["P"][ids, si - 252], dtype=float) > 0),
                np.asarray(stock["P"][ids, si - 21], dtype=float) / np.asarray(stock["P"][ids, si - 252], dtype=float) - 1.0, np.nan,
            )
        p21 = percentile_ranks(r21); p63 = percentile_ranks(r63); p126 = percentile_ranks(r126); p121 = percentile_ranks(mom121)
        valid = np.isfinite(p21) & np.isfinite(p63) & np.isfinite(p126) & np.isfinite(p121)
        score = np.where(valid, (p21 + p63 + p126 + p121) / 4.0, np.nan)
        disp = np.where(valid, np.nanmax(np.vstack([p21, p63, p126, p121]), axis=0) - np.nanmin(np.vstack([p21, p63, p126, p121]), axis=0), np.nan)
        grp2 = grp.drop([c for c in ("mom_12_1",) if c in grp.columns])
        d = grp2.with_columns([pl.Series("score", score), pl.Series("rank_dispersion", disp), pl.Series("mom_12_1", mom121)])
        top_ids, ranked = _top_schedule(d, "score", top_n=100)
        sched[sd[0]] = top_ids
        meta.append({
            "signal_date": str(sd[0]), "eligible": int(d.height), "valid_ranks": int(valid.sum()),
            "selected": len(top_ids),
            "mean_component_rank_dispersion_selected": float(np.nanmean(disp[np.isin(ids, top_ids)])) if top_ids else None,
        })
    control = controls_for_returns(elig, "mom_12_1", top_n=100)
    return {"name": "PRIMARY", "schedule": sched, "control_schedule": control, "meta": meta, "description": "Multi-horizon percentile-rank average of R21, R63, R126, 12-1"}


def build_as14(stock: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    s_idx = stock["s_idx"]
    sdates = sorted(elig["signal_date"].unique().to_list())
    # Precompute R63 and SPY R63 by signal.
    spy_p = np.asarray(stock["P"][int(stock["spy_asset"])], dtype=float)
    per_date = {}
    for sd in sdates:
        si = s_idx.get(sd)
        grp = elig.filter(pl.col("signal_date") == sd)
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        r63 = _price_return(stock, ids, si, 63)
        spy_r63 = float(spy_p[si] / spy_p[si - 63] - 1.0) if si is not None and si >= 63 and np.isfinite(spy_p[si]) and np.isfinite(spy_p[si - 63]) and spy_p[si - 63] > 0 else np.nan
        excess = r63 - spy_r63 if np.isfinite(spy_r63) else np.full_like(r63, np.nan)
        pct = percentile_ranks(excess)
        per_date[sd] = {"ids": ids, "pct": pct, "r63": r63, "spy_r63": spy_r63, "ticker": grp["ticker"].to_list(), "stable_id": grp["stable_id"].to_list()}
    sched = {}
    control_current = {}
    control_count = {}
    meta = []
    unavailable_prior = 0
    new_listings = 0
    for j in range(1, len(sdates)):
        sd = sdates[j]; prev_sd = sdates[j - 1]
        cur = per_date[sd]; prev = per_date[prev_sd]
        si = s_idx.get(sd)
        if si is None or si < 63:
            continue
        prev_map = {int(a): float(p) for a, p in zip(prev["ids"], prev["pct"]) if np.isfinite(p)}
        valid_cur = np.isfinite(cur["pct"]) & np.isfinite(cur["r63"])
        rows = []
        for idx, a in enumerate(cur["ids"]):
            if not valid_cur[idx]:
                continue
            a = int(a)
            if a not in prev_map:
                unavailable_prior += 1
                # check whether asset existed in prior eligible without R63 rank
                if a not in set(int(x) for x in prev["ids"]):
                    new_listings += 1
                continue
            cp = float(cur["pct"][idx]); pp = float(prev_map[a])
            gain = cp - pp
            if cp >= 0.80 and pp < 0.60:
                rows.append({"asset_id": a, "score": gain, "current_pct": cp, "prior_pct": pp, "ticker": cur["ticker"][idx], "stable_id": cur["stable_id"][idx], "r63": float(cur["r63"][idx])})
        if rows:
            df = pl.DataFrame(rows).sort(["score", "stable_id", "asset_id"], descending=[True, False, False])
            sel = df.head(100)
            sched[sd] = [int(x) for x in sel["asset_id"].to_list()]
        else:
            df = pl.DataFrame(schema={"asset_id": pl.Int64, "score": pl.Float64, "current_pct": pl.Float64, "prior_pct": pl.Float64, "ticker": pl.Utf8, "stable_id": pl.Utf8, "r63": pl.Float64})
            sched[sd] = []
        # current strength control on same two-date support (names with both ranks)
        support_rows = []
        for idx, a in enumerate(cur["ids"]):
            a = int(a)
            if valid_cur[idx] and a in prev_map:
                support_rows.append({"asset_id": a, "score": float(cur["r63"][idx]), "stable_id": cur["stable_id"][idx]})
        if support_rows:
            sdf = pl.DataFrame(support_rows).sort(["score", "stable_id", "asset_id"], descending=[True, False, False])
            control_current[sd] = [int(x) for x in sdf.head(100)["asset_id"].to_list()]
            n_count = len(sched[sd])
            control_count[sd] = [int(x) for x in sdf.head(n_count)["asset_id"].to_list()] if n_count > 0 else []
        else:
            control_current[sd] = []
            control_count[sd] = []
        meta.append({
            "signal_date": str(sd), "prior_signal_date": str(prev_sd), "eligible_current": int(len(cur["ids"])),
            "support_two_dates": int(len(support_rows)), "qualifiers": int(len(rows)),
            "selected": int(len(sched[sd])), "spy_r63": cur["spy_r63"],
        })
    return {
        "name": "PRIMARY", "schedule": sched,
        "controls": {"current_strength_same_support": control_current, "count_matched_current_strength": control_count},
        "meta": meta, "unavailable_prior_rank_observations": unavailable_prior, "new_listing_observations": new_listings,
        "description": "R63 percentile emergence: current >=80th, prior <60th, ranked by percentile gain",
    }


def build_as15(stock: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    s_idx = stock["s_idx"]
    sched = {}; bottom = {}; meta = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        si = s_idx.get(sd[0])
        if si is None or si < 42:
            continue
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        p_t = np.asarray(stock["P"][ids, si], dtype=float)
        p_21 = np.asarray(stock["P"][ids, si - 21], dtype=float)
        p_42 = np.asarray(stock["P"][ids, si - 42], dtype=float)
        valid = np.isfinite(p_t) & np.isfinite(p_21) & np.isfinite(p_42) & (p_t > 0) & (p_21 > 0) & (p_42 > 0)
        score = np.full(len(ids), np.nan)
        r1 = np.full(len(ids), np.nan); r2 = np.full(len(ids), np.nan)
        if valid.any():
            r1[valid] = p_t[valid] / p_21[valid] - 1.0
            r2[valid] = p_21[valid] / p_42[valid] - 1.0
            score = acceleration_score(p_t, p_21, p_42)
        d = grp.with_columns([pl.Series("score", score), pl.Series("recent_ret", r1), pl.Series("prior_ret", r2)])
        top_ids, ranked = _top_schedule(d, "score", top_n=100)
        sched[sd[0]] = top_ids
        d_bot = d.filter(pl.col("score").is_not_null()).sort(["score", "stable_id", "asset_id"], descending=[False, False, False])
        bottom[sd[0]] = [int(x) for x in d_bot.head(100)["asset_id"].to_list()]
        top_rows = d.filter(pl.col("asset_id").is_in(top_ids))
        meta.append({
            "signal_date": str(sd[0]), "eligible": int(d.height), "valid": int(valid.sum()), "selected": len(top_ids),
            "selected_neg_to_pos": int(((top_rows["prior_ret"] <= 0) & (top_rows["recent_ret"] > 0)).sum()) if top_rows.height else 0,
            "selected_pos_to_pos": int(((top_rows["prior_ret"] > 0) & (top_rows["recent_ret"] > 0)).sum()) if top_rows.height else 0,
        })
    control = controls_for_returns(elig, "R21", top_n=100)
    return {"name": "PRIMARY", "schedule": sched, "control_schedule": control, "bottom100_schedule": bottom, "meta": meta, "description": "Momentum acceleration log(Pt/Pt-21)-log(Pt-21/Pt-42)"}


def build_as10_as_52w(stock, elig):
    return build_as10(stock, elig)


def build_as08_sic_diagnostic(stock: Mapping[str, Any], labels: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    lab = labels["labels"]
    s_idx = stock["s_idx"]
    sched = {}
    meta = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        si = s_idx.get(sd[0])
        if si is None or si < 126:
            continue
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        r126 = _price_return(stock, ids, si, 126)
        # join labels on exact signal date by cik, ticker fallback via simple dict
        sig_date = sd[0]
        lsub = lab.filter(pl.col("as_of_date") == sig_date)
        if lsub.height == 0:
            # latest available label snapshot <= signal date
            lsub = lab.filter(pl.col("as_of_date") <= sig_date).sort("as_of_date").tail(1)
        cik_map = {str(r["cik"]): r.get("sic") for r in lsub.iter_rows(named=True) if r.get("cik") is not None}
        tick_map = {str(r["ticker"]): r.get("sic") for r in lsub.iter_rows(named=True)}
        ciks = grp["cik"].to_list(); tickers = grp["ticker"].to_list()
        sics = []
        for c, tk in zip(ciks, tickers):
            s = cik_map.get(str(c)) if c is not None else None
            if s is None:
                s = tick_map.get(str(tk))
            sics.append(str(s) if s is not None else None)
        # valid R126 and sic
        by_sic = defaultdict(list)
        for i, sic in enumerate(sics):
            if sic is not None and np.isfinite(r126[i]):
                by_sic[sic].append(i)
        peer_score = np.full(len(ids), np.nan)
        supported = 0
        for sic, idxs in by_sic.items():
            n = len(idxs)
            if n - 1 < 20:
                continue
            vals = r126[idxs]
            total = float(np.sum(vals))
            for pos, i in enumerate(idxs):
                peer_mean = (total - float(vals[pos])) / (n - 1)
                peer_score[i] = float(vals[pos] - peer_mean)
                supported += 1
        d = grp.with_columns([pl.Series("score", peer_score), pl.Series("R126", r126), pl.Series("sic", sics)])
        top_ids, _ = _top_schedule(d, "score", top_n=100)
        sched[sd[0]] = top_ids
        meta.append({
            "signal_date": str(sd[0]), "eligible": int(d.height),
            "sic_supported": int(supported), "sic_coverage": float(supported / max(1, d.height)),
            "selected": len(top_ids),
        })
    return {"name": "SIC_PEER_INDUSTRY_DIAGNOSTIC", "schedule": sched, "meta": meta, "description": "SIC peer-industry relative R126 diagnostic (>=20 other peers)"}


def build_as09_market_only_diagnostic(stock: Mapping[str, Any], elig: pl.DataFrame) -> dict[str, Any]:
    s_idx = stock["s_idx"]
    P = stock["P"]
    A, T = P.shape
    rets = np.full((A, T), np.nan, dtype=np.float64)
    prev = P[:, :-1]
    cur = P[:, 1:]
    with np.errstate(divide="ignore", invalid="ignore"):
        rets[:, 1:] = np.where((np.isfinite(prev) & np.isfinite(cur) & (prev > 0) & (cur > 0)), cur / prev - 1.0, np.nan)
    spy = int(stock["spy_asset"])
    sched = {}
    raw_r63_sched = {}
    meta = []
    excluded_counts = []
    beta_means = []
    for sd, grp in elig.group_by("signal_date", maintain_order=True):
        si = s_idx.get(sd[0])
        if si is None or si - 188 < 1:
            continue
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        est_cols = slice(si - 188, si - 62)   # 126 returns t-188..t-63
        score_cols = slice(si - 62, si + 1)    # 63 returns t-62..t
        x_est = rets[spy, est_cols]
        x_score = rets[spy, score_cols]
        y_est = rets[ids, est_cols]
        y_score = rets[ids, score_cols]
        X = np.column_stack([np.ones(126), x_est])
        full_rank = bool(np.linalg.matrix_rank(X) == 2 and np.isfinite(X).all())
        score = np.full(len(ids), np.nan)
        if full_rank and np.isfinite(x_score).all():
            valid_asset = np.isfinite(y_est).all(axis=1) & np.isfinite(y_score).all(axis=1)
            if valid_asset.any():
                XtX_inv = np.linalg.pinv(X.T @ X)
                coef = XtX_inv @ (X.T @ y_est[valid_asset].T)  # 2 x nvalid
                pred = coef[0][None, :] + coef[1][None, :] * x_score[:, None]
                resid = y_score[valid_asset].T - pred
                score[valid_asset] = resid.sum(axis=0)
                beta_means.append(float(np.mean(coef[1])))
        grp2 = grp.drop([c for c in ("R63",) if c in grp.columns])
        d = grp2.with_columns([
            pl.Series("score", score),
            pl.Series("R63", _price_return(stock, ids, si, 63)),
        ])
        top_ids, _ = _top_schedule(d, "score", top_n=100)
        sched[sd[0]] = top_ids
        if np.isfinite(score).any():
            dsup = d.filter(pl.col("score").is_not_null() & pl.col("R63").is_not_null())
            raw_ids, _ = _top_schedule(dsup, "R63", top_n=100)
            raw_r63_sched[sd[0]] = raw_ids
        else:
            raw_r63_sched[sd[0]] = []
        meta.append({"signal_date": str(sd[0]), "eligible": int(d.height), "valid": int(np.isfinite(score).sum()), "selected": len(top_ids), "full_rank": full_rank})
    return {"name": "MARKET_ONLY_DIAGNOSTIC", "schedule": sched, "raw_r63_support_control": raw_r63_sched,
            "meta": meta, "mean_market_beta": float(np.mean(beta_means)) if beta_means else None,
            "description": "Single-factor SPY residual momentum diagnostic (126-day fit ending t-63; 63-day residual sum)"}


def build_sector_mapping_report(config, stock, labels, elig) -> dict[str, Any]:
    joined = attach_sector_labels(elig, labels["labels"])
    cov = historical_sector_coverage(joined)
    cov["manifest"] = labels["manifest"]
    cov["admissible_primary"] = False
    cov["reason"] = "Only a present-day Stocknear label snapshot (2026-11-10) propagated over historical SEC SIC spans is available; no true dated issuer-to-sector assignment available by each decision date."
    return cov
