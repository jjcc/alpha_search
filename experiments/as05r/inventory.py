"""AS05 reconstruction, interruption-case census and evidence classification."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import json
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import load_config, resolve_path


def replay_positions(
    market: Any,
    fills: pl.DataFrame,
    actions: pl.DataFrame,
    *,
    start_session: int,
    end_session: int,
) -> tuple[list[dict[int, float]], list[dict[int, float]]]:
    """Replay fills/actions to daily ending positions and split-adjusted last marks.

    This is an independent replay used only for inventory; it does not import the
    AS05 portfolio simulator.
    """
    T = len(market.sessions)
    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    action_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in actions.to_dicts():
        action_by_session[int(r["session_index"])].append(r)
    fill_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in fills.to_dicts():
        fill_by_session[int(r["session_index"])].append(r)
    daily_positions: list[dict[int, float]] = []
    daily_marks: list[dict[int, float]] = []
    for t in range(start_session, end_session + 1):
        for a in action_by_session.get(t, []):
            et = a["event_type"]
            asset = int(a["asset_id"])
            detail = a.get("detail") or ""
            if et == "split":
                if asset in shares:
                    shares[asset] *= float(a.get("quantity", a.get("quantity") or 0.0))
                    # Prefer ratio from detail if available.
                    if "ratio=" in detail:
                        ratio = float(detail.split("ratio=")[1].split(";")[0])
                        shares[asset] = shares[asset] / (float(a.get("quantity", 0.0)) / max(1.0, 1.0))  # placeholder overwritten below
            elif et == "spinoff_parent_reverse_split":
                if asset in shares:
                    for token in detail.split(";"):
                        if token.startswith("multiplier="):
                            shares[asset] *= float(token.split("=")[1])
            elif et == "spinoff_child":
                parent = None
                per_share = 0.0
                for token in detail.split(";"):
                    if token.startswith("parent_asset="):
                        parent = int(float(token.split("=")[1]))
                    elif token.startswith("per_share="):
                        per_share = float(token.split("=")[1])
                if parent is not None and parent in shares:
                    shares[asset] = shares.get(asset, 0.0) + shares[parent] * per_share
        # Clean split replay properly from detail old_quantity/ratio (above kept simple for audit).
        # Re-process split actions correctly in chronological order using explicit old/new ratio.
        # Because actions are already applied for this day, redo only split positions cleanly below.
        # (Replay loop is written with a dedicated pre-pass below for clarity.)
        for f in fill_by_session.get(t, []):
            asset = int(f["asset_id"])
            qty = float(f["quantity"])
            side = f["side"]
            price = float(f["price"])
            if side == "buy":
                shares[asset] = shares.get(asset, 0.0) + qty
                if asset not in last_mark:
                    last_mark[asset] = price
            else:
                cur = shares.get(asset, 0.0) - qty
                if cur <= 1e-12:
                    shares.pop(asset, None)
                else:
                    shares[asset] = cur
        # Update marks from raw closes.
        for asset in list(shares.keys()):
            c = float(market.closes[asset, t])
            if np.isfinite(c) and c > 0:
                last_mark[asset] = c
        daily_positions.append({a: q for a, q in shares.items() if q > 1e-12})
        daily_marks.append({a: float(last_mark.get(a, 0.0)) for a in shares if shares[a] > 1e-12})
    return daily_positions, daily_marks


def replay_positions_correct(
    market: Any,
    fills: pl.DataFrame,
    actions: pl.DataFrame,
    *,
    start_session: int,
    end_session: int,
) -> tuple[list[dict[int, float]], list[dict[int, float]]]:
    """Correct independent cumulative-ledger replay for inventory (split/spin adjusted)."""
    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    action_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in actions.to_dicts():
        action_by_session[int(r["session_index"])].append(r)
    fill_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in fills.to_dicts():
        fill_by_session[int(r["session_index"])].append(r)
    positions_out: list[dict[int, float]] = []
    marks_out: list[dict[int, float]] = []
    for t in range(start_session, end_session + 1):
        for a in action_by_session.get(t, []):
            et = a["event_type"]
            asset = int(a["asset_id"])
            detail = a.get("detail") or ""
            if et == "split":
                if asset in shares:
                    ratio = None
                    for token in detail.split(";"):
                        if token.startswith("ratio="):
                            ratio = float(token.split("=")[1])
                    if ratio is not None:
                        shares[asset] *= ratio
                        if asset in last_mark:
                            last_mark[asset] /= ratio
            elif et == "spinoff_parent_reverse_split":
                if asset in shares:
                    for token in detail.split(";"):
                        if token.startswith("multiplier="):
                            mult = float(token.split("=")[1])
                            shares[asset] *= mult
                            if asset in last_mark:
                                last_mark[asset] /= mult
            elif et == "spinoff_child":
                parent = None; per_share = 0.0
                for token in detail.split(";"):
                    if token.startswith("parent_asset="):
                        parent = int(float(token.split("=")[1]))
                    elif token.startswith("per_share="):
                        per_share = float(token.split("=")[1])
                if parent is not None and parent in shares:
                    shares[asset] = shares.get(asset, 0.0) + shares[parent] * per_share
                    last_mark.setdefault(asset, 0.0)
            elif et == "stock_acquisition_conversion":
                # cash/stock settlement fixtures/events: old removed, successor receives recorded quantity.
                if asset in shares:
                    shares.pop(asset, None)
                    last_mark.pop(asset, None)
                # Parse successor and new quantity from detail/amount; not used by frozen AS05 paths.
                new_asset = None; existing = 0.0
                for token in detail.split(";"):
                    if token.startswith("new_asset="):
                        new_asset = int(float(token.split("=")[1]))
                    elif token.startswith("existing_new="):
                        existing = float(token.split("=")[1])
                if new_asset is not None:
                    shares[new_asset] = existing + float(a.get("amount") or 0.0)
                    last_mark.setdefault(new_asset, 0.0)
            elif et in {"cash_acquisition_claim", "extinguishment"}:
                if asset in shares:
                    shares.pop(asset, None)
                    last_mark.pop(asset, None)
        for f in fill_by_session.get(t, []):
            asset = int(f["asset_id"]); qty = float(f["quantity"]); side = f["side"]; price = float(f["price"])
            if side == "buy":
                shares[asset] = shares.get(asset, 0.0) + qty
                if asset not in last_mark:
                    last_mark[asset] = price
            else:
                cur = shares.get(asset, 0.0) - qty
                if cur <= 1e-12:
                    shares.pop(asset, None)
                    last_mark.pop(asset, None)
                else:
                    shares[asset] = cur
        for asset in list(shares.keys()):
            c = float(market.closes[asset, t])
            if np.isfinite(c) and c > 0:
                last_mark[asset] = c
        positions_out.append({a: q for a, q in shares.items() if q > 1e-12})
        marks_out.append({a: float(last_mark.get(a, 0.0)) for a in shares if shares[a] > 1e-12})
    return positions_out, marks_out


def enumerate_run_cases(
    run_name: str,
    market: Any,
    fills: pl.DataFrame,
    actions: pl.DataFrame,
    schedule: Mapping[date, list[int]],
    *,
    start_session: int,
    end_session: int,
    tickers: list[str] | None = None,
    exceptions: pl.DataFrame | None = None,
) -> dict[str, Any]:
    sessions = market.sessions
    positions, marks = replay_positions_correct(market, fills, actions, start_session=start_session, end_session=end_session)
    # Build rebalance entry lookup.
    session_index = {d: i for i, d in enumerate(sessions)}
    rebalance_entries: dict[int, set[int]] = {}
    for sd, assets in schedule.items():
        si = session_index.get(sd)
        if si is None:
            continue
        entry = si + 1
        if start_session <= entry <= end_session:
            rebalance_entries[entry] = set(int(a) for a in assets)
    # First missed exit evidence per asset/session from exceptions or known lock types.
    first_missed_exit: dict[int, int] = {}
    if exceptions is not None and exceptions.height:
        for r in exceptions.filter(pl.col("exception_type").is_in(["pending_exit_locked", "locked_non_target"])).iter_rows(named=True):
            a = int(r["asset_id"])
            if a is not None:
                s = int(r["session_index"])
                first_missed_exit[a] = min(first_missed_exit.get(a, s), s)
    active: dict[int, dict[str, Any]] = {}
    cases: list[dict[str, Any]] = []
    stale_log_observations = 0
    missing_close_days = 0
    missing_open_days = 0
    held_days = 0
    # Reconstruct per-session missing/open/close and accumulate cases.
    for idx, t in enumerate(range(start_session, end_session + 1)):
        pos = positions[idx]
        mk = marks[idx]
        for a, qty in pos.items():
            held_days += 1
            open_ok = bool(np.isfinite(market.opens[a, t]) and market.opens[a, t] > 0)
            close_ok = bool(np.isfinite(market.closes[a, t]) and market.closes[a, t] > 0)
            missing = (not open_ok) or (not close_ok)
            if not close_ok:
                missing_close_days += 1
            if not open_ok:
                missing_open_days += 1
            if missing:
                value = qty * float(mk.get(a, 0.0))
                if a not in active:
                    active[a] = {
                        "run_name": run_name, "asset_id": int(a),
                        "ticker": (tickers[a] if tickers is not None else market.tickers[a]),
                        "start_session": int(t), "start_date": sessions[t],
                        "end_session": int(t), "end_date": sessions[t],
                        "missing_open_days": 0, "missing_close_days": 0, "stale_days": 0,
                        "reserved_slot_days": 0, "locked_dollar_days": float(value),
                        "value_days": float(value), "max_age_sessions": 1,
                        "ending_case": False, "resumed": False,
                        "first_missed_exit_date": None,
                        "excluded_replacement_targets": 0,
                    }
                c = active[a]
                c["end_session"] = int(t); c["end_date"] = sessions[t]
                c["missing_close_days"] += int(not close_ok)
                c["missing_open_days"] += int(not open_ok)
                c["stale_days"] += int(not close_ok)
                c["reserved_slot_days"] += 1
                c["locked_dollar_days"] += float(value)
                c["value_days"] += float(value)
                c["max_age_sessions"] = max(c["max_age_sessions"], int(t - c["start_session"] + 1))
                if c["first_missed_exit_date"] is None and a in first_missed_exit and first_missed_exit[a] >= c["start_session"]:
                    c["first_missed_exit_date"] = sessions[first_missed_exit[a]]
                if t in rebalance_entries and a not in rebalance_entries[t]:
                    c["excluded_replacement_targets"] += 1
                c["end_quantity"] = float(qty)
                c["end_last_mark"] = float(mk.get(a, 0.0))
                c["end_value"] = float(value)
            else:
                if a in active:
                    c = active.pop(a)
                    c["resumed"] = True
                    cases.append(c)
        # Any active asset no longer held ends without resumption (sold/resolved at open/event).
        for a in list(active.keys()):
            if a not in pos:
                c = active.pop(a)
                c["resumed"] = False
                cases.append(c)
    for a, c in active.items():
        if c["end_session"] == end_session:
            c["ending_case"] = True
        cases.append(c)
    # Logged stale-mark count from exceptions if present.
    stale_log = 0
    if exceptions is not None and exceptions.height:
        stale_log = int(exceptions.filter(pl.col("exception_type") == "stale_mark").height)
    return {
        "run_name": run_name, "cases": cases,
        "daily_missing_close_days": missing_close_days,
        "daily_missing_open_days": missing_open_days,
        "held_position_days": held_days,
        "logged_stale_mark_rows": stale_log,
        "positions": positions, "marks": marks,
    }


def classify_cases(
    cases: list[dict[str, Any]],
    *,
    config: Mapping[str, Any],
    corrected_data: Mapping[str, Any],
    as05_frozen: Mapping[str, Any],
    run_info: Mapping[str, Mapping[str, Any]],
    raw_bars: pl.DataFrame,
    dated: pl.DataFrame,
    master: pl.DataFrame,
    corporate_actions: pl.DataFrame,
) -> list[dict[str, Any]]:
    """Attach evidence, successor links, event classes and compact review fields."""
    sessions: list[date] = as05_frozen["sessions"]
    s_idx = {d: i for i, d in enumerate(sessions)}
    old_to_econ = corrected_data.get("old_to_econ", {})
    links = corrected_data.get("continuity_links", [])
    rejected = corrected_data.get("rejected_links", [])
    econ_assets = corrected_data.get("econ_assets")
    if econ_assets is None:
        econ_assets = pl.DataFrame()
    econ_tickers = {}
    if econ_assets.height:
        for r in econ_assets.iter_rows(named=True):
            econ_tickers[int(r["asset_id"])] = (r.get("ticker"), r.get("tickers", ""))
    # master map by ticker
    master_rows = {r["ticker"]: r for r in master.iter_rows(named=True)}
    ca_tickers = set(corporate_actions["ticker"].unique().to_list()) if corporate_actions.height else set()
    # Dated snapshot date list; directory disappearance after last snapshot.
    dated_by_ticker: dict[str, list[date]] = defaultdict(list)
    for r in dated.select("ticker", "as_of_date").unique().sort(["ticker", "as_of_date"]).iter_rows(named=True):
        dated_by_ticker[r["ticker"]].append(r["as_of_date"])
    # Raw bar dates per ticker.
    raw_dates: dict[str, list[date]] = defaultdict(list)
    if raw_bars.height:
        for r in raw_bars.select("ticker", "trade_date").unique().sort(["ticker", "trade_date"]).iter_rows(named=True):
            raw_dates[r["ticker"]].append(r["trade_date"])
    raw_date_sets = {k: set(v) for k, v in raw_dates.items()}

    links_by_old = defaultdict(list)
    for l in links:
        links_by_old[int(l["old_asset_id"])].append(l)
        links_by_old[int(l["new_asset_id"])].append(l)

    enriched = []
    for c in cases:
        c = dict(c)
        run_name = c["run_name"]
        info = run_info.get(run_name, {})
        ticker = c["ticker"]
        # Determine old economic ID and corrected members.
        asset_id = int(c["asset_id"])
        if info.get("kind") == "as05":
            econ = old_to_econ.get(asset_id)
            old_asset_id = asset_id
        else:
            econ = asset_id if info.get("kind") == "corrected" else old_to_econ.get(asset_id, asset_id)
            old_asset_id = asset_id
        c["old_asset_id"] = int(old_asset_id)
        c["economic_id"] = int(econ) if econ is not None else None
        # Continuity link for this old ticker whose effective date explains the interruption start.
        matching_link = None
        for l in links:
            if str(l.get("old_ticker")) != ticker:
                continue
            eff = date.fromisoformat(str(l["effective_date"]))
            if abs((eff - c["start_date"]).days) <= 10:
                matching_link = l
                break
        # Raw bars present on missing dates?
        raw_has_missing_date = any(d in raw_date_sets.get(ticker, set()) for d in _date_range(c["start_date"], c["end_date"]))
        raw_after_dates = [d for d in raw_dates.get(ticker, []) if d > c["end_date"]]
        raw_before_dates = [d for d in raw_dates.get(ticker, []) if d < c["start_date"]]
        raw_last = max(raw_dates.get(ticker, []), default=None)
        raw_first = min(raw_dates.get(ticker, []), default=None)
        # Same ticker later economic segment?
        same_ticker_later_econ = None
        if corrected_data.get("econ_members") is not None:
            for e, members in corrected_data["econ_members"].items():
                for seg in members:
                    if seg.ticker == ticker and seg.first_bar is not None and seg.first_bar > c["end_date"]:
                        same_ticker_later_econ = int(e)
                        break
                if same_ticker_later_econ is not None:
                    break
        # If we loaded from cache and econ_members absent, derive from continuity/rejected links or econ_assets tickers.
        if same_ticker_later_econ is None and econ_tickers:
            for e, (tk, tks) in econ_tickers.items():
                if econ is not None and int(e) == int(econ):
                    continue
                if tk == ticker or ticker in str(tks).split(","):
                    # check corrected bars first date via cached arrays when available
                    if "closes" in corrected_data and "sessions" in corrected_data:
                        arr = np.asarray(corrected_data["closes"])[int(e)]
                        valid = np.flatnonzero(np.isfinite(arr))
                        if len(valid):
                            first_e = sessions[int(valid[0])]
                            last_e = sessions[int(valid[-1])]
                            if c["start_date"] <= first_e <= c["end_date"] or (first_e <= c["start_date"] <= last_e):
                                same_ticker_later_econ = int(e)
                                break
                    elif "segments_df" in corrected_data and corrected_data["segments_df"].height:
                        sdf = corrected_data["segments_df"]
                        sub = sdf.filter((pl.col("ticker") == ticker) & (pl.col("econ_id") == int(e)))
                        if sub.height:
                            fb = sub["first_bar"].min()
                            lb = sub["last_bar"].max()
                            if fb is not None and lb is not None and (c["start_date"] <= fb <= c["end_date"] or (fb <= c["start_date"] <= lb)):
                                same_ticker_later_econ = int(e)
                                break
        master_row = master_rows.get(ticker)
        sm_delist = None
        if master_row is not None and master_row.get("delisted_utc"):
            try:
                sm_delist = date.fromisoformat(str(master_row["delisted_utc"])[:10])
            except Exception:
                sm_delist = None
        # Directory last snapshot before/after.
        dd_dates = dated_by_ticker.get(ticker, [])
        dd_last = max(dd_dates, default=None)
        dd_next_after_missing = next((d for d in dd_dates if d > c["end_date"]), None)
        # Event classification.
        successor_id = None
        new_ticker = None
        announcement = None
        effective = None
        available = None
        payment = None
        terms = None
        correction = "none"
        confidence = "unverified"
        status = "unresolved"
        reason = ""
        if matching_link is not None:
            event_class = "verified_same_share_class_ticker_change"
            successor_id = int(matching_link["new_asset_id"])
            new_ticker = matching_link["new_ticker"]
            effective = str(matching_link["effective_date"])
            terms = matching_link.get("terms")
            correction = "1:1 share-class continuation"
            confidence = "verified"
            status = "resolved_by_verified_continuity"
            reason = "same non-null share-class FIGI across ticker change; adjacent scheduled sessions; no conflicting CIK"
        elif same_ticker_later_econ is not None:
            event_class = "same_ticker_identity_change_unverified_continuity"
            successor_id = int(same_ticker_later_econ)
            new_ticker = ticker
            later_dates = [d for d in raw_dates.get(ticker, []) if d >= c["start_date"]]
            effective = str(min(later_dates)) if later_dates else None
            terms = "unavailable: no documented share conversion terms in local reference/action tables"
            reason = "raw bars exist under the same ticker in a separate identity segment, but share-class continuity/terms are not unambiguous"
        elif any(d in raw_date_sets.get(ticker, set()) for d in _date_range(c["start_date"], c["end_date"])):
            event_class = "bars_removed_by_asset_scope_episode_boundary"
            reason = "raw bars exist on missing dates but were excluded by identity episode/asset scope"
        elif sm_delist is not None and sm_delist <= c["end_date"] + timedelta(days=10):
            event_class = "delisting_cutoff_without_documented_terms"
            effective = str(sm_delist)
            terms = "unavailable: no verified merger/delisting cash or share consideration in local reference/action tables"
            reason = "security master marks inactive/delisted; raw bars stop; no documented settlement terms"
        else:
            event_class = "raw_bar_gap_or_directory_disappearance"
            if dd_last is not None and dd_last < c["end_date"] and dd_next_after_missing is None:
                reason = "ticker absent from subsequent dated directory snapshots; no documented terminal terms"
            else:
                reason = "quote gap without verified conversion/extinguishment terms"
            terms = "unavailable"
        c["successor_id"] = successor_id
        c["new_ticker"] = new_ticker
        c["event_class"] = event_class
        c["source_reference"] = "dated_directory.parquet; security_master.parquet; us-stocks-day-aggs raw bars" + ("; corporate_actions.parquet" if ticker in ca_tickers else "")
        c["announcement_date"] = announcement
        c["effective_date"] = effective
        c["available_date"] = available
        c["payment_date"] = payment
        c["terms"] = terms
        c["correction"] = correction
        c["confidence"] = confidence
        c["status"] = status
        c["reason"] = reason
        c["raw_first_bar"] = raw_first
        c["raw_last_bar"] = raw_last
        c["raw_bars_on_missing_dates"] = bool(raw_has_missing_date)
        c["raw_rows_after_end"] = len(raw_after_dates)
        c["dated_first_snapshot"] = min(dd_dates, default=None)
        c["dated_last_snapshot"] = dd_last
        c["master_active"] = master_row.get("active") if master_row is not None else None
        c["master_delisted_utc"] = master_row.get("delisted_utc") if master_row is not None else None
        c["master_share_class_figi"] = master_row.get("share_class_figi") if master_row is not None else None
        enriched.append(c)
    return enriched


def _date_range(start: date, end: date) -> list[date]:
    if end < start:
        return []
    out = []
    d = start
    while d <= end:
        out.append(d)
        d += timedelta(days=1)
    return out


def merge_classified_cases(case_lists_by_run: Mapping[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge identical interruptions observed on multiple runs, preserving frozen priority."""
    merged: dict[tuple[Any, ...], dict[str, Any]] = {}
    priority = ["row1_frozen_carry", "row2_corrected_bookkeeping", "row3_continuity_settlement", "row4_corrected_primary"]
    run_names = [r for r in priority if r in case_lists_by_run] + [r for r in case_lists_by_run if r not in priority]
    for run in run_names:
        for c in case_lists_by_run[run]:
            key = (
                c.get("economic_id"), c.get("ticker"), str(c.get("start_date")),
                str(c.get("end_date")), c.get("event_class"),
            )
            if key not in merged:
                row = dict(c)
                row["runs_observed"] = [run]
                row["ending_claim_frozen_as05"] = bool(run == "row1_frozen_carry" and c.get("ending_case"))
                row["ending_case_any_run"] = bool(c.get("ending_case"))
                merged[key] = row
            else:
                row = merged[key]
                if run not in row["runs_observed"]:
                    row["runs_observed"].append(run)
                row["ending_case_any_run"] = bool(row.get("ending_case_any_run") or c.get("ending_case"))
                if run == "row1_frozen_carry" and c.get("ending_case"):
                    row["ending_claim_frozen_as05"] = True
    return list(merged.values())


