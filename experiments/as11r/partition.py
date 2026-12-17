"""AS11R Step 3: partition AS11 events by signal selection and funding outcome."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import jsonable


def _primary_funding_category(status: str) -> str:
    if status == "filled":
        return "funded"
    if status == "skipped_full":
        return "skipped_for_capacity"
    if status == "skipped_held":
        return "already_held"
    if status in {"skipped_missing_open", "skipped_insufficient_cash", "skipped_exit_past_end", "skipped_missing_signal_price", ""}:
        return "untradeable"
    return "untradeable"


def _date_weighted_mean(sessions: np.ndarray, mask: np.ndarray, values: np.ndarray) -> tuple[float | None, int]:
    if not np.any(mask):
        return None, 0
    ss = sessions[mask]; vv = values[mask]
    ok = np.isfinite(vv)
    if not np.any(ok):
        return None, 0
    ss = ss[ok]; vv = vv[ok]
    _, inv = np.unique(ss, return_inverse=True)
    sums = np.bincount(inv, weights=vv)
    counts = np.bincount(inv)
    dm = sums / counts
    return float(np.mean(dm)), int(len(dm))


def _tail_mean(values: np.ndarray, frac: float = 0.05) -> float | None:
    vv = np.sort(values[np.isfinite(values)])
    if not len(vv):
        return None
    k = max(1, int(np.ceil(len(vv) * frac)))
    return float(np.mean(vv[:k]))


def _group_stats(mask: np.ndarray, *, sessions: np.ndarray, window: np.ndarray,
                 missing_entry: np.ndarray, missing_exit: np.ndarray,
                 gross: np.ndarray, net: np.ndarray, excess: np.ndarray,
                 gross_zero: np.ndarray, net_zero: np.ndarray, excess_zero: np.ndarray,
                 r5: np.ndarray) -> dict[str, Any]:
    total = int(np.sum(mask))
    om = mask & window
    n_out = int(np.sum(om))
    if n_out == 0:
        return {"count_signals_total": total, "count_outcome_available": 0,
                "past_end_or_no_window_count": int(total - n_out)}
    me = missing_entry[om]; mx = missing_exit[om]
    net_v = net[om]; gross_v = gross[om]; ex_v = excess[om]
    netz = net_zero[om]; grossz = gross_zero[om]; exz = excess_zero[om]
    pos = net_v > 0
    date_net, n_dates = _date_weighted_mean(sessions, om, net)
    date_ex, _ = _date_weighted_mean(sessions, om, excess)
    date_netz, _ = _date_weighted_mean(sessions, om, net_zero)
    date_exz, _ = _date_weighted_mean(sessions, om, excess_zero)
    date_gross, _ = _date_weighted_mean(sessions, om, gross)
    return {
        "count_signals_total": total, "count_outcome_available": n_out,
        "past_end_or_no_window_count": int(total - n_out),
        "missing_entry_count": int(np.sum(me)), "missing_entry_fraction": float(np.mean(me)),
        "missing_exit_count": int(np.sum(mx)), "missing_exit_fraction": float(np.mean(mx)),
        "mean_trigger_r5": float(np.nanmean(r5[om])) if np.any(np.isfinite(r5[om])) else None,
        "event_mean_gross_carry": float(np.mean(gross_v)),
        "event_mean_net_carry": float(np.mean(net_v)),
        "event_median_net_carry": float(np.median(net_v)),
        "event_p5_net_carry": float(np.percentile(net_v, 5)),
        "event_worst_net_carry": float(np.min(net_v)),
        "event_tail_loss_mean_worst5pct_carry": _tail_mean(net_v),
        "event_mean_net_excess_carry": float(np.nanmean(ex_v)) if np.any(np.isfinite(ex_v)) else None,
        "event_mean_gross_zero": float(np.mean(grossz)),
        "event_mean_net_zero": float(np.mean(netz)),
        "event_median_net_zero": float(np.median(netz)),
        "event_p5_net_zero": float(np.percentile(netz, 5)),
        "event_worst_net_zero": float(np.min(netz)),
        "event_tail_loss_mean_worst5pct_zero": _tail_mean(netz),
        "event_mean_net_excess_zero": float(np.nanmean(exz)) if np.any(np.isfinite(exz)) else None,
        "date_equal_mean_gross_carry": date_gross,
        "date_equal_mean_net_carry": date_net,
        "date_equal_mean_net_excess_carry": date_ex,
        "date_equal_mean_net_zero": date_netz,
        "date_equal_mean_net_excess_zero": date_exz,
        "n_dates": n_dates,
        "positive_net_count_carry": int(np.sum(pos)),
        "positive_net_fraction_carry": float(np.mean(pos)),
        "positive_net_sum_carry": float(np.sum(net_v[pos])),
        "positive_net_mean_conditional_carry": float(np.mean(net_v[pos])) if np.any(pos) else None,
    }


def _date_group_means(sessions: np.ndarray, window: np.ndarray, mask: np.ndarray, values: np.ndarray) -> dict[int, float]:
    out: dict[int, float] = {}
    m = mask & window & np.isfinite(values)
    if not np.any(m):
        return out
    for s in np.unique(sessions[m]):
        sel = m & (sessions == s)
        out[int(s)] = float(np.mean(values[sel]))
    return out


def _paired_date_compare(sessions: np.ndarray, window: np.ndarray,
                         mask_a: np.ndarray, mask_b: np.ndarray, values: np.ndarray) -> dict[str, Any]:
    ma = _date_group_means(sessions, window, mask_a, values)
    mb = _date_group_means(sessions, window, mask_b, values)
    common = sorted(set(ma) & set(mb))
    if not common:
        return {"n_dates_both": 0}
    a = np.array([ma[d] for d in common], dtype=float)
    b = np.array([mb[d] for d in common], dtype=float)
    diff = a - b
    ev_a = values[mask_a & window & np.isfinite(values)]
    ev_b = values[mask_b & window & np.isfinite(values)]
    return {
        "n_dates_both": len(common),
        "group_a_event_mean": float(np.mean(ev_a)) if len(ev_a) else None,
        "group_b_event_mean": float(np.mean(ev_b)) if len(ev_b) else None,
        "event_mean_difference_a_minus_b": float(np.mean(ev_a) - np.mean(ev_b)) if len(ev_a) and len(ev_b) else None,
        "group_a_date_mean": float(np.mean(a)), "group_b_date_mean": float(np.mean(b)),
        "date_mean_difference_a_minus_b": float(np.mean(diff)),
        "date_median_difference_a_minus_b": float(np.median(diff)),
        "date_fraction_a_gt_b": float(np.mean(diff > 0)),
        "date_min_difference": float(np.min(diff)),
        "date_max_difference": float(np.max(diff)),
    }


def step3_partition(ctx: Mapping[str, Any], cfg: Mapping[str, Any], opp_as11_eval: Mapping[str, Any],
                    log: Any) -> dict[str, Any]:
    stock = ctx["stock"]
    fctx = ctx["AS11"]
    ev = opp_as11_eval
    primary_log = fctx["primary_log"]
    control_log = fctx["control_log"]
    sessions = np.asarray(ev["signal_session"], dtype=np.int64)
    assets = np.asarray(ev["asset_id"], dtype=np.int64)
    n = len(sessions)
    # Primary status lookup from frozen primary signal log.
    prim_status = {}
    for r in primary_log.iter_rows(named=True):
        prim_status[(int(r["signal_session"]), int(r["asset_id"]))] = str(r["status"])
    control_keys = set(zip(sessions.tolist(), assets.tolist()))
    missing_primary_in_control = [k for k in prim_status if k not in control_keys]
    is_primary = np.zeros(n, dtype=bool)
    primary_status_arr = np.array([""] * n, dtype=object)
    for i in range(n):
        k = (int(sessions[i]), int(assets[i]))
        if k in prim_status:
            is_primary[i] = True
            primary_status_arr[i] = prim_status[k]
    funding_cat = np.array([_primary_funding_category(str(s)) if is_primary[i] else "not_primary"
                            for i, s in enumerate(primary_status_arr)], dtype=object)
    signal_group = np.where(is_primary, "uptrend_qualified", "other_qualifying_decline")
    # Trigger decline R5 from frozen split-consistent close matrix.
    P = np.asarray(stock["P"], dtype=np.float64)
    t5 = sessions - 5
    valid5 = t5 >= 0
    r5 = np.full(n, np.nan)
    r5[valid5] = P[assets[valid5], sessions[valid5]] / P[assets[valid5], t5[valid5]] - 1.0
    # Fixed within-date quintile across all unfiltered trigger events on each signal date,
    # sorted deepest decline (most negative R5) first, using stable tie break asset_id.
    quintile = np.zeros(n, dtype=np.int8)
    for s in np.unique(sessions):
        idx = np.where(sessions == s)[0]
        order = idx[np.lexsort((assets[idx], r5[idx]))]
        k = len(order)
        for pos, i in enumerate(order):
            quintile[i] = np.int8(min(4, int(5 * pos // k)) + 1)
    # Masks.
    window = np.asarray(ev["window_ok"], dtype=bool)
    missing_entry = np.asarray(ev["open_missing_entry"], dtype=bool)
    missing_exit = np.asarray(ev["open_missing_exit"], dtype=bool)
    gross_c = np.asarray(ev["final_carry_gross"], dtype=float)
    net_c = np.asarray(ev["final_carry_net"], dtype=float)
    ex_c = np.asarray(ev["final_carry_excess"], dtype=float)
    gross_z = np.asarray(ev["final_zero_gross"], dtype=float)
    net_z = np.asarray(ev["final_zero_net"], dtype=float)
    ex_z = np.asarray(ev["final_zero_excess"], dtype=float)
    # Event-level evidence table (write compact selected columns).
    signal_dates = ev.get("signal_date", [""] * n)
    session_to_date = {}
    for s, d in zip(sessions.tolist(), signal_dates):
        session_to_date[int(s)] = str(d)
    event_df = pl.DataFrame({
        "signal_session": sessions, "signal_date": [str(d) for d in signal_dates],
        "asset_id": assets, "ticker": ev["ticker"], "rank": ev["rank"],
        "is_primary": is_primary, "signal_group": signal_group,
        "primary_status": primary_status_arr, "funding_category": funding_cat,
        "trigger_r5": r5, "decline_quintile": quintile, "window_ok": window,
        "missing_entry": missing_entry, "missing_exit": missing_exit,
        "gross_carry": gross_c, "net_carry": net_c, "net_excess_carry": ex_c,
        "gross_zero": gross_z, "net_zero": net_z, "net_excess_zero": ex_z,
    })
    # Stats by partition group.
    groups = {
        "all_unfiltered": np.ones(n, dtype=bool),
        "uptrend_qualified": is_primary,
        "other_qualifying_decline": ~is_primary,
        "funded": is_primary & (funding_cat == "funded"),
        "skipped_for_capacity": is_primary & (funding_cat == "skipped_for_capacity"),
        "already_held": is_primary & (funding_cat == "already_held"),
        "untradeable": is_primary & (funding_cat == "untradeable"),
    }
    stats_rows = []
    for name, mask in groups.items():
        st = _group_stats(mask, sessions=sessions, window=window, missing_entry=missing_entry,
                          missing_exit=missing_exit, gross=gross_c, net=net_c, excess=ex_c,
                          gross_zero=gross_z, net_zero=net_z, excess_zero=ex_z, r5=r5)
        stats_rows.append({"group": name, **st})
        # Additional control-account statuses for other declines (descriptive only).
    # Primary per-date partitions.
    date_rows = []
    for s in np.unique(sessions):
        m = sessions == s
        mp = m & is_primary
        date_rows.append({
            "signal_session": int(s), "signal_date": session_to_date.get(int(s), ""),
            "total_unfiltered_triggers": int(np.sum(m)),
            "uptrend_qualified": int(np.sum(mp)),
            "other_qualifying_declines": int(np.sum(m & (~is_primary))),
            "funded": int(np.sum(mp & (funding_cat == "funded"))),
            "skipped_for_capacity": int(np.sum(mp & (funding_cat == "skipped_for_capacity"))),
            "already_held": int(np.sum(mp & (funding_cat == "already_held"))),
            "untradeable": int(np.sum(mp & (funding_cat == "untradeable"))),
            "missing_entry": int(np.sum(m & window & missing_entry)),
            "missing_exit": int(np.sum(m & window & missing_exit)),
            "past_end_or_no_window": int(np.sum(m & (~window))),
        })
    # Paired date comparisons: accepted vs rejected on dates with both groups.
    pairs = [
        ("funded_vs_skipped_capacity", groups["funded"], groups["skipped_for_capacity"]),
        ("funded_vs_other_qualifying_decline", groups["funded"], groups["other_qualifying_decline"]),
        ("uptrend_qualified_vs_other_qualifying_decline", groups["uptrend_qualified"], groups["other_qualifying_decline"]),
        ("skipped_capacity_vs_other_qualifying_decline", groups["skipped_for_capacity"], groups["other_qualifying_decline"]),
    ]
    paired_rows = []
    metrics = {"net_carry": net_c, "gross_carry": gross_c, "net_excess_carry": ex_c,
               "net_zero": net_z, "net_excess_zero": ex_z}
    for pname, ma, mb in pairs:
        for mname, vals in metrics.items():
            r = _paired_date_compare(sessions, window, ma, mb, vals)
            paired_rows.append({"pair": pname, "metric": mname, **r})
    # Quintile analysis.
    quintile_rows = []
    for q in range(1, 6):
        qm = quintile == q
        for gname, gmask in groups.items():
            st = _group_stats(qm & gmask, sessions=sessions, window=window,
                              missing_entry=missing_entry, missing_exit=missing_exit,
                              gross=gross_c, net=net_c, excess=ex_c, gross_zero=gross_z,
                              net_zero=net_z, excess_zero=ex_z, r5=r5)
            quintile_rows.append({"quintile_deepest_1_to_mildest_5": q, "group": gname, **st})
    # Within-quintile uptrend vs other date-paired comparison.
    quintile_paired = []
    for q in range(1, 6):
        qm = quintile == q
        for mname, vals in (("net_carry", net_c), ("net_excess_carry", ex_c)):
            r = _paired_date_compare(sessions, window, qm & groups["uptrend_qualified"],
                                     qm & groups["other_qualifying_decline"], vals)
            quintile_paired.append({"quintile": q, "metric": mname, **r})
    out = {
        "event_count": int(n), "primary_in_control_count": int(is_primary.sum()),
        "missing_primary_keys_not_in_control": len(missing_primary_in_control),
        "primary_subset_of_control": len(missing_primary_in_control) == 0,
        "stats_rows": stats_rows, "paired_rows": paired_rows,
        "quintile_rows": quintile_rows, "quintile_paired_rows": quintile_paired,
        "date_rows": date_rows,
        "event_columns": event_df.columns,
        "event_df": event_df,
    }
    log.log(f"AS11R Step3: events={n}, primary={int(is_primary.sum())}, "
            f"funded={int(groups['funded'].sum())}, capacity={int(groups['skipped_for_capacity'].sum())}, "
            f"held={int(groups['already_held'].sum())}, untradeable={int(groups['untradeable'].sum())}")
    return out
