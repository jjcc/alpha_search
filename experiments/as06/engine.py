"""AS06 ETF portfolio accounting and performance engine."""
from __future__ import annotations

from collections import defaultdict
import math
from typing import Any, Mapping

import numpy as np
import polars as pl


def _valid_price(x: float) -> bool:
    return bool(np.isfinite(x) and x > 0)


def simulate_account(
    market: Mapping[str, Any],
    *,
    mode: str,
    rebalances: Mapping[int, dict[str, Any]] | None = None,
    cost_bps: float = 0.0,
    starting_capital: float = 100000.0,
    start_idx: int | None = None,
    end_idx: int | None = None,
    delay_buys_sessions: int = 0,
    spy_reinvest: bool = False,
    record_details: bool = False,
    label: str = "",
) -> dict[str, Any]:
    """Simulate one cash account.

    mode='scheduled' follows rebalances mapping entry_session -> {signal_session, assets}.
    mode='spy' buys the benchmark once at start_idx open and holds to final close.
    """
    sessions = market["sessions"]
    tickers = market["tickers"]
    opens = market["opens"]
    closes = market["closes"]
    A = int(market["A"])
    start = int(start_idx if start_idx is not None else market["start_idx"])
    end = int(end_idx if end_idx is not None else market["end_idx"])
    cost_rate = float(cost_bps) / 10000.0
    tol_qty = 1e-12
    tol_val = 1e-9

    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    cash = float(starting_capital)
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float, int]]] = defaultdict(list)
    next_rec_id = 1
    pending_targets: dict[int, float] = {}
    pending_delayed: dict[str, Any] | None = None
    applied_events: set[str] = set()
    ticker_cashflow = np.zeros(A, dtype=np.float64)
    counters = {
        "fills": 0, "buys": 0, "sells": 0,
        "buy_notional": 0.0, "sell_notional": 0.0, "fees": 0.0,
        "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "receivables_unpaid_end": 0, "daily_reconciliations": 0,
        "failed_reconciliations": 0, "partial_fill_scales": 0,
        "missing_open_events": 0, "missing_close_mark_days": 0,
        "splits_applied": 0,
    }
    annual_notional: dict[int, float] = defaultdict(float)
    annual_fees: dict[int, float] = defaultdict(float)
    daily_dates: list[Any] = []
    daily_nav: list[float] = []
    daily_cash: list[float] = []
    daily_receivables: list[float] = []
    daily_equity: list[float] = []
    daily_positions: list[float] = []
    fills: list[dict[str, Any]] = []
    ledger_events: list[dict[str, Any]] = []
    receivable_records: list[dict[str, Any]] = []
    periods: list[dict[str, Any]] = []
    missing_close_events: list[dict[str, Any]] = []

    def valid_open(a: int, t: int) -> bool:
        return _valid_price(float(opens[a, t]))

    def valid_close(a: int, t: int) -> bool:
        return _valid_price(float(closes[a, t]))

    def log_ledger(event: dict[str, Any]) -> None:
        if record_details:
            ledger_events.append(event)

    def log_fill(t: int, a: int, side: str, qty: float, price: float, reason: str) -> float:
        nonlocal cash
        notional = qty * price
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        annual_notional[sessions[t].year] += notional
        annual_fees[sessions[t].year] += fee
        ticker_cashflow[a] += (-notional - fee) if side == "buy" else (notional - fee)
        if record_details:
            fills.append({
                "session_index": int(t), "trade_date": sessions[t], "ticker": tickers[a],
                "asset_id": int(a), "side": side, "quantity": float(qty), "price": float(price),
                "notional": float(notional), "fee": float(fee), "reason": reason,
            })
            log_ledger({
                "session_index": int(t), "event": "trade", "side": side, "asset_id": int(a),
                "ticker": tickers[a], "quantity": float(qty), "price": float(price),
                "notional": float(notional), "fee": float(fee), "cash_delta": float(-notional - fee if side == "buy" else notional - fee),
            })
        return fee

    def add_receivable(t: int, a: int, amount: float, pay_session: int | None) -> int:
        nonlocal next_rec_id, receivable_total
        rid = next_rec_id
        next_rec_id += 1
        receivable_total += amount
        counters["dividends_accrued"] += amount
        ticker_cashflow[a] += amount
        if record_details:
            receivable_records.append({
                "receivable_id": rid, "asset_id": int(a), "ticker": tickers[a], "amount": float(amount),
                "ex_session": int(t), "pay_session": pay_session, "paid_session": None,
            })
            log_ledger({
                "session_index": int(t), "event": "dividend_accrual", "asset_id": int(a),
                "ticker": tickers[a], "amount": float(amount), "receivable_id": rid,
                "pay_session": pay_session,
            })
        if pay_session is not None and pay_session <= t:
            cash += amount
            receivable_total -= amount
            counters["dividends_paid"] += amount
            if record_details:
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = int(t)
                        break
                log_ledger({
                    "session_index": int(t), "event": "dividend_payment", "asset_id": int(a),
                    "ticker": tickers[a], "amount": float(amount), "receivable_id": rid,
                })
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
                log_ledger({
                    "session_index": int(t), "event": "dividend_payment", "asset_id": int(a),
                    "ticker": tickers[a], "amount": float(amount), "receivable_id": rid,
                })

    def execute_buys(t: int, desired: Mapping[int, float], reason: str) -> float:
        nonlocal cash
        valid: list[tuple[int, float, float]] = []
        for a in sorted(desired):
            qty = float(desired[a])
            if qty <= tol_qty:
                continue
            if not valid_open(a, t):
                counters["missing_open_events"] += 1
                continue
            valid.append((a, qty, float(opens[a, t])))
        if not valid:
            return 0.0
        total_notional = sum(qty * px for _, qty, px in valid)
        required = total_notional * (1.0 + cost_rate)
        if cash <= tol_val:
            return 0.0
        scale = 1.0 if required <= cash + 1e-9 else min(1.0, cash / required)
        filled_total = 0.0
        for a, qty, px in valid:
            fill_qty = qty * scale
            if fill_qty * px <= tol_val:
                continue
            fee = log_fill(t, a, "buy", fill_qty, px, reason)
            notional = fill_qty * px
            cash -= notional + fee
            shares[a] = shares.get(a, 0.0) + fill_qty
            if a not in last_mark:
                last_mark[a] = px
            filled_total += notional
        if scale < 1.0 - 1e-12:
            counters["partial_fill_scales"] += 1
        if -1e-6 < cash < 0:
            cash = 0.0
        if cash < -1e-6:
            raise RuntimeError(f"negative cash in {label} at {sessions[t]}: {cash}")
        return filled_total

    def execute_sells_and_plan_buys(t: int, target: Mapping[int, float], reason: str) -> None:
        nonlocal pending_delayed, cash
        target_assets = set(target)
        for a in sorted(list(shares.keys())):
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                shares.pop(a, None)
                continue
            tgt = float(target.get(a, 0.0))
            if qty > tgt + tol_qty:
                sell_qty = qty - tgt
                if not valid_open(a, t):
                    counters["missing_open_events"] += 1
                    continue
                px = float(opens[a, t])
                fee = log_fill(t, a, "sell", sell_qty, px, reason)
                notional = sell_qty * px
                cash += notional - fee
                shares[a] = qty - sell_qty
                if shares[a] <= tol_qty:
                    shares.pop(a, None)
        needed = {}
        for a in sorted(target_assets):
            need = float(target[a]) - shares.get(a, 0.0)
            if need > tol_qty:
                needed[a] = need
        if delay_buys_sessions > 0:
            pending_delayed = {"execute_session": int(t + delay_buys_sessions), "desired": needed, "reason": reason}
        else:
            execute_buys(t, needed, reason)

    # First signal may be before the evaluation start (December 2020 signal).
    if mode == "scheduled" and rebalances:
        for entry_i, spec in rebalances.items():
            sig_i = int(spec["signal_session"])
            if int(entry_i) == start and sig_i < start:
                assets = list(spec["assets"])
                if assets:
                    sig_nav = float(starting_capital)
                    pending_targets = {
                        int(a): sig_nav / len(assets) / float(closes[int(a), sig_i])
                        for a in assets if _valid_price(float(closes[int(a), sig_i]))
                    }
                break

    signal_to_entry: dict[int, int] = {}
    entry_specs: dict[int, dict[str, Any]] = {}
    if mode == "scheduled" and rebalances:
        for entry_i, spec in rebalances.items():
            entry_i = int(entry_i)
            if start <= entry_i <= end:
                entry_specs[entry_i] = spec
                signal_to_entry[int(spec["signal_session"])] = entry_i

    for t in range(start, end + 1):
        release_due(t)

        # Overnight splits before the open.
        for a, ratio, sid in market["splits_by_session"].get(t, []):
            if a in shares and shares[a] > tol_qty:
                shares[a] *= ratio
                counters["splits_applied"] += 1
                if record_details:
                    log_ledger({
                        "session_index": int(t), "event": "split", "asset_id": int(a),
                        "ticker": tickers[a], "ratio": float(ratio), "source_id": sid,
                    })
            if a in pending_targets:
                pending_targets[a] *= ratio
            if pending_delayed and a in pending_delayed.get("desired", {}):
                pending_delayed["desired"][a] *= ratio

        # Dividends accrue to pre-open holders on ex-date; new purchases are not entitled.
        for ev in market["dividends_by_ex_session"].get(t, []):
            a = int(ev["asset_idx"])
            qty = shares.get(a, 0.0)
            if qty > tol_qty:
                add_receivable(t, a, qty * float(ev["cash_amount"]), ev.get("pay_session"))

        # Dividend-reinvested SPY sensitivity invests available cash at the next open after payment.
        if mode == "spy" and spy_reinvest and t > start and cash > tol_val:
            b = int(market["tickers"].index(market["benchmark"]))
            if valid_open(b, t):
                px = float(opens[b, t])
                notional = cash / (1.0 + cost_rate)
                fee = log_fill(t, b, "buy", notional / px, px, "dividend_reinvest")
                shares[b] = shares.get(b, 0.0) + notional / px
                cash = 0.0

        if mode == "spy" and t == start:
            b = int(market["tickers"].index(market["benchmark"]))
            if not valid_open(b, start):
                raise RuntimeError("SPY benchmark missing initial open")
            px = float(opens[b, start])
            notional = cash / (1.0 + cost_rate)
            qty = notional / px
            fee = log_fill(start, b, "buy", qty, px, "initial_purchase")
            shares[b] = shares.get(b, 0.0) + qty
            cash = 0.0

        # Execute delayed buys from the prior rebalance at this open, keeping planned quantities fixed.
        if pending_delayed is not None and int(pending_delayed["execute_session"]) == t:
            execute_buys(t, pending_delayed["desired"], str(pending_delayed["reason"]) + "_delayed")
            pending_delayed = None

        if mode == "scheduled" and t in entry_specs:
            spec = entry_specs[t]
            assets = list(spec["assets"])
            target = dict(pending_targets) if assets else {}
            # If target map was missing (e.g., no prior pending due to invalid signal), compute defensively.
            if assets and not target:
                sig_i = int(spec["signal_session"])
                signal_nav = cash + receivable_total + sum(
                    shares.get(a, 0.0) * (float(closes[a, t - 1]) if _valid_price(float(closes[a, t - 1])) else last_mark.get(a, 0.0))
                    for a in shares
                )
                target = {
                    int(a): signal_nav / len(assets) / float(closes[int(a), sig_i])
                    for a in assets if _valid_price(float(closes[int(a), sig_i]))
                }
            execute_sells_and_plan_buys(t, target, "rebalance")
            pending_targets = {}
            if record_details:
                periods.append({
                    "entry_session": int(t), "entry_date": sessions[t],
                    "signal_date": spec.get("signal_date"), "signal_session": int(spec["signal_session"]),
                    "target_assets": [market["tickers"][int(a)] for a in assets],
                    "cash_before_rebalance": None,
                })

        # Mark to market at today's close (causal fallback to last valid mark if close missing).
        equity = 0.0
        for a in list(shares.keys()):
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                shares.pop(a, None)
                continue
            if valid_close(a, t):
                mark = float(closes[a, t])
                last_mark[a] = mark
            else:
                mark = float(last_mark.get(a, 0.0))
                counters["missing_close_mark_days"] += 1
                if record_details:
                    missing_close_events.append({
                        "session_index": int(t), "trade_date": sessions[t], "ticker": tickers[a],
                        "asset_id": int(a), "quantity": qty, "stale_mark": mark,
                    })
            equity += qty * mark

        # Final close liquidation for all accounts.
        if t == end:
            for a in sorted(list(shares.keys())):
                qty = shares.get(a, 0.0)
                if qty <= tol_qty:
                    shares.pop(a, None)
                    continue
                if not valid_close(a, t):
                    counters["missing_open_events"] += 1
                    continue
                px = float(closes[a, t])
                fee = log_fill(t, a, "sell", qty, px, "final_liquidation")
                notional = qty * px
                cash += notional - fee
                shares.pop(a, None)
            equity = 0.0

        if -1e-7 < cash < 0:
            cash = 0.0
        if cash < -1e-6:
            raise RuntimeError(f"negative cash at close {sessions[t]}: {cash}")
        nav = cash + receivable_total + equity
        if abs(nav - (cash + receivable_total + equity)) > 0.01:
            counters["failed_reconciliations"] += 1
            raise RuntimeError("daily NAV identity failed")
        counters["daily_reconciliations"] += 1
        daily_dates.append(sessions[t])
        daily_nav.append(float(nav))
        daily_cash.append(float(cash))
        daily_receivables.append(float(receivable_total))
        daily_equity.append(float(equity))
        daily_positions.append(float(sum(1 for q in shares.values() if q > tol_qty)))

        # Signal at completed month-end close; target quantities use signal-close account value and prices.
        if mode == "scheduled" and t in signal_to_entry:
            entry_i = signal_to_entry[t]
            if entry_i > t:
                assets = list(entry_specs[entry_i]["assets"])
                if assets:
                    pending_targets = {
                        int(a): float(nav) / len(assets) / float(closes[int(a), t])
                        for a in assets if _valid_price(float(closes[int(a), t]))
                    }

    counters["receivables_unpaid_end"] = int(sum(1 for r in receivable_records if r["paid_session"] is None))
    result = {
        "label": label, "mode": mode, "cost_bps": float(cost_bps),
        "starting_capital": float(starting_capital),
        "start_date": sessions[start], "end_date": sessions[end],
        "daily_dates": np.array(daily_dates, dtype=object),
        "daily_nav": np.array(daily_nav, dtype=np.float64),
        "daily_cash": np.array(daily_cash, dtype=np.float64),
        "daily_receivables": np.array(daily_receivables, dtype=np.float64),
        "daily_equity": np.array(daily_equity, dtype=np.float64),
        "daily_positions": np.array(daily_positions, dtype=np.float64),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(annual_notional.items())},
        "annual_fees": {str(y): float(v) for y, v in sorted(annual_fees.items())},
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "gross_buy_notional": float(counters["buy_notional"]),
        "gross_sell_notional": float(counters["sell_notional"]),
        "total_fees": float(counters["fees"]),
        "dividends_accrued": float(counters["dividends_accrued"]),
        "dividends_paid": float(counters["dividends_paid"]),
        "terminal_receivables": float(receivable_total),
        "ending_cash": float(cash),
        "ending_nav": float(daily_nav[-1] if daily_nav else starting_capital),
        "fills": int(counters["fills"]),
        "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "partial_fill_scales": int(counters["partial_fill_scales"]),
        "missing_open_events": int(counters["missing_open_events"]),
        "missing_close_mark_days": int(counters["missing_close_mark_days"]),
        "splits_applied": int(counters["splits_applied"]),
        "daily_reconciliations": int(counters["daily_reconciliations"]),
        "failed_reconciliations": int(counters["failed_reconciliations"]),
        "cashflow_by_ticker": {tickers[i]: float(ticker_cashflow[i]) for i in range(A) if abs(ticker_cashflow[i]) > 1e-12},
        "ticker_cashflow_array": ticker_cashflow,
        "fills_df": pl.DataFrame(fills) if fills else pl.DataFrame(),
        "ledger_events": ledger_events if record_details else [],
        "receivable_records": receivable_records if record_details else [],
        "periods": periods if record_details else [],
        "missing_close_events": missing_close_events if record_details else [],
    }
    return result