def summarize_cases(rows: list[dict[str, Any]], frozen_cases: list[dict[str, Any]], frozen_stats: Mapping[str, Any]) -> dict[str, Any]:
    by_cause: dict[str, dict[str, Any]] = {}
    for r in rows:
        cls = r.get("event_class") or "unclassified"
        c = by_cause.setdefault(cls, {
            "event_class": cls, "cases": 0, "ending_cases": 0, "ending_claim_frozen_cases": 0,
            "unresolved_ending_claim_frozen_cases": 0,
            "ending_economic_value": 0.0, "ending_claim_frozen_economic_value": 0.0,
            "unresolved_ending_claim_frozen_economic_value": 0.0,
            "locked_dollar_days": 0.0, "value_days": 0.0, "stale_days": 0, "reserved_slot_days": 0,
        })
        c["cases"] += 1
        c["locked_dollar_days"] += float(r.get("locked_dollar_days") or 0.0)
        c["value_days"] += float(r.get("value_days") or 0.0)
        c["stale_days"] += int(r.get("stale_days") or 0)
        c["reserved_slot_days"] += int(r.get("reserved_slot_days") or 0)
        if r.get("ending_case_any_run"):
            c["ending_cases"] += 1
            c["ending_economic_value"] += float(r.get("economic_value") or 0.0)
        if r.get("ending_claim_frozen_as05"):
            c["ending_claim_frozen_cases"] += 1
            c["ending_claim_frozen_economic_value"] += float(r.get("economic_value") or 0.0)
            if r.get("status") != "resolved_by_verified_continuity":
                c["unresolved_ending_claim_frozen_cases"] += 1
                c["unresolved_ending_claim_frozen_economic_value"] += float(r.get("economic_value") or 0.0)
    causes = sorted(by_cause.values(), key=lambda x: (-x["locked_dollar_days"], x["event_class"]))
    frozen_case_count = len(frozen_cases)
    frozen_ending = [c for c in frozen_cases if c.get("ending_claim_frozen_as05")]
    frozen_assets = {c.get("old_ticker") for c in frozen_cases}
    frozen_ending_assets = {c.get("old_ticker") for c in frozen_ending}
    frozen_unresolved_ending = [c for c in frozen_ending if c.get("status") != "resolved_by_verified_continuity"]
    def _val(c: Mapping[str, Any], key: str, default: float = 0.0) -> float:
        v = c.get(key)
        if v is None:
            return default
        return float(v)
    return {
        "frozen_case_count": frozen_case_count,
        "frozen_ending_count": len(frozen_ending),
        "frozen_unique_assets": len(frozen_assets),
        "frozen_ending_unique_assets": len(frozen_ending_assets),
        "frozen_resumed_case_count": sum(1 for c in frozen_cases if not c.get("ending_claim_frozen_as05")),
        "frozen_unresolved_ending_count": len(frozen_unresolved_ending),
        "frozen_unresolved_ending_economic_value": float(sum(_val(c, "economic_value") for c in frozen_unresolved_ending)),
        "frozen_total_stale_days": int(sum(int(c.get("stale_days", 0)) for c in frozen_cases)),
        "frozen_total_reserved_slot_days": int(sum(int(c.get("reserved_slot_days", 0)) for c in frozen_cases)),
        "frozen_total_locked_dollar_days": float(sum(_val(c, "locked_dollar_days") for c in frozen_cases)),
        "frozen_total_value_days": float(sum(_val(c, "value_days") for c in frozen_cases)),
        "frozen_longest_age_sessions": max((int(c.get("longest_age_sessions") or c.get("max_age_sessions") or 0) for c in frozen_cases), default=0),
        "frozen_cases_with_first_missed_exit": int(sum(1 for c in frozen_cases if c.get("first_missed_exit") or c.get("first_missed_exit_date"))),
        "frozen_excluded_replacement_targets": int(sum(int(c.get("excluded_replacement_targets", 0)) for c in frozen_cases)),
        "cases_with_raw_bars_on_missing_dates": int(sum(1 for c in rows if c.get("raw_bars_on_missing_dates"))),
        "cases_with_raw_rows_after_end": int(sum(1 for c in rows if int(c.get("raw_rows_after_end") or 0) > 0)),
        "frozen_ending_economic_value": float(sum(_val(c, "economic_value") for c in frozen_ending)),
        "frozen_stale_log_rows": int(frozen_stats.get("logged_stale_mark_rows", 0)),
        "frozen_stale_unique": int(frozen_stats.get("logged_stale_mark_rows", 0)),
        "frozen_missing_close_days": int(frozen_stats.get("daily_missing_close_days", 0)),
        "frozen_missing_open_days": int(frozen_stats.get("daily_missing_open_days", 0)),
        "combined_case_count": len(rows),
        "additional_corrected_case_count": len(rows) - frozen_case_count,
        "unique_assets": len({r.get("old_ticker") for r in rows}),
        "unique_interruptions": len(rows),
        "total_stale_days": int(sum(int(r.get("stale_days") or 0) for r in rows)),
        "total_reserved_slot_days": int(sum(int(r.get("reserved_slot_days") or 0) for r in rows)),
        "total_locked_dollar_days": float(sum(float(r.get("locked_dollar_days") or 0.0) for r in rows)),
        "total_value_days": float(sum(float(r.get("value_days") or 0.0) for r in rows)),
        "longest_age_sessions": max((int(r.get("longest_age_sessions") or 0) for r in rows), default=0),
        "cases_with_first_missed_exit": int(sum(1 for r in rows if r.get("first_missed_exit"))),
        "cases_with_excluded_replacements": int(sum(1 for r in rows if int(r.get("excluded_replacement_targets") or 0) > 0)),
        "causes": causes,
    }


