"""Independent verification analyses A1-A4 and B for AS17/AS19/SPY."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import file_hash, jsonable, money, num, pct, resolve_path, write_csv, write_json
from .etf_verify import (
    account_metrics, build_as17_signals, compute_as19_close_state, month_end_sessions,
    replay_independent_ledger, schedule_from_monthly_state, schedule_from_opening_targets,
    series_metrics, simulate_etf_schedule, simulate_spy_reinvested, simulate_spy_single,
)


def _check(name: str, group: str, status: str, message: str, **extra: Any) -> dict[str, Any]:
    if status not in {"PASSED", "FAILED", "NOT_RUN"}:
        raise ValueError(status)
    extra_details = extra.pop("details", None)
    out = {"name": name, "group": group, "status": status, "details": message, **extra}
    if extra_details is not None:
        out["evidence"] = extra_details
    return out


def verify_original_manifest(run_dir: Path, *, label: str) -> dict[str, Any]:
    manifest_path = run_dir / "artifacts_manifest.json"
    if not manifest_path.exists():
        return _check(f"{label}_artifacts_manifest", "original_manifests", "FAILED", f"missing {manifest_path}")
    import json
    m = json.loads(manifest_path.read_text())
    missing, mismatches = [], []
    n = 0
    for art in m.get("artifacts", []):
        rel = str(art.get("path", ""))
        p = Path(rel)
        if not p.is_absolute():
            p = run_dir / rel
        if not p.exists():
            # docs artifacts may be stored by basename elsewhere; try run dir basename
            alt = run_dir / Path(rel).name
            if alt.exists():
                p = alt
            else:
                missing.append(str(p))
                continue
        n += 1
        if file_hash(p) != art.get("sha256"):
            mismatches.append(str(p))
    status = "PASSED" if not missing and not mismatches else "FAILED"
    return _check(
        f"{label}_artifacts_manifest", "original_manifests", status,
        f"verified {n} artifacts; missing={len(missing)}; hash_mismatches={len(mismatches)}",
        manifest_path=str(manifest_path), missing=missing[:10], mismatches=mismatches[:10],
    )


def compare_fills(original: pl.DataFrame, independent: pl.DataFrame, *, label: str,
                  require_reason: bool = True) -> dict[str, Any]:
    if original.height == 0 and independent.height == 0:
        return {"status": "FAILED", "reason": "both fill histories empty"}
    orig_rows = original.to_dicts()
    new_rows = independent.to_dicts() if independent.height else []
    def key(r: Mapping[str, Any]) -> tuple[str, str, str, str]:
        return (str(r.get("trade_date")), str(r.get("ticker")), str(r.get("side")), str(r.get("reason", "")) if require_reason else "")
    def key_loose(r: Mapping[str, Any]) -> tuple[str, str, str]:
        return (str(r.get("trade_date")), str(r.get("ticker")), str(r.get("side")))
    if require_reason:
        o_map = {key(r): r for r in orig_rows}
        n_map = {key(r): r for r in new_rows}
    else:
        # allow multiple same key; sort deterministically
        def grouped(rows: list[dict[str, Any]]) -> dict[tuple, list[dict[str, Any]]]:
            out: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
            for r in rows:
                out[key_loose(r)].append(r)
            for lst in out.values():
                lst.sort(key=lambda r: (float(r.get("quantity", 0)), float(r.get("price", 0))))
            return dict(out)
        o_map = grouped(orig_rows)
        n_map = grouped(new_rows)
    missing_in_independent = sorted(set(o_map) - set(n_map), key=str)
    extra_in_independent = sorted(set(n_map) - set(o_map), key=str)
    max_diff = {"quantity": 0.0, "price": 0.0, "notional": 0.0, "fee": 0.0}
    compared = 0
    for k in set(o_map) & set(n_map):
        if require_reason:
            pairs = [(o_map[k], n_map[k])]
        else:
            ol, nl = o_map[k], n_map[k]
            pairs = list(zip(ol, nl)) if len(ol) == len(nl) else []
            if len(ol) != len(nl):
                continue
        for ro, rn in pairs:
            compared += 1
            for fld in ("quantity", "price", "notional", "fee"):
                diff = abs(float(ro.get(fld, 0.0)) - float(rn.get(fld, 0.0)))
                max_diff[fld] = max(max_diff[fld], diff)
    passed = (
        original.height == independent.height
        and len(missing_in_independent) == 0
        and len(extra_in_independent) == 0
        and compared == original.height
        and max_diff["quantity"] <= 1e-7
        and max_diff["price"] <= 1e-7
        and max_diff["notional"] <= 1e-5
        and max_diff["fee"] <= 1e-5
    )
    return {
        "status": "PASSED" if passed else "FAILED",
        "label": label, "original_fills": int(original.height), "independent_fills": int(independent.height),
        "compared": int(compared), "missing_in_independent": missing_in_independent[:10],
        "extra_in_independent": extra_in_independent[:10], "max_abs_diff": max_diff,
    }


def compare_daily_nav(original: pl.DataFrame, independent: Mapping[str, Any], *, label: str) -> dict[str, Any]:
    orig_dates = [str(d) for d in original["trade_date"].to_list()]
    new_dates = [str(d) for d in independent["daily_dates"]]
    original_nav = original["nav"].to_numpy().astype(float)
    new_nav = np.asarray(independent["daily_nav"], dtype=float)
    if len(orig_dates) != len(new_dates):
        return {"status": "FAILED", "label": label, "reason": f"length mismatch {len(orig_dates)} vs {len(new_dates)}"}
    if orig_dates != new_dates:
        return {"status": "FAILED", "label": label, "reason": "date sequences differ"}
    diffs = np.abs(original_nav - new_nav)
    max_diff = float(np.max(diffs)) if len(diffs) else 0.0
    return {
        "status": "PASSED" if max_diff <= 0.01 else "FAILED",
        "label": label, "days_compared": len(diffs), "max_abs_daily_nav_difference": max_diff,
        "ending_original_nav": float(original_nav[-1]), "ending_independent_nav": float(new_nav[-1]),
        "ending_abs_difference": abs(float(original_nav[-1]) - float(new_nav[-1])),
    }


def a1_reconcile_and_rebuild(config: Mapping[str, Any], raw: Mapping[str, Any], log: Any) -> dict[str, Any]:
    paths = config["paths"]
    targets = config["reconciliation_targets"]
    cap = float(config["etf"]["starting_capital"])
    start = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    start_idx, end_idx = raw["s_idx"][start], raw["s_idx"][end]
    spy_i = raw["tickers"].index(raw["benchmark"])
    out_dir = resolve_path(config["paths"]["output_root"]) / str(config["_run_id"])
    ind_dir = out_dir / "independent"
    ind_dir.mkdir(parents=True, exist_ok=True)

    checks: list[dict[str, Any]] = []
    # Read original manifests and verify preservation hashes.
    for label, key in (("AS19", "as19_run_dir"), ("AS17", "as17_run_dir"), ("AS20", "as20_run_dir")):
        chk = verify_original_manifest(resolve_path(paths[key]), label=label)
        checks.append(chk)
    as05r_dir = resolve_path(paths["as05r_run_dir"])
    checks.append(verify_original_manifest(as05r_dir, label="AS05R_SPY_history"))
    log.log("A1: verified original manifests and hashes")

    # Independent SPY single purchase 10bp.
    spy_res = simulate_spy_single(raw, cost_bps=10.0, starting_capital=cap, start_date=start, end_date=end, record_details=True)
    spy_metrics = account_metrics(spy_res, starting_capital=cap)
    spy_orig_daily = pl.read_parquet(as05r_dir / "attribution" / "spy_10bp_daily.parquet")
    spy_orig_fills = pl.read_parquet(as05r_dir / "attribution" / "spy_10bp_fills.parquet")
    spy_nav_cmp = compare_daily_nav(spy_orig_daily, spy_res, label="SPY_10bp")
    spy_fill_cmp = compare_fills(spy_orig_fills, spy_res["fills_df"], label="SPY_10bp", require_reason=False)
    spy_replay = replay_independent_ledger(raw, spy_res, start, end)
    spy_target_diff = abs(float(spy_res["ending_nav"]) - float(targets["SPY_10bp_ending_nav"]))
    spy_checks = {
        "ending_nav": float(spy_res["ending_nav"]), "target_ending_nav": float(targets["SPY_10bp_ending_nav"]),
        "absolute_difference": spy_target_diff, "within_one_cent": bool(spy_target_diff <= 0.01),
        "fills_reconciliation": spy_fill_cmp, "daily_nav_reconciliation": spy_nav_cmp,
        "independent_ledger_replay": spy_replay, "metrics": spy_metrics,
    }
    checks.append(_check("SPY_10bp_ending_nav_target", "A1_reconciliation", "PASSED" if spy_checks["within_one_cent"] else "FAILED",
                         f"independent {money(spy_res['ending_nav'])} vs target {money(targets['SPY_10bp_ending_nav'])}; diff {spy_target_diff:.6f}",
                         value=spy_res["ending_nav"], target=targets["SPY_10bp_ending_nav"]))
    checks.append(_check("SPY_10bp_open_fills_rebuild", "A1_reconciliation", spy_fill_cmp["status"],
                         f"{spy_fill_cmp['original_fills']} original vs {spy_fill_cmp['independent_fills']} independent fills",
                         details=spy_fill_cmp))
    checks.append(_check("SPY_10bp_daily_nav_rebuild", "A1_reconciliation", spy_nav_cmp["status"],
                         f"max abs daily diff {spy_nav_cmp.get('max_abs_daily_nav_difference')}",
                         details=spy_nav_cmp))
    checks.append(_check("SPY_10bp_independent_ledger_replay", "A1_reconciliation", spy_replay["status"],
                         f"days={spy_replay.get('days_compared')} max_diff={spy_replay.get('max_abs_daily_nav_difference')}",
                         details=spy_replay))

    # Independent AS19 channel state and primary account.
    spy_closes = raw["closes"][spy_i]
    state = compute_as19_close_state(spy_closes, int(config["etf"]["as19_enter_lookback"]), int(config["etf"]["as19_exit_lookback"]))
    as19_saved = resolve_path(paths["as19_run_dir"])
    import json
    saved_states = json.loads((as19_saved / "as19_states.json").read_text())["states"]
    state_match = bool(state.astype(int).tolist() == [int(x) for x in saved_states])
    checks.append(_check("AS19_channel_signal_rebuild", "A1_reconciliation", "PASSED" if state_match else "FAILED",
                         f"independent 126/63 close state matches saved states: {state_match}"))
    opening_targets = state[start_idx - 1 : end_idx].astype(np.int8)
    as19_sched = schedule_from_opening_targets(raw["sessions"], start_idx, end_idx, opening_targets, spy_i)
    as19_res = simulate_etf_schedule(raw, as19_sched, cost_bps=10.0, starting_capital=cap, start_date=start, end_date=end, record_details=True)
    as19_metrics = account_metrics(as19_res, starting_capital=cap, spy_nav=spy_res["daily_nav"])
    as19_orig_daily = pl.read_parquet(as19_saved / "accounts" / "primary_10bp_daily.parquet")
    as19_orig_fills = pl.read_parquet(as19_saved / "accounts" / "primary_10bp_fills.parquet")
    as19_nav_cmp = compare_daily_nav(as19_orig_daily, as19_res, label="AS19_10bp")
    as19_fill_cmp = compare_fills(as19_orig_fills, as19_res["fills_df"], label="AS19_10bp", require_reason=True)
    as19_replay = replay_independent_ledger(raw, as19_res, start, end)
    as19_target_diff = abs(float(as19_res["ending_nav"]) - float(targets["AS19_10bp_ending_nav"]))
    as19_checks = {
        "ending_nav": float(as19_res["ending_nav"]), "target_ending_nav": float(targets["AS19_10bp_ending_nav"]),
        "absolute_difference": as19_target_diff, "within_one_cent": bool(as19_target_diff <= 0.01),
        "fills_reconciliation": as19_fill_cmp, "daily_nav_reconciliation": as19_nav_cmp,
        "independent_ledger_replay": as19_replay, "metrics": as19_metrics,
    }
    checks.append(_check("AS19_10bp_ending_nav_target", "A1_reconciliation", "PASSED" if as19_checks["within_one_cent"] else "FAILED",
                         f"independent {money(as19_res['ending_nav'])} vs target {money(targets['AS19_10bp_ending_nav'])}; diff {as19_target_diff:.6f}",
                         value=as19_res["ending_nav"], target=targets["AS19_10bp_ending_nav"]))
    checks.append(_check("AS19_10bp_open_fills_rebuild", "A1_reconciliation", as19_fill_cmp["status"],
                         f"{as19_fill_cmp['original_fills']} original vs {as19_fill_cmp['independent_fills']} independent fills",
                         details=as19_fill_cmp))
    checks.append(_check("AS19_10bp_daily_nav_rebuild", "A1_reconciliation", as19_nav_cmp["status"],
                         f"max abs daily diff {as19_nav_cmp.get('max_abs_daily_nav_difference')}",
                         details=as19_nav_cmp))
    checks.append(_check("AS19_10bp_independent_ledger_replay", "A1_reconciliation", as19_replay["status"],
                         f"days={as19_replay.get('days_compared')} max_diff={as19_replay.get('max_abs_daily_nav_difference')}",
                         details=as19_replay))

    # Independent AS17 signals and persistent top-three control.
    as17 = build_as17_signals(raw, config)
    as17_saved = resolve_path(paths["as17_run_dir"])
    saved_meta = json.loads((as17_saved / "as17_signals_meta.json").read_text())
    rank_match = all(
        as17["meta"][i]["ranking_63"] == saved_meta[i]["ranking_63"]
        and as17["meta"][i]["top3"] == saved_meta[i]["top3"]
        and as17["meta"][i]["entrants"] == saved_meta[i]["entrants"]
        for i in range(min(len(as17["meta"]), len(saved_meta)))
    ) and len(as17["meta"]) == len(saved_meta)
    checks.append(_check("AS17_signal_ranking_rebuild", "A1_reconciliation", "PASSED" if rank_match else "FAILED",
                         f"independent month-end 63-session rankings/top3/entrants match saved metadata: {rank_match}"))
    as17_persist_res = simulate_etf_schedule(raw, as17["persistent"], cost_bps=10.0, starting_capital=cap, start_date=start, end_date=end, record_details=True)
    as17_persist_metrics = account_metrics(as17_persist_res, starting_capital=cap, spy_nav=spy_res["daily_nav"])
    as17_orig_daily = pl.read_parquet(as17_saved / "accounts" / "persistent_top3_10bp_daily.parquet")
    as17_orig_fills = pl.read_parquet(as17_saved / "accounts" / "persistent_top3_10bp_fills.parquet")
    as17_nav_cmp = compare_daily_nav(as17_orig_daily, as17_persist_res, label="AS17_persistent_63d_10bp")
    as17_fill_cmp = compare_fills(as17_orig_fills, as17_persist_res["fills_df"], label="AS17_persistent_63d_10bp", require_reason=True)
    as17_replay = replay_independent_ledger(raw, as17_persist_res, start, end)
    as17_target_diff = abs(float(as17_persist_res["ending_nav"]) - float(targets["AS17_persistent_top3_63d_10bp_ending_nav"]))
    as17_checks = {
        "ending_nav": float(as17_persist_res["ending_nav"]), "target_ending_nav": float(targets["AS17_persistent_top3_63d_10bp_ending_nav"]),
        "absolute_difference": as17_target_diff, "within_one_cent": bool(as17_target_diff <= 0.01),
        "fills_reconciliation": as17_fill_cmp, "daily_nav_reconciliation": as17_nav_cmp,
        "independent_ledger_replay": as17_replay, "metrics": as17_persist_metrics,
    }
    checks.append(_check("AS17_persistent_63d_10bp_ending_nav_target", "A1_reconciliation", "PASSED" if as17_checks["within_one_cent"] else "FAILED",
                         f"independent {money(as17_persist_res['ending_nav'])} vs target {money(targets['AS17_persistent_top3_63d_10bp_ending_nav'])}; diff {as17_target_diff:.6f}",
                         value=as17_persist_res["ending_nav"], target=targets["AS17_persistent_top3_63d_10bp_ending_nav"]))
    checks.append(_check("AS17_persistent_63d_10bp_open_fills_rebuild", "A1_reconciliation", as17_fill_cmp["status"],
                         f"{as17_fill_cmp['original_fills']} original vs {as17_fill_cmp['independent_fills']} independent fills",
                         details=as17_fill_cmp))
    checks.append(_check("AS17_persistent_63d_10bp_daily_nav_rebuild", "A1_reconciliation", as17_nav_cmp["status"],
                         f"max abs daily diff {as17_nav_cmp.get('max_abs_daily_nav_difference')}",
                         details=as17_nav_cmp))
    checks.append(_check("AS17_persistent_63d_10bp_independent_ledger_replay", "A1_reconciliation", as17_replay["status"],
                         f"days={as17_replay.get('days_compared')} max_diff={as17_replay.get('max_abs_daily_nav_difference')}",
                         details=as17_replay))

    # Save independent fills for evidence.
    for nm, res in (("SPY_10bp", spy_res), ("AS19_10bp", as19_res), ("AS17_persistent_63d_10bp", as17_persist_res)):
        if res.get("fills_df") is not None and res["fills_df"].height:
            res["fills_df"].write_csv(ind_dir / f"{nm}_independent_fills.csv")
    out = {
        "checks": checks,
        "accounts": {"SPY_10bp": spy_checks, "AS19_10bp": as19_checks, "AS17_persistent_63d_10bp": as17_checks},
        "independent_state": {"AS19_close_state": state, "AS19_opening_targets": opening_targets},
        "as17_signals": as17,
        "results": {"SPY_10bp": spy_res, "AS19_10bp": as19_res, "AS17_persistent_63d_10bp": as17_persist_res},
    }
    write_json(out_dir / "a1_reconciliation.json", {k: v for k, v in out.items() if k not in {"results", "as17_signals", "independent_state"}})
    log.log("A1: independent rebuild reconciliations completed")
    return out


def a2_as19_diagnostics(config: Mapping[str, Any], raw: Mapping[str, Any], a1: Mapping[str, Any], log: Any) -> dict[str, Any]:
    cap = float(config["etf"]["starting_capital"])
    start = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    start_idx, end_idx = raw["s_idx"][start], raw["s_idx"][end]
    spy_i = raw["tickers"].index(raw["benchmark"])
    sessions = raw["sessions"]
    state = np.asarray(a1["independent_state"]["AS19_close_state"], dtype=int)
    opening_targets = np.asarray(a1["independent_state"]["AS19_opening_targets"], dtype=int)
    res = a1["results"]["AS19_10bp"]
    fills = res["fills_df"].to_dicts()
    tr = raw["tr_index"][spy_i]
    spy_opens = raw["opens"][spy_i]
    spy_closes = raw["closes"][spy_i]

    # Identify entry and exit fills and pair cash spells.
    events = []
    for f in fills:
        t = int(f["session_index"])
        reason_raw = str(f["reason"])
        side = str(f["side"])
        if reason_raw == "final_liquidation":
            event_type = "exit"
            event_reason = "forced_liquidation"
            decision_i = t
            exec_px = float(spy_closes[t])
            quote_type = "close"
        else:
            decision_i = t - 1
            exec_px = float(spy_opens[t])
            quote_type = "open"
            if side == "buy":
                event_type = "entry"
                event_reason = "initial_carry" if decision_i < start_idx else "signal_entry"
            else:
                event_type = "exit"
                event_reason = "signal_exit"
        events.append({
            "session_index": t, "decision_session_index": decision_i, "event_type": event_type,
            "reason": event_reason, "side": side, "quantity": abs(float(f["quantity"])),
            "signed_quantity": float(f["quantity"]) if side == "buy" else -abs(float(f["quantity"])),
            "decision_date": str(sessions[decision_i]), "decision_close": float(spy_closes[decision_i]),
            "execution_date": str(sessions[t]), "execution_open": exec_px,
            "execution_quote_type": quote_type, "price": float(f["price"]),
            "notional": float(f["notional"]), "fee": float(f["fee"]),
        })
    # Pair each exit to next non-carry entry.
    trade_entries = [e for e in events if e["event_type"] == "entry" and e["reason"] != "initial_carry"]
    spell_rows = []
    used_entries = set()
    spell_id = 0
    for j, ex in enumerate([e for e in events if e["event_type"] == "exit"] and sorted([e for e in events if e["event_type"] == "exit"], key=lambda z: z["session_index"])):
        spell_id += 1
        nxt = next((en for en in sorted(trade_entries, key=lambda z: z["session_index"])
                    if en["session_index"] > ex["session_index"] and id(en) not in used_entries), None)
        if nxt is not None:
            used_entries.add(id(nxt))
            entry_t = nxt["session_index"]
            cash_sessions = entry_t - ex["session_index"]
            decision_entry_i = entry_t - 1
            spy_tr_return = float(tr[decision_entry_i] / tr[ex["decision_session_index"]] - 1.0)
            spy_oo_return = float(spy_opens[entry_t] / spy_opens[ex["session_index"]] - 1.0)
            reentry_decision_date = str(sessions[decision_entry_i])
            reentry_execution_date = str(sessions[entry_t])
            is_open_ended = False
        else:
            entry_t = None
            cash_sessions = end_idx - ex["session_index"] + 1
            spy_tr_return = float(tr[end_idx] / tr[ex["decision_session_index"]] - 1.0)
            spy_oo_return = float(spy_closes[end_idx] / spy_opens[ex["session_index"]] - 1.0)
            reentry_decision_date = None
            reentry_execution_date = None
            is_open_ended = True
        spell_row = {
            "spell_id": int(spell_id),
            "exit_decision_date": ex["decision_date"],
            "exit_execution_date": ex["execution_date"],
            "exit_session_index": int(ex["session_index"]),
            "exit_relative_index": int(ex["session_index"] - start_idx),
            "reentry_decision_date": reentry_decision_date,
            "reentry_execution_date": reentry_execution_date,
            "reentry_session_index": int(entry_t) if entry_t is not None else None,
            "reentry_relative_index": int(entry_t - start_idx) if entry_t is not None else None,
            "is_open_ended": is_open_ended,
            "cash_sessions": int(cash_sessions),
            "spy_return_while_out": spy_tr_return,
            "spy_open_to_open_return_while_out": spy_oo_return,
        }
        spell_rows.append(spell_row)
        # Attach to both exit and paired entry trade rows.
        ex["spell_id"] = spell_id
        ex["cash_duration_sessions"] = int(cash_sessions)
        ex["spy_return_while_out"] = spy_tr_return
        ex["spy_open_to_open_return_while_out"] = spy_oo_return
        ex["is_open_ended_spell"] = is_open_ended
        if nxt is not None:
            nxt["spell_id"] = spell_id
            nxt["cash_duration_sessions"] = int(cash_sessions)
            nxt["spy_return_while_out"] = spy_tr_return
            nxt["spy_open_to_open_return_while_out"] = spy_oo_return
            nxt["is_open_ended_spell"] = is_open_ended
    for e in events:
        if "spell_id" not in e:
            e["spell_id"] = None
            e["cash_duration_sessions"] = 0
            e["spy_return_while_out"] = None
            e["spy_open_to_open_return_while_out"] = None
            e["is_open_ended_spell"] = False
    events.sort(key=lambda e: (e["session_index"], 0 if e["event_type"] == "entry" else 1))
    for i, e in enumerate(events, 1):
        e["event_id"] = i
    trade_cols = [
        "event_id", "event_type", "reason", "spell_id", "decision_date", "decision_close",
        "execution_date", "execution_open", "execution_quote_type", "side", "quantity",
        "signed_quantity", "price", "notional", "fee", "cash_duration_sessions",
        "spy_return_while_out", "spy_open_to_open_return_while_out", "is_open_ended_spell",
    ]
    trades_df = pl.DataFrame([{k: e.get(k) for k in trade_cols} for e in events])

    # Recompute tradable state from prior close, actual holdings after open, utilization.
    equity = np.asarray(res["daily_equity"], dtype=float)
    nav = np.asarray(res["daily_nav"], dtype=float)
    actual_invested = equity > 1e-9
    prior_close_target = opening_targets.astype(bool)
    mismatch_days = int(np.sum(actual_invested != prior_close_target))
    invested_days = int(np.sum(prior_close_target))
    actual_invested_days = int(np.sum(actual_invested))
    cash_days = len(prior_close_target) - invested_days
    switches = int(np.sum(prior_close_target[1:] != prior_close_target[:-1]))
    longest_cash = 0
    cur = 0
    for st in prior_close_target:
        if not st:
            cur += 1
            longest_cash = max(longest_cash, cur)
        else:
            cur = 0
    mean_util = float(np.mean(equity / nav))
    # Report text values from original AS19 report.
    report_state = {"invested_days": 978, "total_days": 1494, "invested_fraction": 978 / 1494, "switches": 9,
                    "longest_cash_sessions": 333, "mean_utilization": 0.6506, "mean_utilization_reported_pct": 65.06}
    corrected = {
        "invested_days_prior_close_target": invested_days, "actual_holdings_after_open_days": actual_invested_days,
        "total_days": len(prior_close_target), "invested_fraction_prior_close_target": invested_days / len(prior_close_target),
        "cash_days": cash_days, "switches": switches, "longest_cash_stretch_sessions": longest_cash,
        "average_dollar_utilization": mean_util,
        "mean_target_exposure_fraction": float(np.mean(opening_targets)),
        "days_state_vs_actual_holdings_mismatch": mismatch_days,
        "initial_carry_target": int(opening_targets[0]),
        "forced_liquidation_present": any(e["reason"] == "forced_liquidation" for e in events),
        "cash_duration_sum": sum(sp["cash_sessions"] for sp in spell_rows),
    }
    checks = [
        _check("AS19_prior_close_state_vs_actual_holdings", "A2_timing", "PASSED" if mismatch_days == 0 else "FAILED",
               f"prior-close opening target matches actual holdings after open on {len(prior_close_target) - mismatch_days}/{len(prior_close_target)} days; mismatches={mismatch_days}",
               corrected=corrected),
        _check("AS19_cash_spell_durations_sum", "A2_timing", "PASSED" if corrected["cash_duration_sum"] == cash_days else "FAILED",
               f"sum spell cash sessions {corrected['cash_duration_sum']} vs cash days {cash_days}"),
        _check("AS19_reported_invested_day_count", "A2_timing",
               "PASSED" if invested_days == report_state["invested_days"] else "FAILED",
               f"corrected opening target invested days {invested_days} ({pct(invested_days/len(prior_close_target))}) vs report {report_state['invested_days']} ({pct(report_state['invested_fraction'])})",
               corrected=invested_days, reported=report_state["invested_days"]),
        _check("AS19_reported_switches", "A2_timing", "PASSED" if switches == report_state["switches"] else "FAILED",
               f"corrected {switches} vs report {report_state['switches']}", corrected=switches, reported=report_state["switches"]),
        _check("AS19_reported_longest_cash_stretch", "A2_timing", "PASSED" if longest_cash == report_state["longest_cash_sessions"] else "FAILED",
               f"corrected {longest_cash} vs report {report_state['longest_cash_sessions']}", corrected=longest_cash, reported=report_state["longest_cash_sessions"]),
        _check("AS19_reported_average_utilization", "A2_timing",
               "PASSED" if abs(mean_util * 100.0 - report_state["mean_utilization_reported_pct"]) < 0.005 else "FAILED",
               f"recomputed {pct(mean_util)} vs report {report_state['mean_utilization_reported_pct']:.2f}%",
               corrected=mean_util, reported=report_state["mean_utilization_reported_pct"] / 100.0),
    ]
    out_dir = resolve_path(config["paths"]["output_root"]) / str(config["_run_id"])
    write_csv(out_dir / "as19_trades.csv", trades_df)
    out = {
        "trades": trades_df, "events": events, "spells": spell_rows,
        "state_diagnostics": corrected, "reported_state": report_state, "checks": checks,
    }
    write_json(out_dir / "a2_as19_timing.json", {
        "state_diagnostics": corrected, "reported_state": report_state, "checks": checks,
        "spells": spell_rows, "trades": events,
    })
    log.log(f"A2: AS19 corrected invested days={invested_days}, switches={switches}, longest cash={longest_cash}, util={mean_util:.4f}")
    return out


def _describe(arr: np.ndarray) -> dict[str, Any]:
    a = np.asarray(arr, dtype=float)
    a = a[np.isfinite(a)]
    if not len(a):
        return {"n": 0}
    return {
        "n": int(len(a)), "min": float(np.min(a)), "p5": float(np.percentile(a, 5)),
        "p25": float(np.percentile(a, 25)), "median": float(np.median(a)),
        "p75": float(np.percentile(a, 75)), "p95": float(np.percentile(a, 95)),
        "max": float(np.max(a)), "mean": float(np.mean(a)), "std": float(np.std(a)),
    }


def a3_circular_shifts_and_reference(config: Mapping[str, Any], raw: Mapping[str, Any], a1: Mapping[str, Any], log: Any) -> dict[str, Any]:
    cap = float(config["etf"]["starting_capital"])
    start = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    start_idx, end_idx = raw["s_idx"][start], raw["s_idx"][end]
    spy_i = raw["tickers"].index(raw["benchmark"])
    seq = np.asarray(a1["independent_state"]["AS19_opening_targets"], dtype=int)
    out_dir = resolve_path(config["paths"]["output_root"]) / str(config["_run_id"])
    n = len(seq)
    if n != 1494:
        raise RuntimeError(f"expected 1494 funded opening target states, got {n}")

    primary_res = a1["results"]["AS19_10bp"]
    primary_metrics = account_metrics(primary_res, starting_capital=cap)
    primary_target_switches = int(np.sum(seq[1:] != seq[:-1]))

    # Enumerate all 1,493 nonzero circular shifts of funded opening targets only.
    shift_rows = []
    target_hashes = set()
    nav_hashes = set()
    import hashlib
    for lag in range(1, n):
        shifted = np.roll(seq, lag)
        sched = schedule_from_opening_targets(raw["sessions"], start_idx, end_idx, shifted, spy_i)
        r = simulate_etf_schedule(raw, sched, cost_bps=10.0, starting_capital=cap,
                                  start_date=start, end_date=end, record_details=False)
        m = account_metrics(r, starting_capital=cap)
        target_hashes.add(hashlib.sha256(shifted.astype(np.int8).tobytes()).hexdigest())
        nav_arr = np.asarray(r["daily_nav"], dtype=float)
        nav_hashes.add(hashlib.sha256(np.round(nav_arr, 6).tobytes()).hexdigest())
        shift_rows.append({
            "lag": int(lag), "mean_target_exposure": float(np.mean(shifted)),
            "mean_utilization": float(m["mean_utilization"]),
            "target_switches": int(np.sum(shifted[1:] != shifted[:-1])),
            "trades_including_initial_entry": int(np.sum(shifted[1:] != shifted[:-1]) + (1 if shifted[0] == 1 else 0)),
            "ending_nav": float(r["ending_nav"]), "cagr": float(m["cagr"]),
            "max_drawdown_signed": float(m["max_drawdown_signed"]),
            "max_drawdown_abs": float(m["max_drawdown_abs"]),
            "turnover": float(m["annualized_traded_notional_over_mean_nav"]),
        })
        if lag % 250 == 0:
            log.log(f"A3: AS19 circular shifts {lag}/{n-1}")
    df = pl.DataFrame(shift_rows)
    df.write_parquet(out_dir / "as19_circular_shifts.parquet", compression="zstd")
    cagr_arr = df["cagr"].to_numpy()
    dd_arr = df["max_drawdown_abs"].to_numpy()
    exp_arr = df["mean_target_exposure"].to_numpy()
    util_arr = df["mean_utilization"].to_numpy()
    sw_arr = df["target_switches"].to_numpy()
    prim_cagr = float(primary_metrics["cagr"])
    prim_dd = float(primary_metrics["max_drawdown_abs"])
    as19_summary = {
        "n_nonzero_shifts": int(len(df)), "funded_opening_states": int(n),
        "excluded_warmup_states": int(start_idx - 1),
        "distinct_target_paths": int(len(target_hashes)), "distinct_nav_paths": int(len(nav_hashes)),
        "primary": {
            "cagr": prim_cagr, "ending_nav": float(primary_res["ending_nav"]),
            "max_drawdown_abs": prim_dd, "max_drawdown_signed": float(primary_metrics["max_drawdown_signed"]),
            "mean_target_exposure": float(np.mean(seq)), "mean_utilization": float(primary_metrics["mean_utilization"]),
            "target_switches": primary_target_switches,
            "cagr_percentile_vs_nonzero_shifts_le": float(np.mean(cagr_arr <= prim_cagr) * 100.0),
            "cagr_percentile_vs_nonzero_shifts_lt": float(np.mean(cagr_arr < prim_cagr) * 100.0),
            "drawdown_abs_percentile_vs_nonzero_shifts_le": float(np.mean(dd_arr <= prim_dd) * 100.0),
        },
        "distribution": {
            "cagr": _describe(cagr_arr), "max_drawdown_abs": _describe(dd_arr),
            "mean_target_exposure": _describe(exp_arr), "mean_utilization": _describe(util_arr),
            "target_switches": _describe(sw_arr),
        },
    }

    # AS18 all 71 nonzero monthly lags using frozen monthly primary states.
    as18_dir = resolve_path(config["paths"]["output_root"]).parent / "as18" / "as08_20_v2_20261217_as18"
    # Use relative repo output path robustly.
    as18_dir = Path(config["_repo_root"]) / "output" / "as18" / "as08_20_v2_20261217_as18"
    as18_states_path = as18_dir / "as18_breadth_states.json"
    import json
    as18_states = json.loads(as18_states_path.read_text())
    as18_signals = [date.fromisoformat(str(x)) for x in as18_states["signals"]]
    as18_state = np.asarray(as18_states["primary_state"], dtype=int)
    as18_primary_sched = schedule_from_monthly_state(as18_signals, as18_state.tolist(), spy_i)
    as18_primary_res = simulate_etf_schedule(raw, as18_primary_sched, cost_bps=10.0, starting_capital=cap,
                                             start_date=start, end_date=end, record_details=False)
    as18_primary_m = account_metrics(as18_primary_res, starting_capital=cap)
    as18_rows = []
    as18_target_hashes = set()
    as18_nav_hashes = set()
    for lag in range(1, len(as18_state)):
        shifted = np.roll(as18_state, lag)
        sched = schedule_from_monthly_state(as18_signals, shifted.tolist(), spy_i)
        r = simulate_etf_schedule(raw, sched, cost_bps=10.0, starting_capital=cap,
                                  start_date=start, end_date=end, record_details=False)
        m = account_metrics(r, starting_capital=cap)
        as18_target_hashes.add(hashlib.sha256(shifted.astype(np.int8).tobytes()).hexdigest())
        as18_nav_hashes.add(hashlib.sha256(np.round(np.asarray(r["daily_nav"]), 6).tobytes()).hexdigest())
        as18_rows.append({
            "lag": int(lag), "invested_months": int(np.sum(shifted)),
            "invested_month_fraction": float(np.mean(shifted)),
            "mean_utilization": float(m["mean_utilization"]),
            "monthly_state_switches": int(np.sum(shifted[1:] != shifted[:-1])),
            "trades_including_initial_entry": int(np.sum(shifted[1:] != shifted[:-1]) + (1 if shifted[0] == 1 else 0)),
            "ending_nav": float(r["ending_nav"]), "cagr": float(m["cagr"]),
            "max_drawdown_signed": float(m["max_drawdown_signed"]),
            "max_drawdown_abs": float(m["max_drawdown_abs"]),
            "turnover": float(m["annualized_traded_notional_over_mean_nav"]),
        })
    as18_df = pl.DataFrame(as18_rows)
    as18_df.write_parquet(out_dir / "as18_circular_shifts.parquet", compression="zstd")
    as18_cagr = as18_df["cagr"].to_numpy()
    as18_dd = as18_df["max_drawdown_abs"].to_numpy()
    as18_prim_cagr = float(as18_primary_m["cagr"])
    as18_prim_dd = float(as18_primary_m["max_drawdown_abs"])
    as18_summary = {
        "n_nonzero_monthly_lags": int(len(as18_df)), "monthly_states": int(len(as18_state)),
        "distinct_target_paths": int(len(as18_target_hashes)), "distinct_nav_paths": int(len(as18_nav_hashes)),
        "primary": {
            "cagr": as18_prim_cagr, "ending_nav": float(as18_primary_res["ending_nav"]),
            "max_drawdown_abs": as18_prim_dd, "max_drawdown_signed": float(as18_primary_m["max_drawdown_signed"]),
            "mean_utilization": float(as18_primary_m["mean_utilization"]),
            "invested_months": int(np.sum(as18_state)), "monthly_states": int(len(as18_state)),
            "monthly_state_switches": int(np.sum(as18_state[1:] != as18_state[:-1])),
            "cagr_percentile_vs_nonzero_lags_le": float(np.mean(as18_cagr <= as18_prim_cagr) * 100.0),
            "drawdown_abs_percentile_vs_nonzero_lags_le": float(np.mean(as18_dd <= as18_prim_dd) * 100.0),
        },
        "distribution": {
            "cagr": _describe(as18_cagr), "max_drawdown_abs": _describe(as18_dd),
            "invested_months": _describe(as18_df["invested_months"].to_numpy()),
            "mean_utilization": _describe(as18_df["mean_utilization"].to_numpy()),
            "monthly_state_switches": _describe(as18_df["monthly_state_switches"].to_numpy()),
        },
    }

    # Retrospective fixed SPY/cash allocation targeting AS19 measured mean equity exposure.
    measured_exposure = float(np.mean(np.asarray(primary_res["daily_equity"]) / np.asarray(primary_res["daily_nav"])))
    as17 = a1["as17_signals"]
    monthly_sched = {d: [(spy_i, measured_exposure)] for d in as17["signals"]}
    fixed_res = simulate_etf_schedule(raw, monthly_sched, cost_bps=10.0, starting_capital=cap,
                                      start_date=start, end_date=end, record_details=True)
    spy_nav = np.asarray(a1["results"]["SPY_10bp"]["daily_nav"], dtype=float) if "SPY_10bp" in a1["results"] else None
    fixed_m = account_metrics(fixed_res, starting_capital=cap, spy_nav=spy_nav)
    fixed_reference = {
        "label": "RETROSPECTIVE_REFERENCE_FIXED_SPY_CASH_MATCHED_AS19_MEAN_EQUITY_EXPOSURE",
        "target_weight_spy": measured_exposure,
        "rebalancing": "monthly at completed month-end close, next regular open, same 10 bp per-side costs",
        "retrospective_warning": "Reference uses AS19's full-sample measured mean equity exposure; not a tradeable ex-ante allocation.",
        "metrics": fixed_m,
        "ending_nav": float(fixed_res["ending_nav"]), "cagr": float(fixed_m["cagr"]),
        "max_drawdown_abs": float(fixed_m["max_drawdown_abs"]),
        "mean_utilization": float(fixed_m["mean_utilization"]),
    }
    out = {
        "as19_circular_shifts": as19_summary,
        "as18_circular_shifts": as18_summary,
        "fixed_exposure_reference": fixed_reference,
        "files": {"as19_circular_shifts": str(out_dir / "as19_circular_shifts.parquet"),
                  "as18_circular_shifts": str(out_dir / "as18_circular_shifts.parquet")},
    }
    write_json(out_dir / "a3_circular_shifts.json", out)
    log.log(f"A3: enumerated AS19 {len(df)} shifts / AS18 {len(as18_df)} lags; fixed exposure reference completed")
    return out


def remove_spell_targets(seq: np.ndarray, rel_exit: int, rel_reentry: int | None) -> np.ndarray:
    """Return targets with one cash spell's exit and paired re-entry removed."""
    modified = np.asarray(seq, dtype=int).copy()
    stop = int(rel_reentry) if rel_reentry is not None else len(modified)
    modified[rel_exit:stop] = 1
    return modified


