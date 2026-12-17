"""Local repair of AS11/AS13 opportunity measurement with staged reconciliation."""
from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import polars as pl

from .data import dividend_adjusted_sum, signal_rows


def decimal_to_percent_bp(x: float | None) -> tuple[float | None, float | None, float | None]:
    """Return (raw decimal, percentage, basis points); 0.001 -> 0.1% -> 10 bp."""
    if x is None or not np.isfinite(float(x)):
        return None, None, None
    v = float(x)
    return v, v * 100.0, v * 10000.0


def evaluate_events(stock: Mapping[str, Any], helpers: Mapping[str, Any], log: pl.DataFrame,
                    holding_sessions: int, cost_bps: float, start_idx: int, end_idx: int,
                    entry_offset_sessions: int = 1) -> dict[str, Any]:
    """Compute original and repaired open-to-open event returns including splits/dividends."""
    sig = signal_rows(log, holding_sessions, end_idx=end_idx, start_idx=start_idx,
                      entry_offset_sessions=entry_offset_sessions)
    n = len(sig["signal_session"])
    window = sig["window_ok"]
    idx = np.where(window)[0]
    a = sig["asset_id"][idx]
    t = sig["signal_session"][idx]
    entry = sig["entry_session"][idx]
    exit_ = sig["exit_session"][idx]
    P = np.asarray(stock["P"], dtype=np.float64)
    opens = np.asarray(stock["opens"], dtype=np.float64)
    O_adj = helpers["O_adj"]
    div_adj = helpers["div_adj"]
    last_idx = helpers["last_valid_idx"]
    spy = int(helpers["spy_asset"])
    c = float(cost_bps) / 10000.0
    notional = 1.0 / (1.0 + c)

    p_entry = P[a, entry]
    p_exit = P[a, exit_]
    p_entry_ok = np.isfinite(p_entry) & (p_entry > 0)
    p_exit_ok = np.isfinite(p_exit) & (p_exit > 0)
    # Original screen exactly as frozen batch implementation (close-to-close P, no dividends).
    orig_gross_w = np.zeros(len(idx), dtype=np.float64)
    orig_net_w = np.zeros(len(idx), dtype=np.float64)
    valid_g = (~p_entry_ok == False) & p_exit_ok  # entry and exit valid
    orig_gross_w[valid_g] = p_exit[valid_g] / p_entry[valid_g] - 1.0
    # Missing exit -> gross 0, net -1; missing entry -> both 0.
    orig_net_w[~p_entry_ok] = 0.0
    orig_net_w[p_entry_ok & (~p_exit_ok)] = -1.0
    orig_net_w[valid_g] = (1.0 + orig_gross_w[valid_g]) * (1.0 - c) ** 2 - 1.0
    spy_p_entry = P[spy, entry]
    spy_p_exit = P[spy, exit_]
    orig_spy_w = np.where(np.isfinite(spy_p_entry) & np.isfinite(spy_p_exit) & (spy_p_entry > 0),
                          spy_p_exit / spy_p_entry - 1.0, np.nan)

    # Corrected split-consistent open prices, dividends and same-period SPY total return.
    raw_entry_open = opens[a, entry]
    raw_exit_open = opens[a, exit_]
    open_entry_ok = np.isfinite(raw_entry_open) & (raw_entry_open > 0)
    open_exit_ok = np.isfinite(raw_exit_open) & (raw_exit_open > 0)
    o_entry = O_adj[a, entry]
    o_exit = O_adj[a, exit_]
    div_sum = dividend_adjusted_sum(div_adj, a, entry, holding_sessions)
    both_open_ok = open_entry_ok & open_exit_ok
    open_price_gross_w = np.full(len(idx), np.nan)
    open_price_gross_w[both_open_ok] = o_exit[both_open_ok] / o_entry[both_open_ok] - 1.0
    total_gross_normal_w = np.full(len(idx), np.nan)
    total_gross_normal_w[both_open_ok] = (o_exit[both_open_ok] + div_sum[both_open_ok]) / o_entry[both_open_ok] - 1.0
    # Carry last valid split-consistent close for missing exit scenario.
    li = last_idx[a, exit_]
    carry_ok = li >= 0
    carry_p = np.full(len(idx), np.nan)
    if np.any(carry_ok):
        carry_p[carry_ok] = P[a[carry_ok], li[carry_ok]]
    carry_gross_w = np.full(len(idx), np.nan)
    carry_mask = open_entry_ok & carry_ok
    carry_gross_w[carry_mask] = (carry_p[carry_mask] + div_sum[carry_mask]) / o_entry[carry_mask] - 1.0
    zero_gross_w = np.where(open_entry_ok, div_sum / o_entry - 1.0, np.nan)

    # Net return with actual entry/exit fees on notional (entry notional = 1/(1+c)).
    def net_component(exit_comp: np.ndarray, entry_ok_mask: np.ndarray) -> np.ndarray:
        out = np.zeros(len(idx), dtype=np.float64)
        good = entry_ok_mask & np.isfinite(exit_comp) & np.isfinite(o_entry) & (o_entry > 0)
        out[good] = notional * ((exit_comp[good] * (1.0 - c) + div_sum[good]) / o_entry[good]) - 1.0
        return out

    normal_exit_comp = np.where(both_open_ok, o_exit, np.nan)
    net_normal_w = net_component(normal_exit_comp, open_entry_ok)  # missing exit left as 0 here; use scenario arrays
    net_normal_only_w = np.full(len(idx), np.nan)
    net_normal_only_w[both_open_ok] = net_normal_w[both_open_ok]
    carry_exit_comp = np.where(both_open_ok, o_exit, np.where(carry_ok, carry_p, np.nan))
    net_carry_w = net_component(carry_exit_comp, open_entry_ok)
    zero_exit_comp = np.where(both_open_ok, o_exit, 0.0)
    net_zero_w = net_component(zero_exit_comp, open_entry_ok)
    final_carry_gross_w = np.where(open_entry_ok, np.where(both_open_ok, total_gross_normal_w, carry_gross_w), 0.0)
    final_zero_gross_w = np.where(open_entry_ok, np.where(both_open_ok, total_gross_normal_w, zero_gross_w), 0.0)

    spy_o_entry = O_adj[spy, entry]
    spy_o_exit = O_adj[spy, exit_]
    spy_div = dividend_adjusted_sum(div_adj, np.full(len(idx), spy, dtype=np.int64), entry, holding_sessions)
    spy_gross_w = (spy_o_exit + spy_div) / spy_o_entry - 1.0

    # First next-open-to-following-open contribution and remainder through scheduled exit.
    follow = entry + 1
    follow_ok = follow <= exit_
    o_follow = np.full(len(idx), np.nan)
    if np.any(follow_ok):
        o_follow[follow_ok] = O_adj[a[follow_ok], follow[follow_ok]]
    div_first = dividend_adjusted_sum(div_adj, a, entry, 1)
    div_rest = div_sum - div_first
    decomp_ok = both_open_ok & follow_ok & np.isfinite(o_follow) & (o_follow > 0)
    first_contrib_w = np.full(len(idx), np.nan)
    remainder_contrib_w = np.full(len(idx), np.nan)
    first_contrib_w[decomp_ok] = (o_follow[decomp_ok] - o_entry[decomp_ok] + div_first[decomp_ok]) / o_entry[decomp_ok]
    remainder_contrib_w[decomp_ok] = (o_exit[decomp_ok] - o_follow[decomp_ok] + div_rest[decomp_ok]) / o_entry[decomp_ok]
    spy_follow = O_adj[spy, np.minimum(follow, O_adj.shape[1] - 1)]
    spy_first_contrib = np.full(len(idx), np.nan)
    spy_remainder_contrib = np.full(len(idx), np.nan)
    spy_first_contrib[decomp_ok] = (spy_follow[decomp_ok] - spy_o_entry[decomp_ok] + spy_div[decomp_ok] * 0.0) / spy_o_entry[decomp_ok]
    # Correct SPY first-day dividend separately (entry+1 ex-date only).
    spy_div_first = dividend_adjusted_sum(div_adj, np.full(len(idx), spy, dtype=np.int64), entry, 1)
    spy_first_contrib[decomp_ok] = (spy_follow[decomp_ok] - spy_o_entry[decomp_ok] + spy_div_first[decomp_ok]) / spy_o_entry[decomp_ok]
    spy_remainder_contrib[decomp_ok] = (spy_o_exit[decomp_ok] - spy_follow[decomp_ok] + (spy_div[decomp_ok] - spy_div_first[decomp_ok])) / spy_o_entry[decomp_ok]

    def scat(values: np.ndarray, fill: float = np.nan) -> np.ndarray:
        out = np.full(n, fill, dtype=np.float64)
        out[idx] = values
        return out

    def scat_bool(values: np.ndarray) -> np.ndarray:
        out = np.zeros(n, dtype=bool)
        out[idx] = values
        return out

    out = {
        **sig,
        "window_idx": idx, "cost_bps": float(cost_bps),
        "orig_missing_entry": scat_bool(~p_entry_ok),
        "orig_missing_exit": scat_bool(~p_exit_ok),
        "open_missing_entry": scat_bool(~open_entry_ok),
        "open_missing_exit": scat_bool(~open_exit_ok),
        "orig_gross": scat(orig_gross_w, 0.0),
        "orig_net": scat(orig_net_w, 0.0),
        "orig_spy": scat(orig_spy_w, np.nan),
        "orig_net_excess": scat(orig_net_w - orig_spy_w, np.nan),
        "orig_gross_excess": scat(orig_gross_w - orig_spy_w, np.nan),
        "open_price_gross": scat(open_price_gross_w),
        "total_gross_normal": scat(total_gross_normal_w),
        "carry_gross": scat(carry_gross_w),
        "zero_gross": scat(zero_gross_w),
        "carry_price": scat(carry_p),
        "div_adj_sum": scat(div_sum, 0.0),
        "final_carry_gross": scat(final_carry_gross_w, 0.0),
        "final_carry_net": scat(net_carry_w, 0.0),
        "final_carry_excess": scat(net_carry_w - spy_gross_w, np.nan),
        "final_zero_gross": scat(final_zero_gross_w, 0.0),
        "final_zero_net": scat(net_zero_w, 0.0),
        "final_zero_excess": scat(net_zero_w - spy_gross_w, np.nan),
        "gross_gross": scat(final_carry_gross_w, 0.0),
        "spy_gross": scat(spy_gross_w, np.nan),
        "first_contrib": scat(first_contrib_w),
        "remainder_contrib": scat(remainder_contrib_w),
        "spy_first_contrib": scat(spy_first_contrib),
        "spy_remainder_contrib": scat(spy_remainder_contrib),
        "decomp_ok": scat_bool(decomp_ok),
        "open_entry_ok": scat_bool(open_entry_ok),
        "open_exit_ok": scat_bool(open_exit_ok),
        "carry_ok": scat_bool(carry_ok),
    }
    return out