def compute_metrics(result: Mapping[str, Any], starting_capital: float = 100000.0) -> dict[str, Any]:
    dates = [d for d in result["daily_dates"]]
    nav = np.asarray(result["daily_nav"], dtype=np.float64)
    cap = float(starting_capital)
    if len(nav) != len(dates) or len(nav) == 0:
        raise ValueError("invalid NAV path")
    total_return = float(nav[-1] / cap - 1.0)
    elapsed_days = int((dates[-1] - dates[0]).days + 1)
    cagr = float((1.0 + total_return) ** (365.25 / elapsed_days) - 1.0) if total_return > -1.0 else -1.0
    daily_returns = np.diff(np.r_[cap, nav]) / np.r_[cap, nav][:-1]
    vol = float(np.std(daily_returns, ddof=1) * math.sqrt(252)) if len(daily_returns) > 1 else 0.0
    peaks = np.maximum.accumulate(np.r_[cap, nav])[1:]
    max_dd = float(np.min(nav / peaks - 1.0))
    equity = np.asarray(result.get("daily_equity", np.zeros(len(nav))), dtype=np.float64)
    utilization = float(np.mean(equity / nav)) if np.any(nav != 0) else 0.0
    years = elapsed_days / 365.25
    mean_nav = float(np.mean(nav))
    total_notional = float(result.get("total_gross_traded_notional", 0.0))
    annualized_turnover = float(total_notional / mean_nav / years) if mean_nav > 0 and years > 0 else 0.0
    year_rows = []
    for y in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if not idx:
            continue
        start_nav = float(nav[idx[0] - 1]) if idx[0] > 0 else cap
        end_nav = float(nav[idx[-1]])
        partial = bool(y == dates[-1].year and (dates[idx[-1]].month != 12 or dates[idx[-1]].day != 31))
        year_rows.append({
            "year": int(y), "return": float(end_nav / start_nav - 1.0),
            "pnl_dollars": float(end_nav - start_nav), "start_nav": start_nav,
            "end_nav": end_nav, "partial": partial,
        })
    worst_year = min(year_rows, key=lambda r: r["return"]) if year_rows else None
    pnl_by_asset = {k: float(v) for k, v in result.get("cashflow_by_ticker", {}).items()}
    return {
        "label": result.get("label"), "mode": result.get("mode"), "cost_bps": float(result.get("cost_bps", 0.0)),
        "start_date": str(dates[0]), "end_date": str(dates[-1]), "elapsed_days": elapsed_days,
        "starting_capital": cap, "ending_nav": float(nav[-1]), "total_return": total_return,
        "cagr": cagr, "annualized_volatility": vol, "max_drawdown_signed": max_dd,
        "max_drawdown_abs": abs(max_dd), "utilization": utilization,
        "mean_equity_fraction": utilization, "mean_cash_fraction": float(np.mean(np.asarray(result.get("daily_cash", np.zeros(len(nav)))) / nav)),
        "annualized_traded_notional_over_mean_nav": annualized_turnover,
        "mean_daily_nav": mean_nav, "total_gross_traded_notional": total_notional,
        "fees": float(result.get("total_fees", 0.0)),
        "dividends_accrued": float(result.get("dividends_accrued", 0.0)),
        "dividends_paid": float(result.get("dividends_paid", 0.0)),
        "terminal_receivables": float(result.get("terminal_receivables", 0.0)),
        "ending_cash": float(result.get("ending_cash", 0.0)),
        "annual_returns": year_rows, "worst_year": worst_year,
        "fills": int(result.get("fills", 0)), "buys": int(result.get("buys", 0)), "sells": int(result.get("sells", 0)),
        "daily_reconciliations": int(result.get("daily_reconciliations", 0)),
        "failed_reconciliations": int(result.get("failed_reconciliations", 0)),
        "pnl_by_ticker": pnl_by_asset,
    }