def a4_as19_spell_removals(config: Mapping[str, Any], raw: Mapping[str, Any], a1: Mapping[str, Any],
                           a2: Mapping[str, Any], log: Any) -> dict[str, Any]:
    cap = float(config["etf"]["starting_capital"])
    start = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    start_idx, end_idx = raw["s_idx"][start], raw["s_idx"][end]
    spy_i = raw["tickers"].index(raw["benchmark"])
    seq = np.asarray(a1["independent_state"]["AS19_opening_targets"], dtype=int).copy()
    primary_res = a1["results"]["AS19_10bp"]
    base_metrics = account_metrics(primary_res, starting_capital=cap)
    rows = []
    for sp in a2["spells"]:
        rel_exit = int(sp["exit_relative_index"])
        rel_reentry = sp["reentry_relative_index"]
        # Removing the exit and paired re-entry keeps the position invested through
        # the entire cash spell, including the exit open session.
        modified = remove_spell_targets(seq, rel_exit, rel_reentry)
        sched = schedule_from_opening_targets(raw["sessions"], start_idx, end_idx, modified, spy_i)
        res = simulate_etf_schedule(raw, sched, cost_bps=10.0, starting_capital=cap,
                                    start_date=start, end_date=end, record_details=False)
        m = account_metrics(res, starting_capital=cap)
        delta_cagr = float(m["cagr"] - base_metrics["cagr"])
        delta_dd_abs = float(m["max_drawdown_abs"] - base_metrics["max_drawdown_abs"])
        rows.append({
            "spell_id": int(sp["spell_id"]),
            "exit_decision_date": sp["exit_decision_date"],
            "exit_execution_date": sp["exit_execution_date"],
            "reentry_decision_date": sp["reentry_decision_date"],
            "reentry_execution_date": sp["reentry_execution_date"],
            "is_open_ended": bool(sp["is_open_ended"]),
            "cash_sessions": int(sp["cash_sessions"]),
            "spy_return_while_out": float(sp["spy_return_while_out"]),
            "baseline_ending_nav": float(primary_res["ending_nav"]),
            "baseline_cagr": float(base_metrics["cagr"]),
            "baseline_max_drawdown_signed": float(base_metrics["max_drawdown_signed"]),
            "baseline_max_drawdown_abs": float(base_metrics["max_drawdown_abs"]),
            "modified_ending_nav": float(res["ending_nav"]),
            "modified_cagr": float(m["cagr"]),
            "modified_max_drawdown_signed": float(m["max_drawdown_signed"]),
            "modified_max_drawdown_abs": float(m["max_drawdown_abs"]),
            "delta_ending_nav": float(res["ending_nav"] - primary_res["ending_nav"]),
            "delta_cagr_pp": float(delta_cagr * 100.0),
            "delta_max_drawdown_abs_pp": float(delta_dd_abs * 100.0),
            "delta_max_drawdown_signed_pp": float((m["max_drawdown_signed"] - base_metrics["max_drawdown_signed"]) * 100.0),
            "note": "open-ended final cash spell removed; remains invested through final close" if sp["is_open_ended"] else "exit and paired re-entry removed; continuous wealth with other signals unchanged",
        })
    if not rows:
        raise RuntimeError("no AS19 cash spells found")
    max_cagr_row = max(rows, key=lambda r: abs(r["delta_cagr_pp"]))
    max_dd_row = max(rows, key=lambda r: abs(r["delta_max_drawdown_abs_pp"]))
    for r in rows:
        r["largest_influence_cagr"] = r["spell_id"] == max_cagr_row["spell_id"]
        r["largest_influence_drawdown"] = r["spell_id"] == max_dd_row["spell_id"]
    summary = {
        "n_spells": len(rows),
        "baseline_ending_nav": float(primary_res["ending_nav"]),
        "baseline_cagr": float(base_metrics["cagr"]),
        "baseline_max_drawdown_abs": float(base_metrics["max_drawdown_abs"]),
        "delta_cagr_pp_range": [min(r["delta_cagr_pp"] for r in rows), max(r["delta_cagr_pp"] for r in rows)],
        "delta_max_drawdown_abs_pp_range": [min(r["delta_max_drawdown_abs_pp"] for r in rows), max(r["delta_max_drawdown_abs_pp"] for r in rows)],
        "largest_influence_cagr": {
            "spell_id": max_cagr_row["spell_id"], "exit_execution_date": max_cagr_row["exit_execution_date"],
            "reentry_execution_date": max_cagr_row["reentry_execution_date"],
            "delta_cagr_pp": max_cagr_row["delta_cagr_pp"],
            "modified_cagr": max_cagr_row["modified_cagr"],
            "spy_return_while_out": max_cagr_row["spy_return_while_out"],
        },
        "largest_influence_drawdown": {
            "spell_id": max_dd_row["spell_id"], "exit_execution_date": max_dd_row["exit_execution_date"],
            "reentry_execution_date": max_dd_row["reentry_execution_date"],
            "delta_max_drawdown_abs_pp": max_dd_row["delta_max_drawdown_abs_pp"],
            "modified_max_drawdown_abs": max_dd_row["modified_max_drawdown_abs"],
        },
        "no_spell_selection_for_trading": True,
    }
    out_dir = resolve_path(config["paths"]["output_root"]) / str(config["_run_id"])
    write_csv(out_dir / "AS_BASE_VERIFY_01_SPELLS.csv", rows)
    write_json(out_dir / "a4_spells.json", {"summary": summary, "spells": rows})
    log.log(f"A4: {len(rows)} AS19 spell removals completed; CAGR delta range {summary['delta_cagr_pp_range']}")
    return {"summary": summary, "rows": rows}