def _stats_block(net: np.ndarray, gross: np.ndarray, spy: np.ndarray, *,
                 missing_entry: np.ndarray, missing_exit: np.ndarray, mask: np.ndarray,
                 tail_fraction: float = 0.05) -> dict[str, Any]:
    m = mask
    n = int(np.sum(m))
    net_v = net[m]
    gross_v = gross[m]
    spy_v = spy[m]
    excess = net_v - spy_v
    gross_excess = gross_v - spy_v
    finite_excess = excess[np.isfinite(excess)]
    if n == 0:
        return {"opportunities": 0}
    def _q(v: np.ndarray, q: float) -> float | None:
        vv = v[np.isfinite(v)]
        return float(np.percentile(vv, q)) if len(vv) else None
    def _worst_tail(v: np.ndarray) -> float | None:
        vv = np.sort(v[np.isfinite(v)])
        if not len(vv):
            return None
        k = max(1, int(np.ceil(len(vv) * tail_fraction)))
        return float(np.mean(vv[:k]))
    return {
        "opportunities": n,
        "missing_entry_count": int(np.sum(missing_entry[m])),
        "missing_entry_fraction": float(np.mean(missing_entry[m])),
        "missing_exit_count": int(np.sum(missing_exit[m])),
        "missing_exit_fraction": float(np.mean(missing_exit[m])),
        "gross_mean": float(np.mean(gross_v)),
        "gross_median": float(np.median(gross_v)),
        "gross_p5": _q(gross_v, 5),
        "gross_worst": float(np.min(gross_v)),
        "gross_positive_fraction": float(np.mean(gross_v > 0)),
        "net_mean": float(np.mean(net_v)),
        "net_median": float(np.median(net_v)),
        "net_p5": _q(net_v, 5),
        "net_worst": float(np.min(net_v)),
        "net_positive_fraction": float(np.mean(net_v > 0)),
        "net_tail_loss_mean_worst5pct": _worst_tail(net_v),
        "net_excess_vs_spy_mean": float(np.mean(finite_excess)) if len(finite_excess) else None,
        "net_excess_vs_spy_median": float(np.median(finite_excess)) if len(finite_excess) else None,
        "net_excess_vs_spy_p5": _q(finite_excess, 5),
        "net_excess_vs_spy_worst": float(np.min(finite_excess)) if len(finite_excess) else None,
        "net_excess_positive_fraction": float(np.mean(finite_excess > 0)) if len(finite_excess) else None,
        "gross_excess_vs_spy_mean": float(np.mean(gross_excess[np.isfinite(gross_excess)])) if np.any(np.isfinite(gross_excess)) else None,
        "spy_mean_same_period": float(np.mean(spy_v[np.isfinite(spy_v)])) if np.any(np.isfinite(spy_v)) else None,
    }


