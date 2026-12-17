"""AS11R Step 5: return decomposition, window shift, funded delay and sensitivities."""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import jsonable
from .opportunity import evaluate_events


def _basic_stats(values: np.ndarray) -> dict[str, Any]:
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if not len(v):
        return {}
    return {
        "n": int(len(v)), "mean": float(np.mean(v)), "median": float(np.median(v)),
        "p5": float(np.percentile(v, 5)), "worst": float(np.min(v)),
        "positive_fraction": float(np.mean(v > 0)),
    }


def _date_equal_mean(sessions: np.ndarray, mask: np.ndarray, values: np.ndarray) -> float | None:
    m = mask & np.isfinite(values)
    if not np.any(m):
        return None
    ss = sessions[m]; vv = values[m]
    _, inv = np.unique(ss, return_inverse=True)
    dm = np.bincount(inv, weights=vv) / np.bincount(inv)
    return float(np.mean(dm))


def _annual_returns_from_nav(nav: np.ndarray, dates: list[date], cap: float) -> list[dict[str, Any]]:
    nav = np.asarray(nav, dtype=float)
    out = []
    for y in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if not idx:
            continue
        start_nav = float(nav[idx[0] - 1]) if idx[0] > 0 else float(cap)
        end_nav = float(nav[idx[-1]])
        partial = bool(y == dates[-1].year and (dates[idx[-1]].month != 12 or dates[idx[-1]].day != 31))
        out.append({"year": y, "return": end_nav / start_nav - 1.0, "partial": partial})
    return out