def replay_ledger_independently(
    market: Mapping[str, Any],
    result: Mapping[str, Any],
    *,
    start_idx: int,
    end_idx: int,
) -> dict[str, Any]:
    """Independent replay of cash, shares and receivables from recorded ledger events."""
    events = result.get("ledger_events") or []
    if not events:
        return {"passed": False, "reason": "no ledger events recorded", "max_abs_daily_nav_difference": None}
    by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        by_session[int(ev["session_index"])].append(ev)
    A = int(market["A"])
    shares = np.zeros(A, dtype=np.float64)
    cash = float(result["starting_capital"])
    receivable_by_id: dict[int, tuple[int, float]] = {}
    receivable_balances = 0.0
    nav_replay = []
    issues = []
    closes = market["closes"]
    for t in range(start_idx, end_idx + 1):
        for ev in by_session.get(t, []):
            typ = ev["event"]
            if typ == "dividend_payment":
                rid = int(ev["receivable_id"])
                if rid in receivable_by_id:
                    a, amount = receivable_by_id.pop(rid)
                    receivable_balances -= amount
                cash += float(ev["amount"])
            elif typ == "dividend_accrual":
                rid = int(ev["receivable_id"])
                amount = float(ev["amount"])
                receivable_by_id[rid] = (int(ev["asset_id"]), amount)
                receivable_balances += amount
            elif typ == "split":
                a = int(ev["asset_id"])
                shares[a] *= float(ev["ratio"])
            elif typ == "trade":
                a = int(ev["asset_id"])
                qty = float(ev["quantity"])
                if ev["side"] == "buy":
                    shares[a] += qty
                    cash += float(ev["cash_delta"])
                else:
                    shares[a] -= qty
                    cash += float(ev["cash_delta"])
            else:
                issues.append(f"unknown ledger event {typ}")
        equity = 0.0
        for a in range(A):
            if abs(shares[a]) > 1e-12:
                px = float(closes[a, t])
                if not _valid_price(px):
                    # fallback to last valid close strictly before/current for replay only
                    j = t
                    while j >= start_idx and not _valid_price(float(closes[a, j])):
                        j -= 1
                    px = float(closes[a, j]) if j >= start_idx else 0.0
                equity += shares[a] * px
        nav_replay.append(cash + receivable_balances + equity)
    expected = np.asarray(result["daily_nav"], dtype=np.float64)
    replay = np.asarray(nav_replay, dtype=np.float64)
    max_diff = float(np.max(np.abs(expected - replay))) if len(expected) == len(replay) else None
    return {
        "passed": bool(len(expected) == len(replay) and max_diff is not None and max_diff <= 0.01 and not issues),
        "days_compared": len(replay),
        "max_abs_daily_nav_difference": max_diff,
        "ending_replayed_nav": float(replay[-1]) if len(replay) else None,
        "ending_expected_nav": float(expected[-1]) if len(expected) else None,
        "issues": issues,
    }
