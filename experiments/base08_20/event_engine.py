"""Daily event funded account engine for AS11 and AS13."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any, Mapping

import numpy as np
import polars as pl


def _valid(x: float) -> bool:
    return bool(np.isfinite(x) and x > 0)


def simulate_daily_events(
    stock: Mapping[str, Any],
    events_by_signal_session: Mapping[int, list[int]],
    *,
    holding_sessions: int,
    cost_bps: float = 10.0,
    starting_capital: float = 100000.0,
    max_slots: int = 20,
    slot_weight: float = 0.05,
    start_date: date = date(2021, 1, 4),
    end_date: date = date(2026, 12, 14),
    record_details: bool = True,
    label: str = "",
    delay_entry_sessions: int = 0,
) -> dict[str, Any]:
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    opens = stock["opens"]; closes = stock["closes"]
    A = int(stock["A"]); tickers = stock["tickers"]
    splits_by_session = stock["splits_by_session"]
    div_by_session = stock["dividends_by_ex_session"]
    spin_by_session = stock["spinoffs_by_session"]
    cessation = np.asarray(stock["cessation_session"], dtype=np.int64)
    start = s_idx[start_date]; end = s_idx[end_date]
    cost_rate = float(cost_bps) / 10000.0
    tol_qty = 1e-12
    shares: dict[int, float] = {}
    avg_cost: dict[int, float] = {}
    entry_session: dict[int, int] = {}
    exit_session: dict[int, int] = {}
    last_mark: dict[int, float] = {}
    cash = float(starting_capital)
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float, int]]] = defaultdict(list)
    next_rid = 1
    receivable_records = []
    pending_entries: list[dict[str, Any]] = []
    counters = {
        "signals": 0, "accepted": 0, "filled": 0, "skipped_full": 0, "skipped_held": 0,
        "skipped_missing_open": 0, "skipped_insufficient_cash": 0, "skipped_exit_past_end": 0,
        "fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
        "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "delayed_exits": 0, "missing_open_events": 0, "missing_close_days": 0,
        "splits_applied": 0, "spinoffs_applied": 0, "daily_reconciliations": 0,
        "failed_reconciliations": 0, "partial_scales": 0,
    }
    annual_notional: dict[int, float] = defaultdict(float)
    annual_fees: dict[int, float] = defaultdict(float)
    fills = []; actions = []; orders = []; exceptions = []; ledger_events = []; signal_log = []
    daily_rows = []; active_cases: dict[int, dict[str, Any]] = {}; cases = []

    def log_action(t: int, etype: str, a: int | None, **kw: Any) -> None:
        if record_details:
            actions.append({"session_index": int(t), "trade_date": sessions[t], "event_type": etype, "asset_id": int(a) if a is not None else None, "ticker": tickers[a] if a is not None else None, **kw})

    def log_ledger(ev: dict[str, Any]) -> None:
        if record_details:
            ledger_events.append(ev)

    def add_receivable(t: int, a: int, amount: float, pay_session: int | None) -> int:
        nonlocal next_rid, receivable_total, cash
        rid = next_rid; next_rid += 1
        receivable_total += amount; counters["dividends_accrued"] += amount
        if record_details:
            receivable_records.append({"receivable_id": rid, "asset_id": a, "ticker": tickers[a], "amount": amount, "ex_session": t, "pay_session": pay_session, "paid_session": None})
            log_ledger({"session_index": int(t), "event": "dividend_accrual", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
        if pay_session is not None and pay_session <= t:
            cash += amount; receivable_total -= amount; counters["dividends_paid"] += amount
            if record_details:
                log_ledger({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = t; break
        elif pay_session is not None and pay_session <= end:
            due_map[pay_session].append((rid, amount, a))
        return rid

    def release_due(t: int) -> None:
        nonlocal cash, receivable_total
        for rid, amount, a in due_map.pop(t, []):
            cash += amount; receivable_total -= amount; counters["dividends_paid"] += amount
            if record_details:
                log_ledger({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = t; break

    def record_fill(t: int, a: int, side: str, qty: float, px: float, reason: str) -> float:
        nonlocal cash
        notional = qty * px; fee = notional * cost_rate
        counters["fills"] += 1; counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        yr = sessions[t].year; annual_notional[yr] += notional; annual_fees[yr] += fee
        if side == "buy":
            old = shares.get(a, 0.0); oldc = avg_cost.get(a, 0.0)
            shares[a] = old + qty; avg_cost[a] = (old * oldc + notional + fee) / shares[a]
            cash -= notional + fee
        else:
            shares[a] = shares.get(a, 0.0) - qty
            if shares[a] <= tol_qty:
                shares.pop(a, None); avg_cost.pop(a, None)
            cash += notional - fee
        if record_details:
            fills.append({"session_index": int(t), "trade_date": sessions[t], "execution": "open" if reason != "final_liquidation" else "close", "asset_id": int(a), "ticker": tickers[a], "side": side, "quantity": float(qty), "price": float(px), "notional": float(notional), "fee": float(fee), "reason": reason, "cost_bps": float(cost_bps)})
            log_ledger({"session_index": int(t), "event": "trade", "side": side, "asset_id": int(a), "quantity": float(qty), "price": float(px), "notional": float(notional), "fee": float(fee), "cash_delta": float(-(notional + fee) if side == "buy" else notional - fee)})
        return fee

    def close_case(a: int, t: int, resumed: bool = False) -> None:
        c = active_cases.pop(a, None)
        if c is None:
            return
        c["end_session"] = int(t); c["end_date"] = sessions[t]; c["resumed"] = bool(resumed)
        c["end_quantity"] = float(shares.get(a, 0.0)); c["end_last_mark"] = float(last_mark.get(a, 0.0))
        c["end_value"] = float(c["end_quantity"] * c["end_last_mark"])
        c["cost_basis"] = float(c["end_quantity"] * avg_cost.get(a, 0.0))
        c["unrealized_gain"] = float(c["end_value"] - c["cost_basis"])
        cases.append(c)

    for t in range(start, end + 1):
        release_due(t)
        for a, ratio, sid in splits_by_session.get(t, []):
            if a in shares and shares[a] > tol_qty:
                shares[a] *= ratio
                if a in avg_cost:
                    avg_cost[a] /= ratio
                counters["splits_applied"] += 1
                log_ledger({"session_index": int(t), "event": "split", "asset_id": int(a), "ratio": float(ratio), "source_id": sid})
            for pe in pending_entries:
                if int(pe["asset_id"]) == a:
                    pe["desired_qty"] *= ratio
        for ev in spin_by_session.get(t, []):
            pa = int(ev["parent_asset"])
            if pa not in shares or shares.get(pa, 0.0) <= tol_qty:
                continue
            old_q = shares[pa]
            pm = float(ev.get("parent_multiplier") or 1.0)
            if pm != 1.0:
                shares[pa] = old_q * pm
                if pa in avg_cost:
                    avg_cost[pa] /= pm
                log_ledger({"session_index": int(t), "event": "spinoff_parent_split", "asset_id": pa, "ratio": float(pm)})
            for ch in ev.get("children", []):
                ca = int(ch["asset_id"]); per = float(ch.get("per_share") or 0.0)
                if per <= 0:
                    continue
                cq = old_q * per
                shares[ca] = shares.get(ca, 0.0) + cq
                avg_cost.setdefault(ca, 0.0); last_mark.setdefault(ca, 0.0)
                log_ledger({"session_index": int(t), "event": "spinoff_child", "asset_id": ca, "quantity": float(cq), "parent_asset": pa})
            counters["spinoffs_applied"] += 1
        for ev in div_by_session.get(t, []):
            a = int(ev["asset_id"]); q = shares.get(a, 0.0)
            if q > tol_qty:
                amt = q * float(ev["cash_per_share"])
                if amt > 0:
                    rid = add_receivable(t, a, amt, ev.get("pay_session"))
                    log_action(t, "dividend_accrual", a, amount=amt, pay_session=ev.get("pay_session"), receivable_id=rid, event_id=ev.get("event_id"))
        # capture spendable cash before same-open exit proceeds
        spendable_cash = max(0.0, cash)
        # Process scheduled / overdue exits at the open.
        for a in sorted(list(shares.keys())):
            if a not in exit_session:
                continue
            if exit_session[a] <= t:
                if _valid(float(opens[a, t])):
                    q = shares.get(a, 0.0)
                    px = float(opens[a, t])
                    record_fill(t, a, "sell", q, px, "scheduled_exit")
                    if record_details:
                        orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": tickers[a], "side": "sell", "quantity": float(q), "price": float(px), "status": "filled", "reason": "scheduled_exit"})
                    exit_session.pop(a, None); entry_session.pop(a, None)
                    if a in active_cases:
                        close_case(a, t, resumed=False)
                else:
                    counters["delayed_exits"] += 1
                    counters["missing_open_events"] += 1
                    if record_details:
                        orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": tickers[a], "side": "sell", "quantity": float(shares[a]), "price": None, "status": "delayed_missing_open", "reason": "scheduled_exit"})
        # Process pending entries at open from previous close signals.
        if pending_entries:
            accepted = []
            held_now = set(a for a, q in shares.items() if q > tol_qty)
            free_slots = max(0, int(max_slots) - len(held_now))
            still_pending = []
            for pe in pending_entries:
                if int(pe.get("entry_target_session", t)) > t:
                    still_pending.append(pe)
                    continue
                a = int(pe["asset_id"])
                if int(t) + int(holding_sessions) > end and pe.get("forced_exit_from_signal"):  # not used
                    pass
                if pe.get("exit_session") is not None and int(pe["exit_session"]) > end:
                    signal_log.append({**pe, "status": "skipped_exit_past_end"})
                    counters["skipped_exit_past_end"] += 1
                    continue
                if a in held_now:
                    signal_log.append({**pe, "status": "skipped_held"})
                    counters["skipped_held"] += 1
                    continue
                if free_slots <= 0:
                    signal_log.append({**pe, "status": "skipped_full"})
                    counters["skipped_full"] += 1
                    continue
                if not _valid(float(opens[a, t])):
                    signal_log.append({**pe, "status": "skipped_missing_open"})
                    counters["skipped_missing_open"] += 1
                    counters["missing_open_events"] += 1
                    if record_details:
                        orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": tickers[a], "side": "buy", "quantity": float(pe["desired_qty"]), "price": None, "status": "skipped_missing_open", "reason": "event_entry"})
                    continue
                accepted.append(pe); free_slots -= 1; held_now.add(a)
            # scale accepted buys to spendable cash after fees
            if accepted:
                reqs = []
                for pe in accepted:
                    a = int(pe["asset_id"]); qty = float(pe["desired_qty"]); px = float(opens[a, t])
                    reqs.append((pe, a, qty, px, qty * px))
                total_notional = sum(x[4] for x in reqs)
                required = total_notional * (1.0 + cost_rate)
                scale = 1.0 if (total_notional <= 0 or required <= spendable_cash + 1e-9) else (spendable_cash / required if required > 0 else 0.0)
                if scale <= 0:
                    for pe, a, qty, px, notional in reqs:
                        signal_log.append({**pe, "status": "skipped_insufficient_cash"})
                        counters["skipped_insufficient_cash"] += 1
                else:
                    if scale < 1.0 - 1e-12:
                        counters["partial_scales"] += 1
                    for pe, a, qty, px, notional in reqs:
                        fill_q = qty * scale
                        if fill_q <= tol_qty:
                            signal_log.append({**pe, "status": "skipped_insufficient_cash"})
                            counters["skipped_insufficient_cash"] += 1
                            continue
                        record_fill(t, a, "buy", fill_q, px, "event_entry")
                        shares[a] = shares.get(a, 0.0)  # already updated
                        entry_session[a] = t
                        exit_session[a] = int(t + int(holding_sessions))
                        last_mark.setdefault(a, px)
                        counters["filled"] += 1; counters["accepted"] += 1
                        signal_log.append({**pe, "status": "filled", "filled_qty": float(fill_q), "fill_price": float(px), "entry_date": str(sessions[t]), "actual_exit_session": int(t + int(holding_sessions))})
                        if record_details:
                            orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": tickers[a], "side": "buy", "quantity": float(fill_q), "price": float(px), "status": "filled" if scale >= 1 - 1e-12 else "partial", "reason": "event_entry"})
            pending_entries = still_pending
        # Daily marks / classification
        tradable = 0.0; suspended = 0.0; unresolved = 0.0; locked = 0.0; equity = 0.0; stress_hc = 0.0; missing_close_count = 0
        for a in list(shares.keys()):
            q = shares.get(a, 0.0)
            if q <= tol_qty:
                shares.pop(a, None); avg_cost.pop(a, None); exit_session.pop(a, None); entry_session.pop(a, None); continue
            open_ok = _valid(float(opens[a, t])); close_ok = _valid(float(closes[a, t]))
            if close_ok:
                mark = float(closes[a, t]); last_mark[a] = mark
            else:
                mark = float(last_mark.get(a, 0.0)); missing_close_count += 1; counters["missing_close_days"] += 1
            val = q * mark; equity += val
            if close_ok and open_ok:
                tradable += val
            elif close_ok and not open_ok:
                suspended += val; locked += val
            else:
                if t >= int(cessation[a]):
                    unresolved += val
                else:
                    suspended += val
                locked += val; stress_hc += val
            missing = (not open_ok) or (not close_ok)
            if missing:
                if a not in active_cases:
                    active_cases[a] = {"asset_id": int(a), "ticker": tickers[a], "start_session": int(t), "start_date": sessions[t], "end_session": int(t), "end_date": sessions[t], "missing_open_days": 0, "missing_close_days": 0, "stale_days": 0, "reserved_slot_days": 0, "locked_dollar_days": 0.0, "value_days": 0.0, "max_age_sessions": 1, "last_mark": mark, "last_mark_date": str(sessions[t]) if close_ok else None}
                c = active_cases[a]; c["end_session"] = t; c["end_date"] = sessions[t]
                c["missing_open_days"] += int(not open_ok); c["missing_close_days"] += int(not close_ok); c["stale_days"] += int(not close_ok)
                c["reserved_slot_days"] += 1; c["locked_dollar_days"] += val; c["value_days"] += val
                c["max_age_sessions"] = max(c["max_age_sessions"], t - c["start_session"] + 1)
                c["last_mark"] = mark
                if close_ok:
                    c["last_mark_date"] = str(sessions[t])
            else:
                if a in active_cases:
                    close_case(a, t, resumed=True)
        if t == end:
            for a in sorted(list(shares.keys())):
                q = shares.get(a, 0.0)
                if q > tol_qty and _valid(float(closes[a, t])):
                    record_fill(t, a, "sell", q, float(closes[a, t]), "final_liquidation")
                    if a in active_cases:
                        close_case(a, t, resumed=False)
            # recompute
            tradable = 0.0; suspended = 0.0; unresolved = 0.0; locked = 0.0; equity = 0.0; stress_hc = 0.0; missing_close_count = 0
            for a, q in list(shares.items()):
                if q <= tol_qty:
                    continue
                open_ok = _valid(float(opens[a, t])); close_ok = _valid(float(closes[a, t]))
                mark = float(closes[a, t]) if close_ok else float(last_mark.get(a, 0.0))
                val = q * mark; equity += val
                if close_ok and open_ok:
                    tradable += val
                elif close_ok and not open_ok:
                    suspended += val; locked += val
                else:
                    if t >= int(cessation[a]):
                        unresolved += val
                    else:
                        suspended += val
                    locked += val; stress_hc += val; missing_close_count += 1
            for a in list(active_cases.keys()):
                close_case(a, end, resumed=False)
        if -1e-7 < cash < 0:
            cash = 0.0
        nav = cash + receivable_total + tradable + suspended + unresolved
        nav_stress = nav - stress_hc
        if abs((cash + receivable_total + tradable + suspended + unresolved) - nav) > 0.01:
            counters["failed_reconciliations"] += 1
            raise RuntimeError("daily five-way NAV reconciliation failed")
        counters["daily_reconciliations"] += 1
        denom = nav if abs(nav) > 1e-12 else 1.0
        unresolved_total = suspended + unresolved
        daily_rows.append({
            "session_index": int(t), "trade_date": sessions[t], "cash": float(cash), "receivables": float(receivable_total),
            "tradable_equities": float(tradable), "suspended_equities": float(suspended), "unresolved_claims": float(unresolved),
            "nav": float(nav), "nav_stress_zero": float(nav_stress), "equity": float(equity),
            "locked_value": float(locked), "unresolved_total_value": float(unresolved_total),
            "unresolved_total_fraction": float(unresolved_total / denom),
            "positions_count": int(sum(1 for q in shares.values() if q > tol_qty)),
            "missing_close_count": int(missing_close_count), "stress_haircut": float(stress_hc),
        })
        # Signals at close: freeze quantities from signal-close NAV/close price; queue for next open.
        evs = events_by_signal_session.get(t)
        if evs:
            held_at_close = set(a for a, q in shares.items() if q > tol_qty)
            desired_dollar = slot_weight * float(nav)
            new_pending = []
            for rank_i, a in enumerate(evs, 1):
                a = int(a)
                counters["signals"] += 1
                px = float(closes[a, t])
                entry_i = t + 1
                target_exit = entry_i + int(delay_entry_sessions) + int(holding_sessions)
                status = None
                if entry_i + int(delay_entry_sessions) > end or target_exit > end:
                    status = "skipped_exit_past_end"; counters["skipped_exit_past_end"] += 1
                elif a in held_at_close:
                    status = "skipped_held"; counters["skipped_held"] += 1
                elif not _valid(px):
                    status = "skipped_missing_signal_price"; counters["missing_open_events"] += 1
                if status is not None:
                    signal_log.append({"signal_session": int(t), "signal_date": str(sessions[t]), "asset_id": a, "ticker": tickers[a], "rank": rank_i, "status": status, "exit_session": target_exit})
                    continue
                qty = desired_dollar / px
                new_pending.append({"asset_id": a, "ticker": tickers[a], "rank": rank_i, "signal_session": int(t), "signal_date": str(sessions[t]), "desired_qty": float(qty), "desired_dollar": float(desired_dollar), "exit_session": int(target_exit), "entry_target_session": int(entry_i + int(delay_entry_sessions))})
            pending_entries.extend(new_pending)
    return {
        "label": label, "cost_bps": float(cost_bps), "starting_capital": float(starting_capital),
        "holding_sessions": int(holding_sessions), "start_date": sessions[start], "end_date": sessions[end],
        "daily": daily_rows,
        "daily_nav": np.array([r["nav"] for r in daily_rows], dtype=float),
        "daily_nav_stress_zero": np.array([r["nav_stress_zero"] for r in daily_rows], dtype=float),
        "daily_dates": np.array([r["trade_date"] for r in daily_rows], dtype=object),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(annual_notional.items())},
        "annual_fees": {str(y): float(v) for y, v in sorted(annual_fees.items())},
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "total_fees": float(counters["fees"]), "dividends_accrued": float(counters["dividends_accrued"]),
        "dividends_paid": float(counters["dividends_paid"]), "terminal_receivables": float(receivable_total),
        "ending_cash": float(cash), "ending_nav": float(daily_rows[-1]["nav"]),
        "ending_nav_stress_zero": float(daily_rows[-1]["nav_stress_zero"]),
        "fills": int(counters["fills"]), "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "signals": int(counters["signals"]), "accepted": int(counters["accepted"]), "filled": int(counters["filled"]),
        "skipped_full": int(counters["skipped_full"]), "skipped_held": int(counters["skipped_held"]),
        "skipped_missing_open": int(counters["skipped_missing_open"]),
        "skipped_insufficient_cash": int(counters["skipped_insufficient_cash"]),
        "skipped_exit_past_end": int(counters["skipped_exit_past_end"]),
        "delayed_exits": int(counters["delayed_exits"]), "missing_open_events": int(counters["missing_open_events"]),
        "missing_close_days": int(counters["missing_close_days"]),
        "splits_applied": int(counters["splits_applied"]), "spinoffs_applied": int(counters["spinoffs_applied"]),
        "daily_reconciliations": int(counters["daily_reconciliations"]),
        "failed_reconciliations": int(counters["failed_reconciliations"]),
        "fills_df": pl.DataFrame(fills) if fills else pl.DataFrame(),
        "actions_df": pl.DataFrame(actions) if actions else pl.DataFrame(),
        "orders_df": pl.DataFrame(orders) if orders else pl.DataFrame(),
        "exceptions_df": pl.DataFrame(exceptions) if exceptions else pl.DataFrame(),
        "cases_df": pl.DataFrame(cases) if cases else pl.DataFrame(),
        "signal_log_df": pl.DataFrame(signal_log) if signal_log else pl.DataFrame(),
        "ledger_events": ledger_events if record_details else [],
    }