def step5_timing(ctx: Mapping[str, Any], helpers: Mapping[str, Any], cfg: Mapping[str, Any],
                 step1: Mapping[str, Any], log: Any) -> dict[str, Any]:
    from experiments.base08_20.event_engine import simulate_daily_events
    from experiments.base08_20.metrics import compute_account_metrics
    stock = ctx["stock"]
    fctx = ctx["AS11"]
    H = int(cfg["portfolio"]["holding_sessions"]["AS11"])
    cost = float(cfg["portfolio"]["cost_bps_per_side"])
    cap = float(cfg["portfolio"]["starting_capital"])
    start_idx = stock["s_idx"][date.fromisoformat(cfg["dates"]["first_entry_open"])]
    end_idx = stock["s_idx"][date.fromisoformat(cfg["dates"]["end"])]
    start_date = date.fromisoformat(cfg["dates"]["first_entry_open"])
    end_date = date.fromisoformat(cfg["dates"]["end"])
    primary_log = fctx["primary_log"]
    control_log = fctx["control_log"]
    ev_p = evaluate_events(stock, helpers, primary_log, H, cost, start_idx, end_idx, entry_offset_sessions=1)
    ev_c = evaluate_events(stock, helpers, control_log, H, cost, start_idx, end_idx, entry_offset_sessions=1)
    # Primary funded mask from frozen signal log status column.
    statuses = np.asarray(ev_p["status"], dtype=object)
    funded_mask = np.array([str(s) == "filled" for s in statuses], dtype=bool)
    # ---- Decomposition: next open -> following open and remainder to scheduled exit.
    decomp_rows = []
    for gname, ev, mask in (
        ("AS11_primary_all_opportunities", ev_p, ev_p["window_ok"]),
        ("AS11_primary_funded_opportunities", ev_p, ev_p["window_ok"] & funded_mask),
        ("AS11_control_all_opportunities", ev_c, ev_c["window_ok"]),
    ):
        sessions = np.asarray(ev["signal_session"], dtype=np.int64)
        m = mask & ev["decomp_ok"]
        first = np.asarray(ev["first_contrib"], dtype=float)
        rest = np.asarray(ev["remainder_contrib"], dtype=float)
        spy_first = np.asarray(ev["spy_first_contrib"], dtype=float)
        spy_rest = np.asarray(ev["spy_remainder_contrib"], dtype=float)
        total = np.asarray(ev["total_gross_normal"], dtype=float)
        spy_total = np.asarray(ev["spy_gross"], dtype=float)
        sum_diff = np.max(np.abs((first[m] + rest[m]) - total[m])) if np.any(m) else None
        first_st = _basic_stats(first[m]); rest_st = _basic_stats(rest[m]); total_st = _basic_stats(total[m])
        spy_first_st = _basic_stats(spy_first[m]); spy_rest_st = _basic_stats(spy_rest[m])
        excess_first = first[m] - spy_first[m]
        excess_rest = rest[m] - spy_rest[m]
        row = {
            "group": gname, "n_paired_decomposition": int(np.sum(m)),
            "n_window_opportunities": int(np.sum(mask)), "n_excluded_missing_or_decomp_unavailable": int(np.sum(mask) - np.sum(m)),
            "first_contrib_mean": first_st.get("mean"), "first_contrib_median": first_st.get("median"),
            "first_contrib_p5": first_st.get("p5"), "first_contrib_worst": first_st.get("worst"),
            "first_contrib_positive_fraction": first_st.get("positive_fraction"),
            "remainder_contrib_mean": rest_st.get("mean"), "remainder_contrib_median": rest_st.get("median"),
            "remainder_contrib_p5": rest_st.get("p5"), "remainder_contrib_worst": rest_st.get("worst"),
            "remainder_contrib_positive_fraction": rest_st.get("positive_fraction"),
            "total_gross_mean": total_st.get("mean"), "total_gross_median": total_st.get("median"),
            "sum_first_plus_remainder_minus_total_max_abs": float(sum_diff) if sum_diff is not None else None,
            "first_share_of_mean_total_gross": (first_st.get("mean") / total_st.get("mean")) if total_st.get("mean") else None,
            "spy_first_contrib_mean": spy_first_st.get("mean"), "spy_remainder_contrib_mean": spy_rest_st.get("mean"),
            "first_excess_vs_spy_mean": float(np.mean(excess_first)) if len(excess_first) else None,
            "remainder_excess_vs_spy_mean": float(np.mean(excess_rest)) if len(excess_rest) else None,
            "total_excess_vs_spy_mean": float(np.mean(total[m] - spy_total[m])) if np.any(m) else None,
            "date_equal_first_contrib_mean": _date_equal_mean(sessions, m, first),
            "date_equal_remainder_contrib_mean": _date_equal_mean(sessions, m, rest),
        }
        decomp_rows.append(row)
    # ---- Separately shift entire holding window one session with signal set fixed.
    ev_p_shift = evaluate_events(stock, helpers, primary_log, H, cost, start_idx, end_idx, entry_offset_sessions=2)
    ev_c_shift = evaluate_events(stock, helpers, control_log, H, cost, start_idx, end_idx, entry_offset_sessions=2)
    shift_rows = []
    for gname, ev0, ev1, base_mask in (
        ("AS11_primary_all_opportunities", ev_p, ev_p_shift, ev_p["window_ok"]),
        ("AS11_primary_funded_opportunities", ev_p, ev_p_shift, ev_p["window_ok"] & funded_mask),
        ("AS11_control_all_opportunities", ev_c, ev_c_shift, ev_c["window_ok"]),
    ):
        sessions = np.asarray(ev0["signal_session"], dtype=np.int64)
        paired = (base_mask & ev1["window_ok"] & ev0["open_entry_ok"] & ev0["open_exit_ok"]
                  & ev1["open_entry_ok"] & ev1["open_exit_ok"]
                  & np.isfinite(ev0["total_gross_normal"]) & np.isfinite(ev1["total_gross_normal"]))
        g0 = np.asarray(ev0["total_gross_normal"], dtype=float)
        g1 = np.asarray(ev1["total_gross_normal"], dtype=float)
        n0 = np.asarray(ev0["final_carry_net"], dtype=float)
        n1 = np.asarray(ev1["final_carry_net"], dtype=float)
        sp0 = np.asarray(ev0["spy_gross"], dtype=float)
        sp1 = np.asarray(ev1["spy_gross"], dtype=float)
        diff_g = g1[paired] - g0[paired]
        diff_n = n1[paired] - n0[paired]
        diff_e = (n1[paired] - sp1[paired]) - (n0[paired] - sp0[paired])
        row = {
            "group": gname, "n_signals": int(len(ev0["signal_session"])),
            "n_window_opportunities": int(np.sum(base_mask)),
            "n_paired_valid_both_windows": int(np.sum(paired)),
            "n_excluded_shifted_window_or_missing": int(np.sum(base_mask) - np.sum(paired)),
            "unshifted_gross_mean": float(np.mean(g0[paired])) if np.any(paired) else None,
            "shifted_gross_mean": float(np.mean(g1[paired])) if np.any(paired) else None,
            "gross_mean_difference_shifted_minus_unshifted": float(np.mean(diff_g)) if len(diff_g) else None,
            "gross_median_difference": float(np.median(diff_g)) if len(diff_g) else None,
            "gross_fraction_shifted_better": float(np.mean(diff_g > 0)) if len(diff_g) else None,
            "unshifted_net_mean": float(np.mean(n0[paired])) if np.any(paired) else None,
            "shifted_net_mean": float(np.mean(n1[paired])) if np.any(paired) else None,
            "net_mean_difference_shifted_minus_unshifted": float(np.mean(diff_n)) if len(diff_n) else None,
            "net_fraction_shifted_better": float(np.mean(diff_n > 0)) if len(diff_n) else None,
            "unshifted_net_excess_mean": float(np.mean(n0[paired] - sp0[paired])) if np.any(paired) else None,
            "shifted_net_excess_mean": float(np.mean(n1[paired] - sp1[paired])) if np.any(paired) else None,
            "net_excess_mean_difference_shifted_minus_unshifted": float(np.mean(diff_e)) if len(diff_e) else None,
            "date_equal_gross_difference": _date_equal_mean(sessions, paired, np.where(np.isfinite(g1) & np.isfinite(g0), g1 - g0, np.nan)),
            "date_equal_net_difference": _date_equal_mean(sessions, paired, np.where(np.isfinite(n1) & np.isfinite(n0), n1 - n0, np.nan)),
        }
        shift_rows.append(row)
    # ---- Funded one-session delay (slot availability can change).
    primary_map = fctx["primary_map"]
    delay_res = simulate_daily_events(
        stock, primary_map, holding_sessions=H, cost_bps=cost, starting_capital=cap,
        max_slots=int(cfg["portfolio"]["max_slots"]), slot_weight=float(cfg["portfolio"]["slot_weight"]),
        start_date=start_date, end_date=end_date, record_details=True, label="AS11_delay1", delay_entry_sessions=1,
    )
    from .reconcile import load_spy_nav
    spy_dates, spy_nav = load_spy_nav(cfg)
    spy_map = {str(d): float(v) for d, v in zip(spy_dates, spy_nav)}
    aligned_spy = np.array([spy_map[str(d)] for d in delay_res["daily_dates"]], dtype=float)
    delay_m = compute_account_metrics(delay_res, starting_capital=cap, spy_nav=aligned_spy)
    normal_res = step1["results"]["primary"]
    normal_m = normal_res["_metrics"]
    # Status transition counts between normal and delayed funded accounts.
    def status_map_from_log(df: pl.DataFrame) -> dict[tuple[int, int], str]:
        return {(int(r["signal_session"]), int(r["asset_id"])): str(r["status"]) for r in df.iter_rows(named=True)}
    sm_norm = status_map_from_log(normal_res["signal_log_df"])
    sm_delay = status_map_from_log(delay_res["signal_log_df"])
    keys = set(sm_norm) | set(sm_delay)
    changed_status = sum(1 for k in keys if sm_norm.get(k) != sm_delay.get(k))
    transition_counts: dict[str, int] = {}
    for k in keys:
        a = sm_norm.get(k, "missing"); b = sm_delay.get(k, "missing")
        if a != b:
            key = f"{a}->{b}"
            transition_counts[key] = transition_counts.get(key, 0) + 1
    saved_delay = None
    for row in (ctx["AS11"]["summary"].get("rows") or []):
        if str(row.get("strategy")) == "AS11_delay1":
            saved_delay = {k: row.get(k) for k in ("ending_nav", "cagr", "max_drawdown_signed", "max_drawdown_abs",
                                                    "fills", "buys", "sells", "mean_utilization",
                                                    "ending_unresolved_fraction_of_nav", "mean_unresolved_exposure")}
            break
    delay_summary = {
        "normal_ending_nav": float(normal_res["ending_nav"]), "delay_ending_nav": float(delay_res["ending_nav"]),
        "normal_cagr": float(normal_m["cagr"]), "delay_cagr": float(delay_m["cagr"]),
        "normal_max_drawdown_signed": float(normal_m["max_drawdown_signed"]),
        "delay_max_drawdown_signed": float(delay_m["max_drawdown_signed"]),
        "normal_max_drawdown_abs": float(normal_m["max_drawdown_abs"]),
        "delay_max_drawdown_abs": float(delay_m["max_drawdown_abs"]),
        "normal_fills": int(normal_res["fills"]), "delay_fills": int(delay_res["fills"]),
        "normal_filled_entries": int(normal_res["filled"]), "delay_filled_entries": int(delay_res["filled"]),
        "normal_buys": int(normal_res["buys"]), "delay_buys": int(delay_res["buys"]),
        "normal_sells": int(normal_res["sells"]), "delay_sells": int(delay_res["sells"]),
        "normal_mean_utilization": float(normal_m["mean_utilization"]),
        "delay_mean_utilization": float(delay_m["mean_utilization"]),
        "normal_end_unresolved_fraction": float(normal_m.get("ending_unresolved_fraction_of_nav") or 0.0),
        "delay_end_unresolved_fraction": float(delay_m.get("ending_unresolved_fraction_of_nav") or 0.0),
        "normal_mean_unresolved_exposure": float(normal_m.get("mean_unresolved_exposure") or 0.0),
        "delay_mean_unresolved_exposure": float(delay_m.get("mean_unresolved_exposure") or 0.0),
        "status_changed_signal_count": int(changed_status), "status_transitions": transition_counts,
        "saved_delay_metrics": saved_delay,
        "delay_matches_saved_ending_nav": (saved_delay is not None and abs(float(saved_delay.get("ending_nav") or 0.0) - float(delay_res["ending_nav"])) <= 0.01),
        "interpretation": "Funded delay re-evaluates entry slots and exits at shifted dates, so future slot availability and funding outcomes can change; contrast with fixed-signal opportunity-window shift.",
    }
    # ---- Strongest-year sensitivity.
    dates_norm = [d if isinstance(d, date) else date.fromisoformat(str(d)[:10]) for d in normal_res["daily_dates"]]
    nav_norm = np.asarray(normal_res["daily_nav"], dtype=float)
    nav_spy = np.array([spy_map[str(d)] for d in dates_norm], dtype=float)
    strat_ann = _annual_returns_from_nav(nav_norm, dates_norm, cap)
    spy_ann = _annual_returns_from_nav(nav_spy, dates_norm, cap)
    spy_ret_by_year = {r["year"]: r["return"] for r in spy_ann}
    full_strat = [r for r in strat_ann if not r["partial"]]
    strongest_abs_year = max(full_strat, key=lambda r: r["return"])["year"]
    strongest_rel_row = max(full_strat, key=lambda r: r["return"] - spy_ret_by_year.get(r["year"], 0.0))
    strongest_rel_year = strongest_rel_row["year"]
    r_s = np.diff(np.r_[cap, nav_norm]) / np.r_[cap, nav_norm][:-1]
    r_b = np.diff(np.r_[cap, nav_spy]) / np.r_[cap, nav_spy][:-1]
    sensitivity_rows = []
    for rule, year in (("strongest_absolute_strategy_full_year", strongest_abs_year),
                       ("strongest_relative_excess_vs_spy_full_year", strongest_rel_year)):
        keep = np.array([d.year != year for d in dates_norm], dtype=bool)
        s_cum = float(np.prod(1.0 + r_s[keep]) - 1.0)
        b_cum = float(np.prod(1.0 + r_b[keep]) - 1.0)
        sensitivity_rows.append({
            "selection_rule": rule, "dropped_year": int(year),
            "baseline_strategy_cumulative_return": float(nav_norm[-1] / cap - 1.0),
            "baseline_spy_cumulative_return": float(nav_spy[-1] / cap - 1.0),
            "strategy_cumulative_return_after_drop": s_cum,
            "spy_cumulative_return_after_drop": b_cum,
            "relative_cumulative_return_pp_after_drop": float((s_cum - b_cum) * 100.0),
            "strategy_year_return": float(next(r["return"] for r in strat_ann if r["year"] == year)),
            "spy_year_return": float(spy_ret_by_year.get(year, 0.0)),
            "year_relative_excess_pp": float((next(r["return"] for r in strat_ann if r["year"] == year) - spy_ret_by_year.get(year, 0.0)) * 100.0),
            "definition": "drop full calendar year from both aligned daily return streams and compound remaining stream without resetting capital",
        })
    # ---- Largest unresolved name sensitivity.
    cases = normal_res["cases_df"]
    case_rows = cases.to_dicts() if cases.height else []
    ending_cases = [r for r in case_rows if (not bool(r.get("resumed", False))) and str(r.get("end_date")) == str(end_date)]
    largest = max(ending_cases, key=lambda r: float(r.get("end_value") or 0.0)) if ending_cases else None
    unresolved_sensitivity = {}
    if largest is not None:
        aid = int(largest["asset_id"]); ticker = str(largest["ticker"])
        filtered_map = {t: [a for a in lst if int(a) != aid] for t, lst in primary_map.items()}
        filtered_map = {t: lst for t, lst in filtered_map.items() if lst}
        removed_signals = sum(len(fctx["primary_map"].get(t, [])) - len(filtered_map.get(t, [])) for t in fctx["primary_map"])
        res_no = simulate_daily_events(
            stock, filtered_map, holding_sessions=H, cost_bps=cost, starting_capital=cap,
            max_slots=int(cfg["portfolio"]["max_slots"]), slot_weight=float(cfg["portfolio"]["slot_weight"]),
            start_date=start_date, end_date=end_date, record_details=True, label="AS11_remove_largest_unresolved",
        )
        m_no = compute_account_metrics(res_no, starting_capital=cap)
        claim_val = float(largest.get("end_value") or 0.0)
        unresolved_sensitivity = {
            "largest_name": ticker, "asset_id": aid, "claim_end_value": claim_val,
            "claim_locked_dollar_days": float(largest.get("locked_dollar_days") or 0.0),
            "claim_missing_open_days": int(largest.get("missing_open_days") or 0),
            "claim_missing_close_days": int(largest.get("missing_close_days") or 0),
            "baseline_ending_nav": float(normal_res["ending_nav"]), "baseline_cagr": float(normal_m["cagr"]),
            "baseline_max_drawdown_signed": float(normal_m["max_drawdown_signed"]),
            "baseline_stress_ending_nav": float(normal_m["ending_nav_stress_zero"]),
            "baseline_cagr_stress_zero": float(normal_m["cagr_stress_zero"]),
            "sole_claim_zero_mark_ending_nav": float(normal_res["ending_nav"] - claim_val),
            "remove_name_signals_count": int(removed_signals),
            "remove_name_ending_nav": float(res_no["ending_nav"]), "remove_name_cagr": float(m_no["cagr"]),
            "remove_name_max_drawdown_signed": float(m_no["max_drawdown_signed"]),
            "remove_name_max_drawdown_abs": float(m_no["max_drawdown_abs"]),
            "remove_name_filled_entries": int(res_no["filled"]), "remove_name_fills": int(res_no["fills"]),
            "delta_ending_nav_remove_name": float(res_no["ending_nav"] - normal_res["ending_nav"]),
            "delta_cagr_pp_remove_name": float((m_no["cagr"] - normal_m["cagr"]) * 100.0),
            "delta_max_drawdown_abs_pp_remove_name": float((m_no["max_drawdown_abs"] - normal_m["max_drawdown_abs"]) * 100.0),
        }
    out = {
        "decomposition_rows": decomp_rows, "window_shift_rows": shift_rows,
        "funded_delay": delay_summary, "strongest_year_rows": sensitivity_rows,
        "largest_unresolved_name_sensitivity": unresolved_sensitivity,
    }
    log.log("AS11R Step5 timing/sensitivity complete: decomposition, window shift, funded delay, strongest year, largest unresolved name")
    return out