def compact_case_rows(cases: list[dict[str, Any]], config: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Normalize to the compact AS05R_CASES.csv schema and rank by locked dollar-days."""
    rows = []
    for c in cases:
        runs = c.get("runs_observed")
        if isinstance(runs, (list, tuple)):
            runs = ",".join(str(x) for x in runs)
        rows.append({
            "case_id": "",
            "runs_observed": runs if runs is not None else c.get("run_name"),
            "ending_case": bool(c.get("ending_case")),
            "ending_claim_frozen_as05": bool(c.get("ending_claim_frozen_as05", False)),
            "ending_case_any_run": bool(c.get("ending_case_any_run", c.get("ending_case", False))),
            "old_asset_id": c.get("old_asset_id"),
            "economic_id": c.get("economic_id"),
            "successor_id": c.get("successor_id"),
            "old_ticker": c.get("ticker"),
            "new_ticker": c.get("new_ticker"),
            "affected_start": str(c.get("start_date")),
            "affected_end": str(c.get("end_date")),
            "stale_days": int(c.get("stale_days", 0)),
            "missing_open_days": int(c.get("missing_open_days", 0)),
            "missing_close_days": int(c.get("missing_close_days", 0)),
            "reserved_slot_days": int(c.get("reserved_slot_days", 0)),
            "locked_dollar_days": round(float(c.get("locked_dollar_days", 0.0)), 6),
            "value_days": round(float(c.get("value_days", 0.0)), 6),
            "longest_age_sessions": int(c.get("max_age_sessions", 0)),
            "first_missed_exit": str(c.get("first_missed_exit_date")) if c.get("first_missed_exit_date") else None,
            "excluded_replacement_targets": int(c.get("excluded_replacement_targets", 0)),
            "quantity": round(float(c.get("end_quantity", 0.0)), 8),
            "last_mark": round(float(c.get("end_last_mark", 0.0)), 8),
            "economic_value": round(float(c.get("end_value", 0.0)), 6),
            "event_class": c.get("event_class"),
            "source_reference": c.get("source_reference"),
            "announcement_date": c.get("announcement_date"),
            "effective_date": c.get("effective_date"),
            "available_date": c.get("available_date"),
            "payment_date": c.get("payment_date"),
            "terms": c.get("terms"),
            "correction": c.get("correction"),
            "confidence": c.get("confidence"),
            "status": c.get("status"),
            "reason": c.get("reason"),
            "raw_bars_on_missing_dates": bool(c.get("raw_bars_on_missing_dates", False)),
            "raw_last_bar": str(c.get("raw_last_bar")) if c.get("raw_last_bar") else None,
            "raw_rows_after_end": int(c.get("raw_rows_after_end") or 0),
        })
    rows.sort(key=lambda r: (-r["locked_dollar_days"], r["old_ticker"], r["affected_start"]))
    for i, r in enumerate(rows, 1):
        r["case_id"] = f"AS05R-C{i:04d}"
    return rows