def b_verify_as17_control(config: Mapping[str, Any], raw: Mapping[str, Any], a1: Mapping[str, Any], log: Any) -> dict[str, Any]:
    cap = float(config["etf"]["starting_capital"])
    start = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    start_idx, end_idx = raw["s_idx"][start], raw["s_idx"][end]
    spy_i = raw["tickers"].index(raw["benchmark"])
    as17 = a1["as17_signals"]
    signals = as17["signals"]
    costs = [float(x) for x in config["etf"]["costs_bps_per_side"]]
    scheduled = {
        "AS17_persistent_top3_63d": ("post_selection_review_control", as17["persistent"]),
        "AS17_entrants_only": ("AS17_primary_reference", as17["primary"]),
        "AS17_rotation_126": ("control_reference", as17["rotation_126"]),
        "AS17_equal_sectors": ("control_reference", as17["equal_sectors"]),
    }
    results_10: dict[str, dict[str, Any]] = {}
    rows = []
    all_results: dict[tuple[str, float], dict[str, Any]] = {}
    for name, (role, sched) in scheduled.items():
        for c in costs:
            res = simulate_etf_schedule(raw, sched, cost_bps=c, starting_capital=cap, start_date=start, end_date=end,
                                        record_details=(c == 10.0))
            all_results[(name, c)] = res
            if c == 10.0:
                results_10[name] = res
    spy_results = {}
    for c in costs:
        spy_results[("SPY_single_purchase", c)] = simulate_spy_single(raw, cost_bps=c, starting_capital=cap,
                                                                      start_date=start, end_date=end, record_details=(c == 10.0))
        spy_results[("SPY_dividend_reinvested", c)] = simulate_spy_reinvested(raw, cost_bps=c, starting_capital=cap,
                                                                             start_date=start, end_date=end, record_details=(c == 10.0))
    results_10["SPY_single_purchase"] = spy_results[("SPY_single_purchase", 10.0)]
    results_10["SPY_dividend_reinvested"] = spy_results[("SPY_dividend_reinvested", 10.0)]
    spy_nav_by_cost = {c: np.asarray(spy_results[("SPY_single_purchase", c)]["daily_nav"], dtype=float) for c in costs}
    all_strategy_names = list(scheduled.keys()) + ["SPY_single_purchase", "SPY_dividend_reinvested"]
    for name in all_strategy_names:
        role = scheduled[name][0] if name in scheduled else ("benchmark" if name == "SPY_single_purchase" else "benchmark_sensitivity")
        for c in costs:
            res = all_results[(name, c)] if name in scheduled else spy_results[(name, c)]
            m = account_metrics(res, starting_capital=cap,
                                spy_nav=(spy_nav_by_cost[c] if name not in {"SPY_single_purchase", "SPY_dividend_reinvested"} else None))
            annual = {f"annual_return_{y['year']}{'_partial' if y['partial'] else ''}": y["return"] for y in m.get("annual_returns", [])}
            row = {
                "strategy": name, "role": role, "cost_bps": float(c), "ending_nav": m["ending_nav"],
                "cagr": m["cagr"], "total_return": m["total_return"],
                "annualized_volatility": m["annualized_volatility"],
                "max_drawdown_signed": m["max_drawdown_signed"], "max_drawdown_abs": m["max_drawdown_abs"],
                "turnover": m["annualized_traded_notional_over_mean_nav"],
                "actual_mean_utilization": m["mean_utilization"],
                "fees": m["fees"], "dividends_accrued": m["dividends_accrued"],
                "fills": m["fills"], "buys": m["buys"], "sells": m["sells"],
                "gap_vs_spy_pp": m.get("gap_vs_spy_pp"),
                **annual,
            }
            rows.append(row)
            all_results[(name, c)] = res
    # Delay one regular session at 10bp for scheduled monthly strategies.
    delay_rows = []
    for name, sched in [(k, v[1]) for k, v in scheduled.items()]:
        res = simulate_etf_schedule(raw, sched, cost_bps=10.0, starting_capital=cap, start_date=start, end_date=end,
                                    delay_rebalance_sessions=1, record_details=False)
        m = account_metrics(res, starting_capital=cap)
        delay_rows.append({
            "strategy": name, "delay_sessions": 1, "cost_bps": 10.0,
            "delay_ending_nav": m["ending_nav"], "delay_cagr": m["cagr"],
            "delay_max_drawdown_signed": m["max_drawdown_signed"],
            "delay_max_drawdown_abs": m["max_drawdown_abs"],
            "delay_turnover": m["annualized_traded_notional_over_mean_nav"],
            "delay_mean_utilization": m["mean_utilization"],
        })
    # Add delay columns to 10bp side-by-side rows.
    delay_map = {r["strategy"]: r for r in delay_rows}
    for r in rows:
        if r["cost_bps"] == 10.0 and r["strategy"] in delay_map:
            for k, v in delay_map[r["strategy"]].items():
                if k not in {"strategy", "delay_sessions", "cost_bps"}:
                    r[k] = v
        else:
            for k in ("delay_ending_nav", "delay_cagr", "delay_max_drawdown_signed", "delay_max_drawdown_abs", "delay_turnover", "delay_mean_utilization"):
                r.setdefault(k, None)

    # Year-dropped cumulative relative returns without resetting capital.
    dates = list(results_10["SPY_single_purchase"]["daily_dates"])
    def daily_returns(nav: np.ndarray) -> np.ndarray:
        nav = np.asarray(nav, dtype=float)
        return np.diff(np.r_[cap, nav]) / np.r_[cap, nav][:-1]
    bench_navs = {
        "SPY_single_purchase_10bp": np.asarray(results_10["SPY_single_purchase"]["daily_nav"], dtype=float),
        "SPY_dividend_reinvested_10bp": np.asarray(results_10["SPY_dividend_reinvested"]["daily_nav"], dtype=float),
    }
    full_years = [y["year"] for y in account_metrics(results_10["SPY_single_purchase"], starting_capital=cap)["annual_returns"] if not y["partial"]]
    drop_rows = []
    for sname in scheduled.keys():
        s_nav = np.asarray(results_10[sname]["daily_nav"], dtype=float)
        sr = daily_returns(s_nav)
        for bname, b_nav in bench_navs.items():
            br = daily_returns(b_nav)
            for y in full_years:
                keep = np.array([d.year != y for d in dates], dtype=bool)
                s_cum = float(np.prod(1.0 + sr[keep]) - 1.0) if keep.any() else 0.0
                b_cum = float(np.prod(1.0 + br[keep]) - 1.0) if keep.any() else 0.0
                drop_rows.append({
                    "strategy": sname, "benchmark": bname, "dropped_full_year": int(y),
                    "days_retained": int(np.sum(keep)), "strategy_cumulative_return": s_cum,
                    "benchmark_cumulative_return": b_cum,
                    "relative_cumulative_return_pp": float((s_cum - b_cum) * 100.0),
                    "strategy_ending_wealth_multiple": float(1.0 + s_cum),
                    "benchmark_ending_wealth_multiple": float(1.0 + b_cum),
                    "definition": "compound aligned daily returns excluding dropped calendar year; no capital reset",
                })

    # Contributions of continuing leaders and new entrants in persistent top3 control.
    persist = results_10["AS17_persistent_top3_63d"]
    holdings_daily = persist.get("daily_holdings") or []
    meta = as17["meta"]
    ticker_to_idx = {tk: i for i, tk in enumerate(raw["tickers"])}
    # Build month holding periods.
    periods = []
    for j, sig in enumerate(signals):
        si = raw["s_idx"][sig]
        entry_t = si + 1
        next_entry_t = raw["s_idx"][signals[j + 1]] + 1 if j + 1 < len(signals) else None
        if not (start_idx <= entry_t <= end_idx):
            continue
        exit_t = next_entry_t - 1 if next_entry_t is not None and next_entry_t <= end_idx else end_idx
        exit_is_open = next_entry_t is not None and next_entry_t <= end_idx
        category = {tk: ("continuing_leader" if tk in set(meta[j]["continuing"]) else "new_entrant") for tk in meta[j]["top3"]}
        held = holdings_daily[entry_t - start_idx] if entry_t - start_idx < len(holdings_daily) else {}
        periods.append({
            "j": j, "signal_date": str(sig), "entry_t": int(entry_t), "exit_t": int(exit_t),
            "next_entry_t": int(next_entry_t) if next_entry_t is not None else None,
            "exit_is_open": bool(exit_is_open), "category": category,
            "top3": list(meta[j]["top3"]), "held": held,
        })
    month_detail = []
    gross_by_cat = defaultdict(float)
    gross_by_year_cat = defaultdict(float)
    for p in periods:
        entry_t = p["entry_t"]
        for tk in p["top3"]:
            a = ticker_to_idx[tk]
            cat = p["category"][tk]
            qty = float(p["held"].get(a, 0.0))
            entry_px = float(raw["opens"][a, entry_t])
            div_end_t = p["next_entry_t"] if p["next_entry_t"] is not None and p["next_entry_t"] <= end_idx else end_idx
            if p["next_entry_t"] is not None and p["next_entry_t"] <= end_idx:
                exit_px = float(raw["opens"][a, p["next_entry_t"]])
            else:
                exit_px = float(raw["closes"][a, end_idx])
            # Apply splits after the entry open through the period boundary.
            shares_at = qty
            dividends_cash = 0.0
            div_ps_unadjusted = 0.0
            for s in range(entry_t + 1, div_end_t + 1):
                for split_a, ratio in raw["splits_by_session"].get(s, []):
                    if int(split_a) == a:
                        shares_at *= float(ratio)
                for ev in raw["dividends_by_session"].get(s, []):
                    if int(ev["asset_idx"]) == a:
                        cash_ps = float(ev["cash_amount"])
                        div_ps_unadjusted += cash_ps
                        dividends_cash += shares_at * cash_ps
            gross = shares_at * exit_px - qty * entry_px + dividends_cash
            gross_by_cat[cat] += gross
            year_key = int(sig.year)
            gross_by_year_cat[(year_key, cat)] += gross
            month_detail.append({
                "signal_date": p["signal_date"], "entry_date": str(raw["sessions"][entry_t]),
                "exit_date": str(raw["sessions"][p["next_entry_t"] if p["next_entry_t"] is not None and p["next_entry_t"] <= end_idx else end_idx]),
                "ticker": tk, "category": cat,
                "shares_after_entry_open": qty, "shares_at_exit_after_splits": shares_at,
                "entry_open": entry_px, "exit_price_used": exit_px,
                "dividends_per_share_in_period": div_ps_unadjusted,
                "dividends_cash_in_period": dividends_cash, "gross_pnl_dollars": gross,
            })
    # Fees attributed to holding-period category by fill.
    entry_to_period = {p["entry_t"]: p for p in periods}
    prev_by_next_entry = {p["next_entry_t"]: p for p in periods if p["next_entry_t"] is not None}
    fill_rows = persist["fills_df"].to_dicts()
    fees_by_cat = defaultdict(float)
    fees_by_year_cat = defaultdict(float)
    unassigned_fee = 0.0
    for f in fill_rows:
        t = int(f["session_index"])
        a = int(f["asset_id"])
        side = str(f["side"])
        reason = str(f["reason"])
        fee = float(f["fee"])
        cat, yr = None, raw["sessions"][t].year
        if reason == "final_liquidation":
            p = periods[-1]
            # identify ticker category in last period
            tk = f["ticker"]
            cat = p["category"].get(tk)
            yr = int(date.fromisoformat(p["signal_date"]).year)
        elif side == "buy" and t in entry_to_period:
            p = entry_to_period[t]
            tk = f["ticker"]
            cat = p["category"].get(tk)
            yr = int(date.fromisoformat(p["signal_date"]).year)
        elif side == "sell" and t in prev_by_next_entry:
            p = prev_by_next_entry[t]
            tk = f["ticker"]
            cat = p["category"].get(tk)
            yr = int(date.fromisoformat(p["signal_date"]).year)
        if cat is None:
            unassigned_fee += fee
            continue
        fees_by_cat[cat] += fee
        fees_by_year_cat[(yr, cat)] += fee
    total_gross = float(sum(gross_by_cat.values()))
    total_fees = float(sum(fees_by_cat.values()) + unassigned_fee)
    total_net = total_gross - total_fees
    actual_pnl = float(persist["ending_nav"] - cap)
    contrib_rows = []
    for cat in ("continuing_leader", "new_entrant"):
        gross = float(gross_by_cat.get(cat, 0.0))
        fees = float(fees_by_cat.get(cat, 0.0))
        net = gross - fees
        contrib_rows.append({
            "category": cat, "months_with_holdings": int(sum(1 for m in meta if (len(m["continuing"]) if cat == "continuing_leader" else len(m["entrants"])) > 0)),
            "average_names_per_month": float(np.mean([len(m["continuing"]) if cat == "continuing_leader" else len(m["entrants"]) for m in meta])),
            "gross_pnl_dollars": gross, "fees_dollars": fees, "net_pnl_dollars": net,
            "share_of_gross_pnl": gross / total_gross if abs(total_gross) > 1e-12 else None,
            "share_of_total_net_pnl": net / actual_pnl if abs(actual_pnl) > 1e-12 else None,
            "contribution_to_total_return_pp": net / cap * 100.0,
        })
    contrib_year_rows = []
    years_all = sorted({y for y, _ in gross_by_year_cat})
    for yr in years_all:
        for cat in ("continuing_leader", "new_entrant"):
            g = float(gross_by_year_cat.get((yr, cat), 0.0))
            f = float(fees_by_year_cat.get((yr, cat), 0.0))
            contrib_year_rows.append({"year": yr, "category": cat, "gross_pnl_dollars": g,
                                      "fees_dollars": f, "net_pnl_dollars": g - f})
    contribution_reconciliation = {
        "gross_pnl_dollars": total_gross, "assigned_fees_dollars": float(sum(fees_by_cat.values())),
        "unassigned_fees_dollars": float(unassigned_fee), "net_pnl_dollars": total_net,
        "actual_ending_nav_minus_start": actual_pnl,
        "difference_dollars": float(total_net - actual_pnl),
        "status": "PASSED" if abs(total_net - actual_pnl) <= 0.01 else "FAILED",
        "fills_considered": len(fill_rows),
    }

    # Pre-2020 common-period availability.
    bar_files = [Path(p) for p in raw["validation"]["bar_files"]]
    years_available = sorted({int(p.parent.name.split("=")[1]) for p in bar_files if "=" in p.parent.name})
    pre_2020 = {
        "status": "NOT_RUN",
        "reason": "No pre-2020 local ETF daily bar partitions exist in the frozen source. Earliest local ETF session is 2020-01-02; full warmup for frozen AS19 126/63 and AS17/AS06 63/126 rules cannot be constructed before the 2020 warmup already used. No new sources or endpoint extension authorized.",
        "bar_year_partitions": years_available,
        "earliest_session": raw["validation"]["first_session"],
        "warmup_start": config["dates"]["warmup_start"],
        "checked_bar_files": len(bar_files),
    }
    out_dir = resolve_path(config["paths"]["output_root"]) / str(config["_run_id"])
    write_csv(out_dir / "as17_side_by_side.csv", rows)
    write_csv(out_dir / "as17_year_drop.csv", drop_rows)
    write_csv(out_dir / "as17_delay.csv", delay_rows)
    write_csv(out_dir / "as17_contributions_monthly.csv", month_detail)
    write_csv(out_dir / "as17_contributions_aggregate.csv", contrib_rows)
    write_csv(out_dir / "as17_contributions_by_year.csv", contrib_year_rows)
    # Reconciliation to original AS17 report 10bp values.
    as17_targets = {
        "AS17_persistent_top3_63d": 204359.03,
        "AS17_entrants_only": 133897.62,
        "AS17_rotation_126": 156370.40,
        "AS17_equal_sectors": 193507.96,
        "SPY_single_purchase": 195733.18,
        "SPY_dividend_reinvested": 199904.59,
    }
    recon = {}
    for name, target in as17_targets.items():
        val = float(results_10[name]["ending_nav"])
        recon[name] = {"independent_ending_nav": val, "reported_ending_nav_10bp": target,
                       "abs_difference": abs(val - target), "within_one_cent": abs(val - target) <= 0.01}
    checks = [
        _check(f"B_reconcile_{name}", "B_AS17", "PASSED" if v["within_one_cent"] else "FAILED",
               f"independent {money(v['independent_ending_nav'])} vs original {money(v['reported_ending_nav_10bp'])}", details=v)
        for name, v in recon.items()
    ]
    checks.append(_check("B_persistent_contribution_reconciliation", "B_AS17", contribution_reconciliation["status"],
                         f"net attribution {money(total_net)} vs actual P&L {money(actual_pnl)}; diff {contribution_reconciliation['difference_dollars']:.6f}",
                         details=contribution_reconciliation))
    checks.append(_check("pre_2020_common_period_availability", "Handoff", "NOT_RUN", pre_2020["reason"], details=pre_2020))
    out = {
        "side_by_side_rows": rows, "delay_rows": delay_rows, "year_drop_rows": drop_rows,
        "contributions": {"aggregate": contrib_rows, "by_year": contrib_year_rows,
                          "reconciliation": contribution_reconciliation, "monthly_detail": month_detail},
        "reconciliation_10bp": recon, "pre_2020_common_period": pre_2020, "checks": checks,
        "full_years_dropped": full_years,
        "results_10bp": results_10,
        "all_results": all_results,
        "spy_results": spy_results,
    }
    write_json(out_dir / "b_as17_verification.json", {k: v for k, v in out.items() if k not in {"results_10bp", "all_results", "spy_results"}})
    log.log(f"B: AS17 side-by-side, year-drop and contribution verification completed; attribution diff {contribution_reconciliation['difference_dollars']:.2e}")
    return out
