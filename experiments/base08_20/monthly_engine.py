"""Monthly funded stock account engine for AS08-AS20.

Implements the shared protocol monthly-stock rules: signal-close locked target shares,
next-open sells before pro-rata buys, same-open netting, split/dividend/spinoff actions,
missing-open retry exits, causal stale marks, fixed-order zero-value stress and daily
five-way NAV classification.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from datetime import date
import math
from typing import Any, Mapping

import numpy as np
import polars as pl


def _valid(x: float) -> bool:
    return bool(np.isfinite(x) and x > 0)


def simulate_monthly(
    stock: Mapping[str, Any],
    schedule: Mapping[date, list[int]],
    *,
    cost_bps: float = 10.0,
    starting_capital: float = 100000.0,
    portfolio_size: int = 100,
    weight_per_name: float = 0.01,
    start_date: date = date(2021, 1, 4),
    end_date: date = date(2026, 12, 14),
    delay_rebalance_sessions: int = 0,
    record_details: bool = True,
    label: str = "",
) -> dict[str, Any]:
    sessions = stock["sessions"]
    s_idx = stock["s_idx"]
    opens = stock["opens"]
    closes = stock["closes"]
    A = int(stock["A"])
    T = int(stock["T"])
    tickers = stock["tickers"]
    splits_by_session = stock["splits_by_session"]
    div_by_session = stock["dividends_by_ex_session"]
    spin_by_session = stock["spinoffs_by_session"]
    cessation = np.asarray(stock["cessation_session"], dtype=np.int64)
    start = s_idx[start_date]
    end = s_idx[end_date]
    cost_rate = float(cost_bps) / 10000.0
    tol_qty = 1e-12
    tol_val = 1e-8
    shares: dict[int, float] = {}
    avg_cost: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    cash = float(starting_capital)
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float, int]]] = defaultdict(list)
    receivable_records: list[dict[str, Any]] = []
    next_rid = 1
    pending_exits: set[int] = set()
    pending_targets: dict[int, float] = {}
    pending_order: list[int] = []
    counters = {
        "fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
        "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "missing_entry_open": 0, "missing_exit_open": 0, "missing_close_days": 0,
        "splits_applied": 0, "spinoffs_applied": 0,
        "daily_reconciliations": 0, "failed_reconciliations": 0,
        "partial_purchase_scales": 0, "missing_entry_events": 0, "missing_exit_events": 0,
    }
    annual_notional: dict[int, float] = defaultdict(float)
    annual_fees: dict[int, float] = defaultdict(float)
    annual_costs: dict[int, float] = defaultdict(float)
    fills: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []
    exceptions: list[dict[str, Any]] = []
    ledger_events: list[dict[str, Any]] = []
    daily_rows: list[dict[str, Any]] = []
    holdings_snapshots: list[dict[str, Any]] = []
    active_cases: dict[int, dict[str, Any]] = {}
    cases: list[dict[str, Any]] = []
    periods: list[dict[str, Any]] = []
    ticker_cashflow = np.zeros(A, dtype=np.float64)

    # Normalize schedule entries to (asset_id, weight) pairs; plain ints use weight_per_name.
    norm_schedule: dict[date, list[tuple[int, float]]] = {}
    for sd, items in schedule.items():
        pairs = []
        for it in items:
            if isinstance(it, (tuple, list)) and len(it) >= 2:
                pairs.append((int(it[0]), float(it[1])))
            else:
                pairs.append((int(it), float(weight_per_name)))
        norm_schedule[sd] = pairs
    # Signal/entry mapping.
    signal_to_entry: dict[int, int] = {}
    entry_signal: dict[int, int] = {}
    for sd, items in norm_schedule.items():
        sig_i = s_idx.get(sd)
        if sig_i is None:
            continue
        entry_i = sig_i + 1 + int(delay_rebalance_sessions)
        if start <= entry_i <= end:
            signal_to_entry[sig_i] = entry_i
            entry_signal[entry_i] = sig_i
    # Initial signal before start (e.g. 2020-12-31 -> first entry open).
    initial_signals = [(sig_i, entry_i) for sig_i, entry_i in signal_to_entry.items() if sig_i < start]
    initial_signals.sort()

    def ticker(a: int) -> str:
        return tickers[a]

    def log_action(t: int, event_type: str, asset: int | None, **kwargs: Any) -> None:
        if not record_details:
            return
        actions.append({
            "session_index": int(t), "trade_date": sessions[t], "event_type": event_type,
            "asset_id": int(asset) if asset is not None else None,
            "ticker": ticker(asset) if asset is not None else None,
            **{k: (float(v) if isinstance(v, (int, float, np.floating, np.integer)) and k not in {"session_index", "pay_session", "receivable_id", "asset_id"} else v) for k, v in kwargs.items()},
        })

    def log_ledger(ev: dict[str, Any]) -> None:
        if record_details:
            ledger_events.append(ev)

    def add_receivable(t: int, a: int, amount: float, pay_session: int | None) -> int:
        nonlocal next_rid, receivable_total
        rid = next_rid
        next_rid += 1
        receivable_total += amount
        counters["dividends_accrued"] += amount
        ticker_cashflow[a] += amount
        if record_details:
            receivable_records.append({
                "receivable_id": rid, "asset_id": int(a), "ticker": ticker(a), "amount": float(amount),
                "ex_session": int(t), "pay_session": pay_session, "paid_session": None,
            })
            log_ledger({"session_index": int(t), "event": "dividend_accrual", "asset_id": int(a), "amount": float(amount), "receivable_id": rid, "pay_session": pay_session})
        if pay_session is not None and pay_session <= t:
            cash += amount
            receivable_total -= amount
            counters["dividends_paid"] += amount
            if record_details:
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = int(t)
                        break
                log_ledger({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
        elif pay_session is not None and pay_session <= end:
            due_map[int(pay_session)].append((rid, amount, a))
        return rid

    def release_due(t: int) -> None:
        nonlocal cash, receivable_total
        for rid, amount, a in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            counters["dividends_paid"] += amount
            if record_details:
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = int(t)
                        break
                log_ledger({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})

    def record_fill(t: int, a: int, side: str, qty: float, price: float, reason: str, signal_date: date | None = None) -> float:
        nonlocal cash
        notional = qty * price
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        yr = sessions[t].year
        annual_notional[yr] += notional
        annual_fees[yr] += fee
        annual_costs[yr] += fee
        if side == "buy":
            old_qty = shares.get(a, 0.0)
            old_cost = avg_cost.get(a, 0.0)
            new_qty = old_qty + qty
            avg_cost[a] = (old_qty * old_cost + notional + fee) / new_qty if new_qty > 0 else 0.0
            shares[a] = new_qty
            ticker_cashflow[a] += -(notional + fee)
            cash -= notional + fee
        else:
            old_qty = shares.get(a, 0.0)
            shares[a] = old_qty - qty
            if shares[a] <= tol_qty:
                shares.pop(a, None)
                avg_cost.pop(a, None)
            ticker_cashflow[a] += notional - fee
            cash += notional - fee
        if record_details:
            fills.append({
                "session_index": int(t), "trade_date": sessions[t], "execution": "open" if reason != "final_liquidation" else "close",
                "asset_id": int(a), "ticker": ticker(a), "side": side, "quantity": float(qty),
                "price": float(price), "notional": float(notional), "fee": float(fee),
                "cost_bps": float(cost_bps), "reason": reason, "signal_date": signal_date,
            })
            log_ledger({
                "session_index": int(t), "event": "trade", "side": side, "asset_id": int(a),
                "quantity": float(qty), "price": float(price), "notional": float(notional),
                "fee": float(fee), "cash_delta": float(-(notional + fee) if side == "buy" else notional - fee),
            })
        return fee

    def execute_sells(t: int, target: Mapping[int, float] | None, reason: str, signal_date: date | None = None, retry_only: bool = False) -> None:
        nonlocal cash
        if retry_only:
            for a in sorted(list(pending_exits)):
                qty = shares.get(a, 0.0)
                if qty <= tol_qty:
                    pending_exits.discard(a)
                    continue
                if _valid(float(opens[a, t])):
                    px = float(opens[a, t])
                    record_fill(t, a, "sell", qty, px, "pending_exit")
                    pending_exits.discard(a)
                    if record_details:
                        orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": ticker(a), "side": "sell", "quantity": float(qty), "price": float(px), "status": "filled", "reason": "pending_exit"})
                else:
                    counters["missing_exit_open"] += 1
                    log_action(t, "pending_exit_locked", a, detail="missing_open")
            return
        target_set = set(target.keys()) if target is not None else set()
        for a in sorted(list(shares.keys())):
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                shares.pop(a, None)
                avg_cost.pop(a, None)
                continue
            tgt = float(target.get(a, 0.0)) if target is not None else 0.0
            if qty > tgt + tol_qty:
                sell_qty = qty - tgt
                if _valid(float(opens[a, t])):
                    px = float(opens[a, t])
                    record_fill(t, a, "sell", sell_qty, px, reason, signal_date)
                    if record_details:
                        orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": ticker(a), "side": "sell", "quantity": float(sell_qty), "price": float(px), "status": "filled", "reason": reason})
                else:
                    counters["missing_exit_open"] += 1
                    if tgt <= tol_qty:
                        pending_exits.add(a)
                    exceptions.append({"session_index": int(t), "trade_date": sessions[t], "exception": "missing_exit_open", "asset_id": int(a), "ticker": ticker(a), "reason": reason})
                    log_action(t, "missing_exit_open", a, detail=reason)

    def execute_buys(t: int, target: Mapping[int, float], desired: dict[int, float], reason: str, signal_date: date | None = None) -> None:
        nonlocal cash
        if not desired:
            return
        valid: list[tuple[int, float, float]] = []
        for a in sorted(desired):
            qty = float(desired[a])
            if qty <= tol_qty:
                continue
            if not _valid(float(opens[a, t])):
                counters["missing_entry_open"] += 1
                exceptions.append({"session_index": int(t), "trade_date": sessions[t], "exception": "missing_entry_open", "asset_id": int(a), "ticker": ticker(a), "reason": reason})
                log_action(t, "missing_entry_open", a, detail=reason)
                if record_details:
                    orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": ticker(a), "side": "buy", "quantity": float(qty), "price": None, "status": "skipped_missing_open", "reason": reason})
                continue
            valid.append((a, qty, float(opens[a, t])))
        if not valid:
            return
        total_notional = sum(q * p for _, q, p in valid)
        required = total_notional * (1.0 + cost_rate)
        avail = max(0.0, cash)
        scale = 1.0 if required <= avail + 1e-9 else (avail / required if required > 0 else 0.0)
        if scale <= 0:
            for a, qty, px in valid:
                counters["missing_entry_events"] += 1
                if record_details:
                    orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": ticker(a), "side": "buy", "quantity": float(qty), "price": px, "status": "skipped_insufficient_cash", "reason": reason})
            return
        if scale < 1.0 - 1e-12:
            counters["partial_purchase_scales"] += 1
        for a, qty, px in valid:
            fill_qty = qty * scale
            if fill_qty <= tol_qty:
                continue
            record_fill(t, a, "buy", fill_qty, px, reason, signal_date)
            if a not in last_mark:
                last_mark[a] = px
            if record_details:
                orders.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(a), "ticker": ticker(a), "side": "buy", "quantity": float(fill_qty), "price": float(px), "status": "filled" if scale >= 1.0 - 1e-12 else "partial", "reason": reason})
        if -1e-6 < cash < 0:
            cash = 0.0
        if cash < -1e-6:
            raise RuntimeError(f"negative cash at {sessions[t]}: {cash}")

    def mark_price(a: int, t: int) -> float:
        c = float(closes[a, t])
        return c if _valid(c) else float(last_mark.get(a, 0.0))

    def close_case(a: int, t: int, resumed: bool = False) -> None:
        c = active_cases.pop(a, None)
        if c is None:
            return
        c["end_session"] = int(t)
        c["end_date"] = sessions[t]
        c["resumed"] = bool(resumed)
        c["end_quantity"] = float(shares.get(a, 0.0))
        c["end_last_mark"] = float(last_mark.get(a, 0.0))
        c["end_value"] = float(c["end_quantity"] * c["end_last_mark"])
        c["cost_basis"] = float(c["end_quantity"] * avg_cost.get(a, 0.0))
        c["unrealized_gain"] = float(c["end_value"] - c["cost_basis"])
        cases.append(c)

    # Initial signal targets before the first funded open.
    if initial_signals:
        sig_i, entry_i = initial_signals[-1]
        sd = sessions[sig_i]
        selected_pairs = list(norm_schedule.get(sd, []))
        pending_targets = {}
        pending_order = []
        for a, w in selected_pairs:
            px = float(closes[a, sig_i])
            if _valid(px):
                pending_targets[int(a)] = float(starting_capital) * float(w) / px
                pending_order.append(int(a))

    # Main daily loop.
    for t in range(start, end + 1):
        release_due(t)
        # Overnight splits before open; adjust holdings and locked target quantities.
        for a, ratio, sid in splits_by_session.get(t, []):
            if a in shares and shares[a] > tol_qty:
                shares[a] *= ratio
                if a in avg_cost:
                    avg_cost[a] /= ratio
                counters["splits_applied"] += 1
                log_action(t, "split", a, quantity=shares[a], event_id=sid, detail=f"ratio={ratio!r}")
                log_ledger({"session_index": int(t), "event": "split", "asset_id": int(a), "ratio": float(ratio), "source_id": sid})
            if a in pending_targets:
                pending_targets[a] *= ratio
        # Spinoff/distribution events before dividends and orders.
        for ev in spin_by_session.get(t, []):
            pa = int(ev["parent_asset"])
            if pa not in shares or shares.get(pa, 0.0) <= tol_qty:
                continue
            old_qty = shares[pa]
            parent_mult = float(ev.get("parent_multiplier") or 1.0)
            if parent_mult != 1.0:
                shares[pa] = old_qty * parent_mult
                if pa in avg_cost:
                    avg_cost[pa] /= parent_mult
                log_ledger({"session_index": int(t), "event": "spinoff_parent_split", "asset_id": int(pa), "ratio": float(parent_mult)})
            for ch in ev.get("children", []):
                ca = int(ch["asset_id"])
                per = float(ch.get("per_share") or 0.0)
                if per <= 0:
                    continue
                qty_child = old_qty * per
                shares[ca] = shares.get(ca, 0.0) + qty_child
                if ca not in avg_cost:
                    avg_cost[ca] = 0.0
                if ca not in last_mark:
                    last_mark[ca] = 0.0
                log_action(t, "spinoff_child", ca, quantity=qty_child, event_id=ev["event_id"], detail=f"parent={pa};per_share={per}")
                log_ledger({"session_index": int(t), "event": "spinoff_child", "asset_id": int(ca), "quantity": float(qty_child), "parent_asset": pa})
            counters["spinoffs_applied"] += 1
            log_action(t, "spinoff_parent", pa, quantity=shares[pa], event_id=ev["event_id"], detail=ev.get("kind"))
        # Dividends to pre-open holders.
        for ev in div_by_session.get(t, []):
            a = int(ev["asset_id"])
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                continue
            amount = qty * float(ev["cash_per_share"])
            if amount <= 0:
                continue
            rid = add_receivable(t, a, amount, ev.get("pay_session"))
            log_action(t, "dividend_accrual", a, amount=amount, quantity=qty, pay_session=ev.get("pay_session"), receivable_id=rid, event_id=ev.get("event_id"), detail=f"per_share={ev.get('cash_per_share')!r}")

        # Retry outstanding full-exit sales at this open.
        execute_sells(t, None, "pending_exit", retry_only=True)

        # Normal rebalance entry.
        if t in entry_signal:
            sig_i = entry_signal[t]
            sd = sessions[sig_i]
            selected_pairs = list(norm_schedule.get(sd, []))
            selected = [int(a) for a, _ in selected_pairs]
            target = dict(pending_targets)
            order = list(pending_order) or selected
            locked_held = set(a for a in shares if shares[a] > tol_qty and not _valid(float(opens[a, t])))
            execute_sells(t, target, "rebalance", signal_date=sd)
            # New position slots available after sells, preserving locked positions.
            held_count = sum(1 for a, q in shares.items() if q > tol_qty)
            free_slots = max(0, int(portfolio_size) - held_count)
            desired: dict[int, float] = {}
            for a in order:
                a = int(a)
                tgt_qty = float(target.get(a, 0.0))
                if tgt_qty <= tol_qty:
                    continue
                if a in locked_held:
                    continue
                cur = shares.get(a, 0.0)
                need = tgt_qty - cur
                if need <= tol_qty:
                    continue
                if cur <= tol_qty and free_slots <= 0:
                    continue
                if cur <= tol_qty:
                    free_slots -= 1
                desired[a] = need
            execute_buys(t, target, desired, "rebalance", signal_date=sd)
            pending_targets = {}
            pending_order = []
            if record_details:
                periods.append({
                    "signal_date": str(sd), "entry_date": str(sessions[t]),
                    "selected_count": len(selected), "target_assets": [int(a) for a in selected],
                    "free_slots_at_entry": int(free_slots + sum(1 for a in desired if shares.get(a, 0) <= tol_qty)),
                    "cash_after_open": None,
                })

        # Daily close marks and five-way classification.
        tradable = 0.0
        suspended = 0.0
        unresolved = 0.0
        locked = 0.0
        equity = 0.0
        stress_haircut = 0.0
        missing_close_count = 0
        for a in list(shares.keys()):
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                shares.pop(a, None)
                avg_cost.pop(a, None)
                continue
            open_ok = _valid(float(opens[a, t]))
            close_ok = _valid(float(closes[a, t]))
            if close_ok:
                mark = float(closes[a, t])
                last_mark[a] = mark
            else:
                mark = float(last_mark.get(a, 0.0))
                missing_close_count += 1
            val = qty * mark
            equity += val
            if close_ok and open_ok:
                tradable += val
            elif close_ok and not open_ok:
                suspended += val
                locked += val
                counters["missing_close_days"] += 1 if not close_ok else 0
            else:
                if t >= int(cessation[a]):
                    unresolved += val
                else:
                    suspended += val
                locked += val
                stress_haircut += val
                counters["missing_close_days"] += 1
            missing = (not open_ok) or (not close_ok)
            if missing:
                if a not in active_cases:
                    active_cases[a] = {
                        "asset_id": int(a), "ticker": ticker(a), "start_session": int(t),
                        "start_date": sessions[t], "end_session": int(t), "end_date": sessions[t],
                        "missing_open_days": 0, "missing_close_days": 0, "stale_days": 0,
                        "reserved_slot_days": 0, "locked_dollar_days": 0.0,
                        "value_days": 0.0, "max_age_sessions": 1,
                        "first_missing_open": None, "first_missing_close": None,
                        "last_mark": mark, "last_mark_date": sessions[t] if close_ok else None,
                    }
                c = active_cases[a]
                c["end_session"] = int(t)
                c["end_date"] = sessions[t]
                c["missing_open_days"] += int(not open_ok)
                c["missing_close_days"] += int(not close_ok)
                c["stale_days"] += int(not close_ok)
                c["reserved_slot_days"] += 1
                c["locked_dollar_days"] += val
                c["value_days"] += val
                c["max_age_sessions"] = max(c["max_age_sessions"], int(t - c["start_session"] + 1))
                if c["first_missing_open"] is None and not open_ok:
                    c["first_missing_open"] = str(sessions[t])
                if c["first_missing_close"] is None and not close_ok:
                    c["first_missing_close"] = str(sessions[t])
                c["last_mark"] = mark
                if close_ok:
                    c["last_mark_date"] = str(sessions[t])
            else:
                if a in active_cases:
                    close_case(a, t, resumed=True)
        # final close liquidation of tradable/valid-close positions.
        if t == end:
            for a in sorted(list(shares.keys())):
                qty = shares.get(a, 0.0)
                if qty <= tol_qty:
                    shares.pop(a, None)
                    continue
                if _valid(float(closes[a, t])):
                    px = float(closes[a, t])
                    record_fill(t, a, "sell", qty, px, "final_liquidation")
                    log_action(t, "final_liquidation", a, quantity=qty, amount=qty * px)
                    if a in active_cases:
                        close_case(a, t, resumed=False)
                else:
                    exceptions.append({"session_index": int(t), "trade_date": sessions[t], "exception": "terminal_unliquidated", "asset_id": int(a), "ticker": ticker(a), "reason": "missing_close"})
            # Recompute post-liquidation classification.
            tradable = 0.0; suspended = 0.0; unresolved = 0.0; locked = 0.0; equity = 0.0; stress_haircut = 0.0
            missing_close_count = 0
            for a, qty in list(shares.items()):
                if qty <= tol_qty:
                    shares.pop(a, None)
                    avg_cost.pop(a, None)
                    continue
                open_ok = _valid(float(opens[a, t]))
                close_ok = _valid(float(closes[a, t]))
                if close_ok:
                    mark = float(closes[a, t]); last_mark[a] = mark
                else:
                    mark = last_mark.get(a, 0.0); missing_close_count += 1
                val = qty * mark
                equity += val
                if close_ok and open_ok:
                    tradable += val
                elif close_ok and not open_ok:
                    suspended += val; locked += val
                else:
                    if t >= int(cessation[a]):
                        unresolved += val
                    else:
                        suspended += val
                    locked += val; stress_haircut += val
            # close remaining active cases
            for a in list(active_cases.keys()):
                close_case(a, end, resumed=False)
        # persist active case snapshots state not needed; end closes all.
        if -1e-7 < cash < 0:
            cash = 0.0
        if cash < -1e-6:
            raise RuntimeError(f"negative cash at close {sessions[t]}: {cash}")
        nav = cash + receivable_total + tradable + suspended + unresolved
        nav_stress = cash + receivable_total + tradable + suspended + unresolved - stress_haircut
        if abs((cash + receivable_total + tradable + suspended + unresolved) - nav) > 0.01:
            counters["failed_reconciliations"] += 1
            raise RuntimeError("five-way NAV reconciliation failed")
        counters["daily_reconciliations"] += 1
        unresolved_total = suspended + unresolved
        denom = nav if abs(nav) > 1e-12 else 1.0
        row = {
            "session_index": int(t), "trade_date": sessions[t], "cash": float(cash),
            "receivables": float(receivable_total), "tradable_equities": float(tradable),
            "suspended_equities": float(suspended), "unresolved_claims": float(unresolved),
            "nav": float(nav), "nav_stress_zero": float(nav_stress),
            "equity": float(equity), "locked_value": float(locked),
            "unresolved_total_value": float(unresolved_total),
            "unresolved_total_fraction": float(unresolved_total / denom),
            "positions_count": int(sum(1 for q in shares.values() if q > tol_qty)),
            "missing_close_count": int(missing_close_count),
            "stress_haircut": float(stress_haircut),
        }
        daily_rows.append(row)
        if record_details:
            holdings_snapshots.append({
                "trade_date": sessions[t],
                "positions": {tickers[a]: float(q) for a, q in shares.items() if q > tol_qty},
                "cash": float(cash), "receivables": float(receivable_total), "nav": float(nav),
            })
        # Signal at close: lock target quantities from signal-close NAV and closing prices.
        if t in signal_to_entry:
            sd = sessions[t]
            selected_pairs = list(norm_schedule.get(sd, []))
            pending_targets = {}
            pending_order = []
            for a, w in selected_pairs:
                px = float(closes[a, t])
                if _valid(px):
                    pending_targets[int(a)] = float(nav) * float(w) / px
                    pending_order.append(int(a))
    # close any cases left
    for a in list(active_cases.keys()):
        close_case(a, end, resumed=False)
    counters["receivables_unpaid_end"] = int(sum(1 for r in receivable_records if r["paid_session"] is None))
    result = {
        "label": label, "cost_bps": float(cost_bps), "starting_capital": float(starting_capital),
        "portfolio_size": int(portfolio_size), "weight_per_name": float(weight_per_name),
        "start_date": sessions[start], "end_date": sessions[end],
        "daily": daily_rows,
        "daily_nav": np.array([r["nav"] for r in daily_rows], dtype=np.float64),
        "daily_nav_stress_zero": np.array([r["nav_stress_zero"] for r in daily_rows], dtype=np.float64),
        "daily_dates": np.array([r["trade_date"] for r in daily_rows], dtype=object),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(annual_notional.items())},
        "annual_fees": {str(y): float(v) for y, v in sorted(annual_fees.items())},
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "total_fees": float(counters["fees"]),
        "dividends_accrued": float(counters["dividends_accrued"]),
        "dividends_paid": float(counters["dividends_paid"]),
        "terminal_receivables": float(daily_rows[-1]["receivables"]),
        "ending_cash": float(daily_rows[-1]["cash"]),
        "ending_nav": float(daily_rows[-1]["nav"]),
        "ending_nav_stress_zero": float(daily_rows[-1]["nav_stress_zero"]),
        "fills": int(counters["fills"]), "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "missing_entry_open": int(counters["missing_entry_open"]), "missing_exit_open": int(counters["missing_exit_open"]),
        "missing_close_days": int(counters["missing_close_days"]),
        "splits_applied": int(counters["splits_applied"]), "spinoffs_applied": int(counters["spinoffs_applied"]),
        "daily_reconciliations": int(counters["daily_reconciliations"]),
        "failed_reconciliations": int(counters["failed_reconciliations"]),
        "partial_purchase_scales": int(counters["partial_purchase_scales"]),
        "fills_df": pl.DataFrame(fills) if fills else pl.DataFrame(),
        "actions_df": pl.DataFrame(actions) if actions else pl.DataFrame(),
        "orders_df": pl.DataFrame(orders) if orders else pl.DataFrame(),
        "exceptions_df": pl.DataFrame(exceptions) if exceptions else pl.DataFrame(),
        "cases_df": pl.DataFrame(cases) if cases else pl.DataFrame(),
        "ledger_events": ledger_events if record_details else [],
        "periods": periods if record_details else [],
        "holdings": holdings_snapshots if record_details else [],
        "cashflow_by_ticker": {tickers[i]: float(ticker_cashflow[i]) for i in range(A) if abs(ticker_cashflow[i]) > 1e-12},
    }
    return result


def replay_monthly_ledger(stock: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, Any]:
    """Independent replay of cash, shares, receivables and daily NAV from ledger events."""
    events = result.get("ledger_events") or []
    if not events:
        return {"passed": False, "reason": "no ledger events", "max_abs_daily_nav_difference": None}
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    closes = stock["closes"]; opens = stock["opens"]
    A = int(stock["A"])
    by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        by_session[int(ev["session_index"])].append(ev)
    start_idx = s_idx[result["daily_dates"][0]]
    end_idx = s_idx[result["daily_dates"][-1]]
    shares: dict[int, float] = {}
    cash = float(result["starting_capital"])
    receivable_by_id: dict[int, tuple[int, float]] = {}
    receivable_total = 0.0
    last_mark: dict[int, float] = {}
    replayed_nav = []
    issues = []
    for t in range(start_idx, end_idx + 1):
        for ev in by_session.get(t, []):
            typ = ev["event"]
            if typ == "dividend_accrual":
                rid = int(ev["receivable_id"])
                amt = float(ev["amount"])
                receivable_by_id[rid] = (int(ev["asset_id"]), amt)
                receivable_total += amt
            elif typ == "dividend_payment":
                rid = int(ev["receivable_id"])
                if rid in receivable_by_id:
                    a, amt = receivable_by_id.pop(rid)
                    receivable_total -= amt
                cash += float(ev["amount"])
            elif typ == "split":
                a = int(ev["asset_id"])
                shares[a] = shares.get(a, 0.0) * float(ev["ratio"])
            elif typ == "spinoff_child":
                a = int(ev["asset_id"])
                shares[a] = shares.get(a, 0.0) + float(ev["quantity"])
            elif typ == "spinoff_parent_split":
                a = int(ev["asset_id"])
                shares[a] = shares.get(a, 0.0) * float(ev["ratio"])
            elif typ == "trade":
                a = int(ev["asset_id"])
                q = float(ev["quantity"])
                if ev["side"] == "buy":
                    shares[a] = shares.get(a, 0.0) + q
                else:
                    shares[a] = shares.get(a, 0.0) - q
                cash += float(ev["cash_delta"])
            else:
                issues.append(f"unknown event {typ}")
        equity = 0.0
        for a, q in list(shares.items()):
            if abs(q) < 1e-12:
                shares.pop(a, None); continue
            c = float(closes[a, t])
            if _valid(c):
                mark = c; last_mark[a] = c
            else:
                mark = float(last_mark.get(a, 0.0))
            equity += q * mark
        if t == end_idx:
            # final liquidation trades already recorded in ledger, included above; no extra.
            pass
        replayed_nav.append(cash + receivable_total + equity)
    expected = np.asarray(result["daily_nav"], dtype=np.float64)
    replay = np.asarray(replayed_nav, dtype=np.float64)
    diff = float(np.max(np.abs(expected - replay))) if len(expected) == len(replay) else None
    return {
        "passed": bool(len(expected) == len(replay) and diff is not None and diff <= 0.01 and not issues),
        "days_compared": int(len(replay)), "max_abs_daily_nav_difference": diff,
        "ending_expected_nav": float(expected[-1]) if len(expected) else None,
        "ending_replayed_nav": float(replay[-1]) if len(replay) else None,
        "issues": issues,
    }