def _assemble_stage(ev: Mapping[str, Any], stage: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return gross, net, spy, missing_entry, missing_exit arrays for one stage."""
    n = len(ev["signal_session"])
    idx = ev["window_idx"]
    c = float(ev.get("cost_bps", 10.0)) / 10000.0
    if stage == "0_original_saved_implementation":
        gross = np.asarray(ev["orig_gross"], dtype=float)
        net = np.asarray(ev["orig_net"], dtype=float)
        spy = np.asarray(ev["orig_spy"], dtype=float)
        me = ev["orig_missing_entry"]; mx = ev["orig_missing_exit"]
        return gross, net, spy, me, mx
    open_me = ev["open_missing_entry"]; open_mx = ev["open_missing_exit"]
    if stage == "1_open_to_open_split_adjusted_price_only":
        valid_gross = ev["open_price_gross"]
    elif stage in {"2_add_splits_dividends_fixed_charges", "3_same_period_spy_open_total_return"}:
        valid_gross = ev["total_gross_normal"]
    elif stage in {"4_actual_charges_carry_missing_exit", "5_actual_charges_fixed_zero_missing_exit"}:
        pass
    else:
        raise ValueError(stage)
    if stage in {"1_open_to_open_split_adjusted_price_only", "2_add_splits_dividends_fixed_charges",
                 "3_same_period_spy_open_total_return"}:
        gross = np.where(open_me, 0.0, np.where(open_mx, 0.0, valid_gross))
        net = np.where(open_me, 0.0, np.where(open_mx, -1.0,
                       (1.0 + np.nan_to_num(valid_gross, nan=0.0)) * (1.0 - c) ** 2 - 1.0))
        if stage == "3_same_period_spy_open_total_return":
            spy = ev["spy_gross"]
        else:
            spy = ev["orig_spy"]
        return gross, net, spy, open_me, open_mx
    if stage == "4_actual_charges_carry_missing_exit":
        return ev["final_carry_gross"], ev["final_carry_net"], ev["spy_gross"], open_me, open_mx
    return ev["final_zero_gross"], ev["final_zero_net"], ev["spy_gross"], open_me, open_mx


def opportunity_repair_for_study(context: Mapping[str, Any], helpers: Mapping[str, Any], study: str,
                                 cfg: Mapping[str, Any], log: Any) -> dict[str, Any]:
    stock = context["stock"]
    H = int(cfg["portfolio"]["holding_sessions"][study])
    cost = float(cfg["opportunity"]["cost_bps_per_side"])
    start_idx = stock["s_idx"][__import__("datetime").date.fromisoformat(cfg["dates"]["first_entry_open"])]
    end_idx = stock["s_idx"][__import__("datetime").date.fromisoformat(cfg["dates"]["end"])]
    fctx = context[study]
    evaluations = {}
    for kind in ("primary", "control"):
        log_df = fctx[f"{kind}_log"]
        ev = evaluate_events(stock, helpers, log_df, H, cost, start_idx, end_idx)
        evaluations[kind] = ev
    stages = [
        "0_original_saved_implementation",
        "1_open_to_open_split_adjusted_price_only",
        "2_add_splits_dividends_fixed_charges",
        "3_same_period_spy_open_total_return",
        "4_actual_charges_carry_missing_exit",
        "5_actual_charges_fixed_zero_missing_exit",
    ]
    stage_rows = []
    for kind in ("primary", "control"):
        ev = evaluations[kind]
        window = ev["window_ok"]
        for stage in stages:
            gross, net, spy, me, mx = _assemble_stage(ev, stage)
            stats = _stats_block(net, gross, spy, missing_entry=me, missing_exit=mx, mask=window)
            row = {"study": study, "group": kind, "stage": stage, **stats}
            # Include raw decimal / percent / bp side-by-side for key means.
            for prefix, val in (("gross_mean", stats.get("gross_mean")), ("net_mean", stats.get("net_mean")),
                                ("net_excess_vs_spy_mean", stats.get("net_excess_vs_spy_mean")),
                                ("net_excess_vs_spy_median", stats.get("net_excess_vs_spy_median")),
                                ("net_excess_vs_spy_p5", stats.get("net_excess_vs_spy_p5")),
                                ("net_excess_vs_spy_worst", stats.get("net_excess_vs_spy_worst"))):
                dec, pctv, bp = decimal_to_percent_bp(val)
                row[f"{prefix}_decimal"] = dec
                row[f"{prefix}_percent"] = pctv
                row[f"{prefix}_bp"] = bp
            stage_rows.append(row)
    # Compare original locally reproduced stage 0 with saved frozen opportunity JSON.
    saved_compare = {}
    for kind in ("primary", "control"):
        saved = fctx["opportunity_saved"].get(kind, {})
        ev = evaluations[kind]; window = ev["window_ok"]
        gross, net, spy, me, mx = _assemble_stage(ev, "0_original_saved_implementation")
        local = _stats_block(net, gross, spy, missing_entry=me, missing_exit=mx, mask=window)
        saved_mean = saved.get("net_return", {}).get("mean")
        saved_gross = saved.get("gross_return", {}).get("mean")
        saved_excess = saved.get("net_excess_vs_spy", {}).get("mean")
        saved_opp = saved.get("opportunities")
        saved_compare[kind] = {
            "saved_opportunities": saved_opp, "local_opportunities": local["opportunities"],
            "saved_gross_mean": saved_gross, "local_gross_mean": local["gross_mean"],
            "saved_net_mean": saved_mean, "local_net_mean": local["net_mean"],
            "saved_net_excess_mean": saved_excess, "local_net_excess_mean": local["net_excess_vs_spy_mean"],
            "saved_missing_entry_fraction": saved.get("missing_entry_fraction"),
            "local_missing_entry_fraction": local["missing_entry_fraction"],
            "saved_missing_exit_fraction": saved.get("missing_exit_fraction"),
            "local_missing_exit_fraction": local["missing_exit_fraction"],
            "opportunities_match": saved_opp == local["opportunities"],
            "gross_mean_match": saved_gross is not None and abs(saved_gross - local["gross_mean"]) < 1e-12,
            "net_mean_match": saved_mean is not None and abs(saved_mean - local["net_mean"]) < 1e-12,
            "net_excess_mean_match": saved_excess is not None and abs(saved_excess - local["net_excess_vs_spy_mean"]) < 1e-12,
        }
    # Headline corrected stats with carry and zero missing-exit scenarios.
    corrected = {}
    for kind in ("primary", "control"):
        ev = evaluations[kind]; window = ev["window_ok"]
        for stage in ("4_actual_charges_carry_missing_exit", "5_actual_charges_fixed_zero_missing_exit"):
            gross, net, spy, me, mx = _assemble_stage(ev, stage)
            corrected[f"{kind}_{stage}"] = _stats_block(net, gross, spy, missing_entry=me, missing_exit=mx, mask=window)
    out = {
        "study": study, "holding_sessions": H, "stage_rows": stage_rows,
        "saved_vs_local_stage0": saved_compare, "corrected": corrected,
        "evaluations": evaluations,
        "unit_identity": {"raw_decimal": 0.001, "percent": 0.001 * 100.0, "bp": 0.001 * 10000.0,
                          "verified": abs(0.001 * 10000.0 - 10.0) < 1e-12},
    }
    log.log(f"AS11R Step2 {study}: original stage0 reproduction "
            f"primary_net_match={saved_compare['primary']['net_mean_match']} "
            f"control_net_match={saved_compare['control']['net_mean_match']}; corrected carry complete")
    return out


def opportunity_units_rows(all_opp: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for study in ("AS11", "AS13"):
        res = all_opp[study]
        for kind in ("primary", "control"):
            saved = res["saved_vs_local_stage0"][kind]
            # Original saved values in raw decimal, percent, bp side by side.
            for metric, saved_key in (("gross_mean", "saved_gross_mean"),
                                      ("net_mean", "saved_net_mean"),
                                      ("net_excess_vs_spy_mean", "saved_net_excess_mean")):
                val = saved.get(saved_key)
                dec, pctv, bp = decimal_to_percent_bp(val)
                rows.append({
                    "study": study, "group": kind, "source": "saved_opportunity_screen_json",
                    "scenario": "original", "metric": metric, "raw_decimal": dec,
                    "percent": pctv, "bp": bp,
                    "note": "0.001 decimal = 0.1% = 10 bp; original report printed decimal*100 labeled bp (display bug)",
                })
            for stage in ("4_actual_charges_carry_missing_exit", "5_actual_charges_fixed_zero_missing_exit"):
                corr = res["corrected"][f"{kind}_{stage}"]
                for metric in ("gross_mean", "net_mean", "net_excess_vs_spy_mean", "net_excess_vs_spy_median",
                               "net_excess_vs_spy_p5", "net_excess_vs_spy_worst"):
                    dec, pctv, bp = decimal_to_percent_bp(corr.get(metric))
                    rows.append({
                        "study": study, "group": kind, "source": "repaired_local",
                        "scenario": stage, "metric": metric, "raw_decimal": dec,
                        "percent": pctv, "bp": bp,
                        "note": "carry missing exit" if "carry" in stage else "fixed-order zero mark missing exit",
                    })
    return rows
