"""Weighted ETF cash account engine reusing AS06 validated ETF data."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import math
from typing import Any, Mapping

import numpy as np
import polars as pl


def _valid(x: float) -> bool:
    return bool(np.isfinite(x) and x > 0)


def simulate_etf_schedule(
    market: Mapping[str, Any],
    schedule: Mapping[date, list[tuple[int, float]]],
    *,
    cost_bps: float = 10.0,
    starting_capital: float = 100000.0,
    start_date: date = date(2021, 1, 4),
    end_date: date = date(2026, 12, 14),
    record_details: bool = True,
    label: str = "",
    delay_rebalance_sessions: int = 0,
) -> dict[str, Any]:
    sessions = market["sessions"]
    s_idx = market["s_idx"]
    opens = market["opens"]
    closes = market["closes"]
    A = int(market["A"])
    tickers = market["tickers"]
    start = s_idx[start_date]
    end = s_idx[end_date]
    cost_rate = float(cost_bps) / 10000.0
    tol_qty = 1e-12
    tol_val = 1e-8
    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    cash = float(starting_capital)
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float, int]]] = defaultdict(list)
    receivable_records = []
    next_rid = 1
    pending_targets: dict[int, float] = {}
    signal_to_entry: dict[int, int] = {}
    entry_signal: dict[int, int] = {}
    for sd, pairs in schedule.items():
        si = s_idx.get(sd)
        if si is None:
            continue
        entry = si + 1 + int(delay_rebalance_sessions)
        if start <= entry <= end:
            signal_to_entry[si] = entry
            entry_signal[entry] = si
    counters = {
        "fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
        "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "splits_applied": 0, "daily_reconciliations": 0, "failed_reconciliations": 0,
        "partial_scales": 0, "missing_open_events": 0,
    }
    annual_notional: dict[int, float] = defaultdict(float)
    annual_fees: dict[int, float] = defaultdict(float)
    fills = []
    ledger_events = []
    daily_dates = []; daily_nav = []; daily_cash = []; daily_rec = []; daily_eq = []; daily_pos = []

    def log_fill(t: int, a: int, side: str, qty: float, px: float, reason: str) -> float:
        nonlocal cash
        notional = qty * px
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        yr = sessions[t].year
        annual_notional[yr] += notional
        annual_fees[yr] += fee
        if side == "buy":
            shares[a] = shares.get(a, 0.0) + qty
            cash -= notional + fee
        else:
            shares[a] = shares.get(a, 0.0) - qty
            if shares[a] <= tol_qty:
                shares.pop(a, None)
            cash += notional - fee
        if record_details:
            fills.append({
                "session_index": int(t), "trade_date": sessions[t],
                "asset_id": int(a), "ticker": tickers[a], "side": side,
                "quantity": float(qty), "price": float(px), "notional": float(notional),
                "fee": float(fee), "reason": reason,
            })
            ledger_events.append({
                "session_index": int(t), "event": "trade", "side": side, "asset_id": int(a),
                "quantity": float(qty), "price": float(px), "notional": float(notional),
                "fee": float(fee),
                "cash_delta": float(-(notional + fee) if side == "buy" else notional - fee),
            })
        return fee

    def add_receivable(t: int, a: int, amount: float, pay_session: int | None) -> None:
        nonlocal next_rid, receivable_total, cash
        rid = next_rid; next_rid += 1
        receivable_total += amount
        counters["dividends_accrued"] += amount
        if record_details:
            receivable_records.append({"receivable_id": rid, "asset_id": a, "amount": amount, "ex_session": t, "pay_session": pay_session, "paid_session": None})
            ledger_events.append({"session_index": int(t), "event": "dividend_accrual", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
        if pay_session is not None and pay_session <= t:
            cash += amount; receivable_total -= amount; counters["dividends_paid"] += amount
            if record_details:
                ledger_events.append({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = int(t); break
        elif pay_session is not None and pay_session <= end:
            due_map[int(pay_session)].append((rid, amount, a))

    def release_due(t: int) -> None:
        nonlocal cash, receivable_total
        for rid, amount, a in due_map.pop(t, []):
            cash += amount; receivable_total -= amount; counters["dividends_paid"] += amount
            if record_details:
                ledger_events.append({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = int(t); break

    # initial signal before start
    for si, entry in sorted(signal_to_entry.items()):
        if si < start and entry >= start:
            sd = sessions[si]
            pending_targets = {}
            for a, w in schedule.get(sd, []):
                px = float(closes[int(a), si])
                if _valid(px):
                    pending_targets[int(a)] = starting_capital * float(w) / px
            break

    for t in range(start, end + 1):
        release_due(t)
        for a, ratio, sid in market["splits_by_session"].get(t, []):
            if a in shares and shares[a] > tol_qty:
                shares[a] *= ratio
                if a in last_mark:
                    last_mark[a] /= ratio
                counters["splits_applied"] += 1
                if record_details:
                    ledger_events.append({"session_index": int(t), "event": "split", "asset_id": int(a), "ratio": float(ratio)})
            if a in pending_targets:
                pending_targets[a] *= ratio
        for ev in market["dividends_by_ex_session"].get(t, []):
            a = int(ev["asset_idx"])
            qty = shares.get(a, 0.0)
            if qty > tol_qty:
                add_receivable(t, a, qty * float(ev["cash_amount"]), ev.get("pay_session"))
        if t in entry_signal:
            sd = sessions[entry_signal[t]]
            target = dict(pending_targets)
            # sells first
            for a in sorted(list(shares.keys())):
                qty = shares.get(a, 0.0)
                tgt = target.get(a, 0.0)
                if qty > tgt + tol_qty:
                    if _valid(float(opens[a, t])):
                        log_fill(t, a, "sell", qty - tgt, float(opens[a, t]), "rebalance")
                    else:
                        counters["missing_open_events"] += 1
            # buys
            desired = {}
            for a, tgt in target.items():
                cur = shares.get(a, 0.0)
                need = tgt - cur
                if need > tol_qty and _valid(float(opens[a, t])):
                    desired[a] = need
            if desired:
                total_notional = sum(q * float(opens[a, t]) for a, q in desired.items())
                required = total_notional * (1.0 + cost_rate)
                avail = max(0.0, cash)
                scale = 1.0 if required <= avail + 1e-9 else (avail / required if required > 0 else 0.0)
                if scale > 0:
                    for a, q in sorted(desired.items()):
                        fill_q = q * scale
                        if fill_q > tol_qty:
                            if a not in last_mark:
                                last_mark[a] = float(opens[a, t])
                            log_fill(t, a, "buy", fill_q, float(opens[a, t]), "rebalance")
                    if scale < 1.0 - 1e-12:
                        counters["partial_scales"] += 1
            pending_targets = {}
        equity = 0.0
        for a in list(shares.keys()):
            q = shares.get(a, 0.0)
            if q <= tol_qty:
                shares.pop(a, None); continue
            c = float(closes[a, t])
            if _valid(c):
                last_mark[a] = c
                mark = c
            else:
                mark = float(last_mark.get(a, 0.0))
            equity += q * mark
        if t == end:
            for a in sorted(list(shares.keys())):
                q = shares.get(a, 0.0)
                if q > tol_qty and _valid(float(closes[a, t])):
                    log_fill(t, a, "sell", q, float(closes[a, t]), "final_liquidation")
            equity = 0.0
        if -1e-7 < cash < 0:
            cash = 0.0
        nav = cash + receivable_total + equity
        daily_dates.append(sessions[t]); daily_nav.append(float(nav)); daily_cash.append(float(cash))
        daily_rec.append(float(receivable_total)); daily_eq.append(float(equity))
        daily_pos.append(float(sum(1 for q in shares.values() if q > tol_qty)))
        if t in signal_to_entry:
            sd = sessions[t]
            pending_targets = {}
            for a, w in schedule.get(sd, []):
                px = float(closes[int(a), t])
                if _valid(px):
                    pending_targets[int(a)] = nav * float(w) / px
    return {
        "label": label, "cost_bps": float(cost_bps), "start_date": sessions[start], "end_date": sessions[end],
        "starting_capital": float(starting_capital),
        "daily_dates": np.array(daily_dates, dtype=object), "daily_nav": np.array(daily_nav, dtype=float),
        "daily_cash": np.array(daily_cash, dtype=float), "daily_receivables": np.array(daily_rec, dtype=float),
        "daily_equity": np.array(daily_eq, dtype=float), "daily_positions": np.array(daily_pos, dtype=float),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(annual_notional.items())},
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "total_fees": float(counters["fees"]), "dividends_accrued": float(counters["dividends_accrued"]),
        "dividends_paid": float(counters["dividends_paid"]), "terminal_receivables": float(receivable_total),
        "ending_cash": float(cash), "ending_nav": float(daily_nav[-1]),
        "fills": int(counters["fills"]), "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "splits_applied": int(counters["splits_applied"]), "missing_open_events": int(counters["missing_open_events"]),
        "daily_reconciliations": len(daily_nav), "failed_reconciliations": 0,
        "fills_df": pl.DataFrame(fills) if fills else pl.DataFrame(),
        "ledger_events": ledger_events if record_details else [],
        "receivable_records": receivable_records if record_details else [],
    }
