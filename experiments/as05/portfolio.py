"""AS05 event-driven fractional-share portfolio, benchmark and accounting engine.

All prices in ``MarketData`` are raw (unadjusted) opening/closing marks. Splits,
cash dividends and confirmed distributions are applied as dated events in the
order prescribed by the AS05 plan: actions first, then orders, then daily marks.
The engine has no broker, live-trading or external-service path.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime
import math
from typing import Any, Mapping

import numpy as np
import polars as pl


@dataclass(frozen=True)
class SplitEvent:
    event_id: str
    asset_id: int
    ratio: float


@dataclass(frozen=True)
class SpinChild:
    asset_id: int
    ticker: str
    per_share: float
    type: str = "equity"


@dataclass(frozen=True)
class SpinEvent:
    event_id: str
    parent_asset: int
    parent_multiplier: float
    children: tuple[SpinChild, ...]
    kind: str = "spinoff"


@dataclass(frozen=True)
class DividendEvent:
    event_id: str
    asset_id: int
    cash_per_share: float
    pay_session: int | None


@dataclass
class MarketData:
    sessions: list[date]
    tickers: list[str]
    opens: np.ndarray
    closes: np.ndarray
    last_bar_session: np.ndarray
    splits_by_session: dict[int, list[SplitEvent]] = field(default_factory=dict)
    spins_by_session: dict[int, list[SpinEvent]] = field(default_factory=dict)
    dividends_by_ex_session: dict[int, list[DividendEvent]] = field(default_factory=dict)
    delist_session: np.ndarray | None = None

    def __post_init__(self) -> None:
        self.opens = np.asarray(self.opens, dtype=np.float64)
        self.closes = np.asarray(self.closes, dtype=np.float64)
        self.last_bar_session = np.asarray(self.last_bar_session, dtype=np.int64)
        if self.delist_session is None:
            self.delist_session = np.full(len(self.tickers), len(self.sessions), dtype=np.int64)
        else:
            self.delist_session = np.asarray(self.delist_session, dtype=np.int64)
        if self.opens.shape != self.closes.shape:
            raise ValueError("opens and closes must have identical shape")
        if self.opens.shape != (len(self.tickers), len(self.sessions)):
            raise ValueError("price matrix shape does not match tickers x sessions")

    @property
    def n_assets(self) -> int:
        return len(self.tickers)

    @property
    def n_sessions(self) -> int:
        return len(self.sessions)


def _finite_positive(value: float) -> bool:
    return bool(np.isfinite(value) and value > 0.0)


def _valid_open(market: MarketData, asset: int, t: int) -> bool:
    if t < 0 or t >= market.n_sessions:
        return False
    if t >= int(market.delist_session[asset]):
        return False
    return _finite_positive(float(market.opens[asset, t]))


def _valid_close(market: MarketData, asset: int, t: int) -> bool:
    if t < 0 or t >= market.n_sessions:
        return False
    if t >= int(market.delist_session[asset]):
        return False
    return _finite_positive(float(market.closes[asset, t]))


def _split_product(market: MarketData, asset: int, from_session_inclusive: int, to_session_inclusive: int) -> float:
    product = 1.0
    lo = max(0, from_session_inclusive)
    hi = min(market.n_sessions - 1, to_session_inclusive)
    for s in range(lo, hi + 1):
        for ev in market.splits_by_session.get(s, []):
            if ev.asset_id == asset:
                product *= float(ev.ratio)
    return product


def _frame(rows: list[dict[str, Any]], schema: Mapping[str, Any] | None = None) -> pl.DataFrame:
    if rows:
        return pl.DataFrame(rows)
    if schema:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame()


DAILY_SCHEMA = {
    "session_index": pl.Int32, "trade_date": pl.Date, "cash": pl.Float64,
    "receivables": pl.Float64, "market_value": pl.Float64, "invested_value": pl.Float64,
    "locked_value": pl.Float64, "unresolved_value": pl.Float64,
    "unresolved_carry_value": pl.Float64, "nav": pl.Float64,
    "nav_pre_liquidation": pl.Float64, "gross_exposure": pl.Float64,
    "locked_exposure": pl.Float64, "unresolved_exposure": pl.Float64,
    "spendable_cash": pl.Float64,
}

FILL_SCHEMA = {
    "session_index": pl.Int32, "trade_date": pl.Date, "execution": pl.String,
    "asset_id": pl.Int32, "ticker": pl.String, "side": pl.String,
    "quantity": pl.Float64, "price": pl.Float64, "notional": pl.Float64,
    "fee": pl.Float64, "cost_bps": pl.Float64, "reason": pl.String, "signal_date": pl.Date,
}

ACTION_SCHEMA = {
    "session_index": pl.Int32, "trade_date": pl.Date, "event_type": pl.String,
    "asset_id": pl.Int32, "ticker": pl.String, "amount": pl.Float64,
    "quantity": pl.Float64, "pay_session": pl.Int32, "receivable_id": pl.Int32,
    "event_id": pl.String, "detail": pl.String,
}

ORDER_SCHEMA = {
    "session_index": pl.Int32, "trade_date": pl.Date, "rebalance_signal_date": pl.Date,
    "asset_id": pl.Int32, "ticker": pl.String, "side": pl.String,
    "requested_quantity": pl.Float64, "requested_notional": pl.Float64,
    "filled_quantity": pl.Float64, "filled_notional": pl.Float64,
    "status": pl.String, "reason": pl.String,
}

EXCEPTION_SCHEMA = {
    "session_index": pl.Int32, "trade_date": pl.Date, "exception_type": pl.String,
    "asset_id": pl.Int32, "ticker": pl.String, "detail": pl.String,
}

PERIOD_SCHEMA = {
    "signal_date": pl.Date, "entry_date": pl.Date, "pretrade_nav": pl.Float64,
    "cash_before_orders": pl.Float64, "locked_holdings": pl.Int32,
    "selected_count": pl.Int32, "traded_targets": pl.Int32,
    "missing_entries": pl.Int32, "skipped_entries": pl.Int32,
    "sell_notional": pl.Float64, "buy_intended_notional": pl.Float64,
    "buy_filled_notional": pl.Float64, "fees": pl.Float64,
    "turnover_notional": pl.Float64, "partial_fills": pl.Int32,
    "skipped_fills": pl.Int32, "holdings_after": pl.Int32,
    "delayed_buy_date": pl.Date,
}


def _rebalance_schedule(
    market: MarketData,
    schedule: Mapping[date, list[int]],
    start_session: int,
    end_session: int,
) -> dict[int, tuple[date, int, list[int]]]:
    session_index = {d: i for i, d in enumerate(market.sessions)}
    result: dict[int, tuple[date, int, list[int]]] = {}
    for raw_signal, raw_assets in schedule.items():
        signal_date = date.fromisoformat(raw_signal) if isinstance(raw_signal, str) else raw_signal
        if signal_date in session_index:
            signal_session = session_index[signal_date]
        else:
            signal_session = bisect_right(market.sessions, signal_date) - 1
        entry = signal_session + 1
        if entry < start_session or entry > end_session or entry < 0 or entry >= market.n_sessions:
            continue
        assets: list[int] = []
        seen: set[int] = set()
        for asset in raw_assets:
            a = int(asset)
            if a not in seen:
                assets.append(a)
                seen.add(a)
        result[entry] = (signal_date, signal_session, assets)
    return result


def simulate_portfolio(
    market: MarketData,
    schedule: Mapping[date, list[int]],
    *,
    start_session: int,
    end_session: int,
    starting_capital: float = 100_000.0,
    portfolio_size: int = 100,
    weight_per_name: float = 0.01,
    cost_bps: float = 10.0,
    mode: str = "primary",
    unresolved_policy: str = "carry",
    delayed_buy_delay_sessions: int = 1,
    record_details: bool = False,
    label: str = "",
) -> dict[str, Any]:
    if mode not in {"primary", "delayed"}:
        raise ValueError("mode must be primary or delayed")
    if unresolved_policy not in {"carry", "zero"}:
        raise ValueError("unresolved_policy must be carry or zero")
    if delayed_buy_delay_sessions != 1:
        raise ValueError("AS05 delayed-purchase diagnostic is frozen to one extra session")
    if not (0 <= start_session <= end_session < market.n_sessions):
        raise ValueError("invalid simulation session range")
    cost_rate = float(cost_bps) / 10_000.0
    tol_value = 1e-9
    tol_qty = 1e-12

    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    last_mark_session: dict[int, int] = {}
    pending_exits: set[int] = set()
    frozen_assets: set[int] = set()
    due_map: dict[int, list[tuple[int, float, int]]] = {}
    receivable_records: list[dict[str, Any]] = []
    receivable_total = 0.0
    unpaid_receivables_count = 0
    next_receivable_id = 1
    cash = float(starting_capital)
    rebalance_by_entry = _rebalance_schedule(market, schedule, start_session, end_session)

    daily_rows: list[dict[str, Any]] = []
    daily_dates: list[date] = []
    daily_arrays: dict[str, list[float]] = {
        "nav": [], "cash": [], "receivables": [], "market_value": [], "invested_value": [],
        "locked_value": [], "unresolved_value": [], "unresolved_carry_value": [],
        "nav_pre_liquidation": [], "gross_exposure": [], "locked_exposure": [],
        "unresolved_exposure": [], "spendable_cash": [],
    }
    fills: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []
    exceptions: list[dict[str, Any]] = []
    periods: list[dict[str, Any]] = []

    counters: dict[str, float] = {
        "fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
        "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "missing_entries": 0, "skipped_fills": 0, "partial_fills": 0,
        "locked_events": 0, "stale_mark_events": 0, "terminal_events": 0,
        "splits_applied": 0, "spinoffs_applied": 0, "receivables_unpaid_end": 0,
        "delayed_intended_buy_notional": 0.0, "delayed_filled_buy_notional": 0.0,
    }
    year_notional: dict[int, float] = {}
    year_cost: dict[int, float] = {}
    pending_delayed: dict[str, Any] | None = None
    last_daily_nav = float(starting_capital)
    last_daily_session = start_session - 1

    def ticker(a: int) -> str:
        return market.tickers[a]

    def log_exception(t: int, etype: str, asset: int | None, detail: str = "") -> None:
        exceptions.append({
            "session_index": int(t), "trade_date": market.sessions[t], "exception_type": etype,
            "asset_id": int(asset) if asset is not None else None,
            "ticker": ticker(asset) if asset is not None else None, "detail": detail,
        })

    def log_action(
        t: int, event_type: str, asset: int, *, amount: float = 0.0, quantity: float = 0.0,
        pay_session: int | None = None, receivable_id: int | None = None,
        event_id: str = "", detail: str = "",
    ) -> None:
        if not record_details:
            return
        actions.append({
            "session_index": int(t), "trade_date": market.sessions[t], "event_type": event_type,
            "asset_id": int(asset), "ticker": ticker(asset), "amount": float(amount),
            "quantity": float(quantity), "pay_session": pay_session,
            "receivable_id": receivable_id, "event_id": event_id, "detail": detail,
        })

    def add_receivable(t: int, asset: int, amount: float, pay_session: int | None) -> int:
        nonlocal next_receivable_id, receivable_total, unpaid_receivables_count
        rid = next_receivable_id
        next_receivable_id += 1
        receivable_total += amount
        unpaid_receivables_count += 1
        if record_details:
            receivable_records.append({
                "receivable_id": rid, "asset_id": asset, "amount": amount,
                "ex_session": t, "pay_session": pay_session, "paid_session": None,
            })
        if pay_session is not None and pay_session < market.n_sessions:
            due_map.setdefault(int(pay_session), []).append((rid, amount, asset))
        return rid

    def record_fill(
        t: int, execution: str, asset: int, side: str, qty: float, price: float,
        reason: str, signal_date: date | None = None,
    ) -> float:
        notional = qty * price
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        yr = market.sessions[t].year
        year_notional[yr] = year_notional.get(yr, 0.0) + notional
        year_cost[yr] = year_cost.get(yr, 0.0) + fee
        if record_details:
            fills.append({
                "session_index": int(t), "trade_date": market.sessions[t], "execution": execution,
                "asset_id": int(asset), "ticker": ticker(asset), "side": side,
                "quantity": float(qty), "price": float(price), "notional": float(notional),
                "fee": float(fee), "cost_bps": float(cost_bps), "reason": reason, "signal_date": signal_date,
            })
        return fee

    def add_order(
        t: int, signal_date: date | None, asset: int, side: str, req_qty: float, req_notional: float,
        fill_qty: float, fill_notional: float, status: str, reason: str,
    ) -> None:
        if not record_details:
            return
        orders.append({
            "session_index": int(t), "trade_date": market.sessions[t],
            "rebalance_signal_date": signal_date, "asset_id": int(asset), "ticker": ticker(asset),
            "side": side, "requested_quantity": float(req_qty), "requested_notional": float(req_notional),
            "filled_quantity": float(fill_qty), "filled_notional": float(fill_notional),
            "status": status, "reason": reason,
        })

    def valuation_open_price(a: int, t: int) -> float:
        if _valid_open(market, a, t):
            return float(market.opens[a, t])
        mark = float(last_mark.get(a, 0.0))
        if t > int(market.last_bar_session[a]) and unresolved_policy == "zero":
            return 0.0
        return mark

    def valuation_close_price(a: int, t: int) -> tuple[float, bool, bool]:
        if _valid_close(market, a, t):
            return float(market.closes[a, t]), False, False
        terminal = t > int(market.last_bar_session[a])
        mark = float(last_mark.get(a, 0.0))
        if terminal and unresolved_policy == "zero":
            mark = 0.0
        return mark, True, terminal

    def apply_actions(t: int) -> None:
        nonlocal cash, receivable_total, unpaid_receivables_count
        for ev in market.splits_by_session.get(t, []):
            qty = shares.get(ev.asset_id, 0.0)
            if qty > tol_qty:
                shares[ev.asset_id] = qty * float(ev.ratio)
                counters["splits_applied"] += 1
                log_action(
                    t, "split", ev.asset_id, quantity=shares[ev.asset_id], event_id=ev.event_id,
                    detail=f"old_quantity={qty!r};ratio={ev.ratio!r}",
                )
        for ev in market.spins_by_session.get(t, []):
            parent_qty = shares.get(ev.parent_asset, 0.0)
            if parent_qty <= tol_qty:
                continue
            old_qty = parent_qty
            if ev.parent_multiplier != 1.0:
                shares[ev.parent_asset] = old_qty * float(ev.parent_multiplier)
                log_action(
                    t, "spinoff_parent_reverse_split", ev.parent_asset,
                    quantity=shares[ev.parent_asset], event_id=ev.event_id,
                    detail=f"old_quantity={old_qty!r};multiplier={ev.parent_multiplier!r}",
                )
            for child in ev.children:
                child_qty = old_qty * float(child.per_share)
                if child_qty <= tol_qty:
                    continue
                shares[child.asset_id] = shares.get(child.asset_id, 0.0) + child_qty
                if child.asset_id not in last_mark:
                    last_mark[child.asset_id] = 0.0
                    last_mark_session[child.asset_id] = t - 1
                log_action(
                    t, "spinoff_child", child.asset_id, quantity=child_qty, event_id=ev.event_id,
                    detail=f"parent_asset={ev.parent_asset};parent_quantity={old_qty!r};per_share={child.per_share!r}",
                )
            counters["spinoffs_applied"] += 1
        for ev in market.dividends_by_ex_session.get(t, []):
            qty = shares.get(ev.asset_id, 0.0)
            if qty <= tol_qty or ev.cash_per_share <= 0:
                continue
            amount = qty * float(ev.cash_per_share)
            rid = add_receivable(t, ev.asset_id, amount, ev.pay_session)
            counters["dividends_accrued"] += amount
            log_action(
                t, "dividend_accrual", ev.asset_id, amount=amount, quantity=qty,
                pay_session=ev.pay_session, receivable_id=rid, event_id=ev.event_id,
                detail=f"per_share={ev.cash_per_share!r}",
            )
        for rid, amount, asset in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            unpaid_receivables_count -= 1
            counters["dividends_paid"] += amount
            if record_details:
                for rec in reversed(receivable_records):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = t
                        break
            log_action(t, "dividend_payment", asset, amount=amount, receivable_id=rid, detail="cash_release")

    def close_position(a: int) -> None:
        shares.pop(a, None)
        last_mark.pop(a, None)
        last_mark_session.pop(a, None)
        pending_exits.discard(a)
        frozen_assets.discard(a)

    def process_pending_exits(t: int) -> None:
        nonlocal cash
        if not pending_exits:
            return
        for asset in sorted(list(pending_exits)):
            qty = shares.get(asset, 0.0)
            if qty <= tol_qty:
                pending_exits.discard(asset)
                continue
            if not _valid_open(market, asset, t):
                log_exception(t, "pending_exit_locked", asset, "missing_open")
                continue
            price = float(market.opens[asset, t])
            notional = qty * price
            fee = record_fill(t, "open", asset, "sell", qty, price, "pending_exit")
            cash += notional - fee
            close_position(asset)
            add_order(t, None, asset, "sell", qty, notional, qty, notional, "filled", "pending_exit")

    def execute_primary_rebalance(t: int, signal_date: date, signal_session: int, selection_assets: list[int]) -> None:
        nonlocal cash, frozen_assets
        held_assets = [a for a, q in shares.items() if q > tol_qty]
        held_locked = {a for a in held_assets if not _valid_open(market, a, t)}
        frozen_assets = set(held_locked)
        capacity = max(0, int(portfolio_size) - len(held_locked))
        available_selected = [a for a in selection_assets if a not in held_locked][:capacity]
        selection_set = set(selection_assets)
        for a in held_assets:
            if a in held_locked:
                counters["locked_events"] += 1
                if a in selection_set:
                    pending_exits.discard(a)
                    log_exception(t, "locked_target", a, "missing_open_keep_once")
                else:
                    pending_exits.add(a)
                    log_exception(t, "locked_non_target", a, "missing_open_slot_reserved")
            elif a in available_selected:
                pending_exits.discard(a)
        open_marks = {a: valuation_open_price(a, t) for a in held_assets}
        pretrade_mv = sum(shares[a] * open_marks[a] for a in held_assets)
        pretrade_nav = cash + receivable_total + pretrade_mv
        locked_value = sum(shares[a] * open_marks[a] for a in held_locked)
        period = {
            "signal_date": signal_date, "entry_date": market.sessions[t], "pretrade_nav": float(pretrade_nav),
            "cash_before_orders": float(cash), "locked_holdings": len(held_locked),
            "selected_count": len(selection_assets), "traded_targets": 0, "missing_entries": 0,
            "skipped_entries": 0, "sell_notional": 0.0, "buy_intended_notional": 0.0,
            "buy_filled_notional": 0.0, "fees": 0.0, "turnover_notional": 0.0,
            "partial_fills": 0, "skipped_fills": 0, "holdings_after": 0, "delayed_buy_date": None,
        }
        fees_before = float(counters["fees"])
        notional_before = float(counters["buy_notional"] + counters["sell_notional"])

        tradable_targets: list[int] = []
        for a in available_selected:
            if _valid_open(market, a, t):
                tradable_targets.append(a)
            else:
                counters["missing_entries"] += 1
                period["missing_entries"] += 1
                period["skipped_fills"] += 1
                counters["skipped_fills"] += 1
                log_exception(t, "missing_entry_open", a, "allocation_idle_until_next_rebalance")
                add_order(t, signal_date, a, "buy", 0.0, float(weight_per_name * pretrade_nav), 0.0, 0.0, "skipped_missing_open", "missing_entry")
        desired_each = float(weight_per_name) * pretrade_nav
        desired_total = desired_each * len(tradable_targets)
        available_equity = max(0.0, pretrade_nav - locked_value)
        scale_cap = min(1.0, available_equity / desired_total) if desired_total > tol_value else 1.0
        target_dollars = {a: desired_each * scale_cap for a in tradable_targets}
        target_shares = {a: target_dollars[a] / float(market.opens[a, t]) for a in tradable_targets}
        tradable_set = set(tradable_targets)
        period["traded_targets"] = len(tradable_targets)

        sell_notional_this = 0.0
        for a in sorted(held_assets):
            if a in held_locked:
                continue
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                continue
            price = float(market.opens[a, t])
            if a in tradable_set:
                tgt_qty = target_shares[a]
                if qty > tgt_qty + tol_qty:
                    sell_qty = qty - tgt_qty
                    notional = sell_qty * price
                    fee = record_fill(t, "open", a, "sell", sell_qty, price, "rebalance_sell", signal_date)
                    cash += notional - fee
                    remaining = qty - sell_qty
                    if remaining <= tol_qty:
                        close_position(a)
                    else:
                        shares[a] = remaining
                    sell_notional_this += notional
                    add_order(t, signal_date, a, "sell", sell_qty, notional, sell_qty, notional, "filled", "rebalance_sell")
            else:
                sell_qty = qty
                notional = sell_qty * price
                fee = record_fill(t, "open", a, "sell", sell_qty, price, "rebalance_exit", signal_date)
                cash += notional - fee
                close_position(a)
                sell_notional_this += notional
                add_order(t, signal_date, a, "sell", sell_qty, notional, sell_qty, notional, "filled", "rebalance_exit")
        period["sell_notional"] = float(sell_notional_this)

        buy_requests: list[tuple[int, float]] = []
        for a in tradable_targets:
            price = float(market.opens[a, t])
            current_value = shares.get(a, 0.0) * price
            shortfall = target_dollars[a] - current_value
            if shortfall > tol_value:
                buy_requests.append((a, shortfall))
        total_buy = sum(v for _, v in buy_requests)
        period["buy_intended_notional"] = float(total_buy)
        if buy_requests:
            cash_available = max(0.0, cash)
            required_full = total_buy * (1.0 + cost_rate)
            scale = 1.0 if required_full <= cash_available + 1e-12 else min(1.0, cash_available / (total_buy * (1.0 + cost_rate)))
            filled_total = 0.0
            for a, intended in buy_requests:
                price = float(market.opens[a, t])
                filled_notional = intended * scale
                if filled_notional <= tol_value:
                    counters["skipped_fills"] += 1
                    period["skipped_fills"] += 1
                    add_order(t, signal_date, a, "buy", intended / price, intended, 0.0, 0.0, "skipped_insufficient_cash", "rebalance_buy")
                    continue
                qty = filled_notional / price
                fee = record_fill(t, "open", a, "buy", qty, price, "rebalance_buy", signal_date)
                cash -= filled_notional + fee
                shares[a] = shares.get(a, 0.0) + qty
                if a not in last_mark:
                    last_mark[a] = price
                    last_mark_session[a] = t
                frozen_assets.discard(a)
                filled_total += filled_notional
                status = "filled" if scale >= 1.0 - 1e-12 else "partial"
                if status == "partial":
                    counters["partial_fills"] += 1
                    period["partial_fills"] += 1
                add_order(t, signal_date, a, "buy", intended / price, intended, qty, filled_notional, status, "rebalance_buy")
            period["buy_filled_notional"] = float(filled_total)
            if scale < 1.0 - 1e-12:
                log_exception(t, "partial_fill_scale", None, f"scale={scale:.12f};intended={total_buy:.6f}")
        period["fees"] = float(counters["fees"] - fees_before)
        period["turnover_notional"] = float((counters["buy_notional"] + counters["sell_notional"]) - notional_before)
        period["holdings_after"] = int(sum(1 for q in shares.values() if q > tol_qty))
        periods.append(period)
        if cash < -1e-6:
            raise RuntimeError(f"negative cash after rebalance at {market.sessions[t]}: {cash}")

    def execute_delayed_rebalance(t: int, signal_date: date, signal_session: int, selection_assets: list[int], nav_signal: float) -> None:
        nonlocal cash, frozen_assets, pending_delayed
        held_assets = [a for a, q in shares.items() if q > tol_qty]
        held_locked = {a for a in held_assets if not _valid_open(market, a, t)}
        frozen_assets = set(held_locked)
        capacity = max(0, int(portfolio_size) - len(held_locked))
        available_selected = [a for a in selection_assets if a not in held_locked][:capacity]
        selection_set = set(selection_assets)
        for a in held_assets:
            if a in held_locked:
                counters["locked_events"] += 1
                if a in selection_set:
                    pending_exits.discard(a)
                    log_exception(t, "locked_target", a, "missing_open_keep_once")
                else:
                    pending_exits.add(a)
                    log_exception(t, "locked_non_target", a, "missing_open_slot_reserved")
            elif a in available_selected:
                pending_exits.discard(a)
        open_marks = {a: valuation_open_price(a, t) for a in held_assets}
        pretrade_mv = sum(shares[a] * open_marks[a] for a in held_assets)
        pretrade_nav = cash + receivable_total + pretrade_mv
        period = {
            "signal_date": signal_date, "entry_date": market.sessions[t], "pretrade_nav": float(pretrade_nav),
            "cash_before_orders": float(cash), "locked_holdings": len(held_locked),
            "selected_count": len(selection_assets), "traded_targets": 0, "missing_entries": 0,
            "skipped_entries": 0, "sell_notional": 0.0, "buy_intended_notional": 0.0,
            "buy_filled_notional": 0.0, "fees": 0.0, "turnover_notional": 0.0,
            "partial_fills": 0, "skipped_fills": 0, "holdings_after": 0,
            "delayed_buy_date": market.sessions[t + 1] if t + 1 < market.n_sessions and t + 1 <= end_session else None,
        }
        fees_before = float(counters["fees"])
        notional_before = float(counters["buy_notional"] + counters["sell_notional"])
        raw_target_qty: dict[int, float] = {}
        for a in available_selected:
            close_s = float(market.closes[a, signal_session])
            if not _finite_positive(close_s):
                counters["missing_entries"] += 1
                period["missing_entries"] += 1
                period["skipped_fills"] += 1
                counters["skipped_fills"] += 1
                log_exception(t, "missing_signal_close", a, "delayed_target_skipped")
                continue
            raw_target_qty[a] = (float(weight_per_name) * nav_signal) / close_s
            split_mult = _split_product(market, a, signal_session + 1, t)
            target_qty_at_t = raw_target_qty[a] * split_mult
            qty = shares.get(a, 0.0)
            if qty > target_qty_at_t + tol_qty and _valid_open(market, a, t):
                price = float(market.opens[a, t])
                sell_qty = qty - target_qty_at_t
                notional = sell_qty * price
                fee = record_fill(t, "open", a, "sell", sell_qty, price, "delayed_trim_sell", signal_date)
                cash += notional - fee
                remaining = qty - sell_qty
                if remaining <= tol_qty:
                    close_position(a)
                else:
                    shares[a] = remaining
                period["sell_notional"] += notional
                add_order(t, signal_date, a, "sell", sell_qty, notional, sell_qty, notional, "filled", "delayed_trim_sell")
        target_set = set(raw_target_qty)
        for a in sorted(held_assets):
            if a in held_locked or a in target_set:
                continue
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                continue
            if not _valid_open(market, a, t):
                continue
            price = float(market.opens[a, t])
            notional = qty * price
            fee = record_fill(t, "open", a, "sell", qty, price, "delayed_exit", signal_date)
            cash += notional - fee
            close_position(a)
            period["sell_notional"] += notional
            add_order(t, signal_date, a, "sell", qty, notional, qty, notional, "filled", "delayed_exit")
        period["traded_targets"] = len(raw_target_qty)
        period["fees"] = float(counters["fees"] - fees_before)
        period["turnover_notional"] = float((counters["buy_notional"] + counters["sell_notional"]) - notional_before)
        period["holdings_after"] = int(sum(1 for q in shares.values() if q > tol_qty))
        periods.append(period)
        if t + 1 <= end_session:
            pending_delayed = {
                "buy_session": t + 1, "signal_date": signal_date,
                "signal_session": signal_session, "targets": raw_target_qty, "period": period,
            }
        if cash < -1e-6:
            raise RuntimeError(f"negative cash after delayed sells at {market.sessions[t]}: {cash}")

    def execute_delayed_buys(t: int, plan: dict[str, Any], buy_budget: float) -> None:
        nonlocal cash
        signal_date = plan["signal_date"]
        signal_session = int(plan["signal_session"])
        period = plan["period"]
        requests: list[tuple[int, float, float, float]] = []
        fees_before = float(counters["fees"])
        notional_before = float(counters["buy_notional"] + counters["sell_notional"])
        for a, raw_qty in plan["targets"].items():
            split_mult = _split_product(market, a, signal_session + 1, t)
            target_qty = float(raw_qty) * split_mult
            current_qty = shares.get(a, 0.0)
            desired_qty = max(0.0, target_qty - current_qty)
            if desired_qty <= tol_qty:
                continue
            if not _valid_open(market, a, t):
                counters["missing_entries"] += 1
                counters["skipped_fills"] += 1
                period["missing_entries"] += 1
                period["skipped_fills"] += 1
                log_exception(t, "missing_entry_open", a, "delayed_allocation_idle_until_next_rebalance")
                add_order(t, signal_date, a, "buy", desired_qty, 0.0, 0.0, 0.0, "skipped_missing_open", "delayed_buy")
                continue
            price = float(market.opens[a, t])
            requests.append((a, desired_qty, desired_qty * price, price))
        total_intended = sum(item[2] for item in requests)
        if requests:
            cash_available = max(0.0, min(float(buy_budget), cash))
            required_full = total_intended * (1.0 + cost_rate)
            scale = 1.0 if required_full <= cash_available + 1e-12 else min(1.0, cash_available / (total_intended * (1.0 + cost_rate)))
            filled_total = 0.0
            for a, desired_qty, intended, price in requests:
                filled_notional = intended * scale
                if filled_notional <= tol_value:
                    counters["skipped_fills"] += 1
                    period["skipped_fills"] += 1
                    add_order(t, signal_date, a, "buy", desired_qty, intended, 0.0, 0.0, "skipped_insufficient_cash", "delayed_buy")
                    continue
                qty = filled_notional / price
                fee = record_fill(t, "open", a, "buy", qty, price, "delayed_buy", signal_date)
                cash -= filled_notional + fee
                shares[a] = shares.get(a, 0.0) + qty
                if a not in last_mark:
                    last_mark[a] = price
                    last_mark_session[a] = t
                frozen_assets.discard(a)
                filled_total += filled_notional
                status = "filled" if scale >= 1.0 - 1e-12 else "partial"
                if status == "partial":
                    counters["partial_fills"] += 1
                    period["partial_fills"] += 1
                add_order(t, signal_date, a, "buy", desired_qty, intended, qty, filled_notional, status, "delayed_buy")
            counters["delayed_intended_buy_notional"] += total_intended
            counters["delayed_filled_buy_notional"] += filled_total
            period["buy_intended_notional"] += total_intended
            period["buy_filled_notional"] += filled_total
            if scale < 1.0 - 1e-12:
                log_exception(t, "partial_fill_scale", None, f"scale={scale:.12f};intended={total_intended:.6f}")
        period["fees"] = float(counters["fees"] - fees_before + period["fees"])
        period["turnover_notional"] = float(
            (counters["buy_notional"] + counters["sell_notional"]) - notional_before + period["turnover_notional"]
        )
        period["holdings_after"] = int(sum(1 for q in shares.values() if q > tol_qty))
        if cash < -1e-6:
            raise RuntimeError(f"negative cash after delayed buys at {market.sessions[t]}: {cash}")

    for t in range(start_session, end_session + 1):
        date_t = market.sessions[t]
        nav_signal_prev = last_daily_nav if last_daily_session == t - 1 else float(starting_capital)
        apply_actions(t)
        rebalance = rebalance_by_entry.get(t)

        if rebalance is None:
            cash_settled_before_exits = cash
            process_pending_exits(t)
            if pending_delayed is not None and pending_delayed["buy_session"] == t:
                execute_delayed_buys(t, pending_delayed, cash_settled_before_exits)
                pending_delayed = None
        else:
            signal_date, signal_session, selection_assets = rebalance
            if mode == "primary":
                execute_primary_rebalance(t, signal_date, signal_session, selection_assets)
            else:
                execute_delayed_rebalance(t, signal_date, signal_session, selection_assets, nav_signal_prev)

        # Daily close marks.
        invested_before = 0.0
        market_value_after = 0.0
        locked_value_after = 0.0
        unresolved_value = 0.0
        unresolved_carry_value = 0.0
        for a in list(shares.keys()):
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                close_position(a)
                continue
            mark, missing, terminal = valuation_close_price(a, t)
            if not missing:
                last_mark[a] = mark
                last_mark_session[a] = t
            else:
                counters["stale_mark_events"] += 1
                if terminal:
                    counters["terminal_events"] += 1
                    log_exception(t, "terminal_unresolved", a, f"last_bar_session={int(market.last_bar_session[a])}")
                log_exception(t, "stale_mark", a, "terminal" if terminal else "temporary_missing_session")
                age = t - int(last_mark_session.get(a, t))
                log_exception(t, "unresolved_age", a, f"age_sessions={age}")
            value = qty * mark
            if missing:
                carry_price = float(last_mark.get(a, 0.0))
                unresolved_carry_value += qty * carry_price
                unresolved_value += value
            market_value_after += value
            if a in frozen_assets:
                locked_value_after += value
            invested_before += value

        if -1e-8 < cash < 0.0:
            cash = 0.0
        # Recompute unresolved carry for the same policy-consistent missing set on terminal zero marks.
        nav_pre_liquidation = cash + receivable_total + market_value_after
        if t == end_session:
            for a in sorted(list(shares.keys())):
                qty = shares.get(a, 0.0)
                if qty <= tol_qty:
                    continue
                if _valid_close(market, a, t):
                    price = float(market.closes[a, t])
                    notional = qty * price
                    fee = record_fill(t, "close", a, "sell", qty, price, "final_liquidation", None)
                    cash += notional - fee
                    close_position(a)
                    add_order(t, None, a, "sell", qty, notional, qty, notional, "filled", "final_liquidation")
                else:
                    log_exception(t, "terminal_unresolved", a, "cannot_liquidate_final_close")
            market_value_after = 0.0
            unresolved_value = 0.0
            unresolved_carry_value = 0.0
            locked_value_after = 0.0
            for a, qty in list(shares.items()):
                if qty <= tol_qty:
                    close_position(a)
                    continue
                mark, missing, terminal = valuation_close_price(a, t)
                value = qty * mark
                market_value_after += value
                if missing:
                    unresolved_value += value
                    unresolved_carry_value += qty * float(last_mark.get(a, 0.0))
                if a in frozen_assets:
                    locked_value_after += value
            if -1e-8 < cash < 0.0:
                cash = 0.0
            nav = cash + receivable_total + market_value_after
        else:
            nav = nav_pre_liquidation

        if cash < -1e-6:
            raise RuntimeError(f"negative cash at close {date_t}: {cash}")
        if not math.isfinite(nav):
            raise RuntimeError(f"non-finite NAV at {date_t}")
        if abs(nav - (cash + receivable_total + market_value_after)) > max(1e-6, abs(nav) * 1e-11):
            raise RuntimeError(f"daily NAV reconciliation failed at {date_t}: {nav}")

        daily_dates.append(date_t)
        daily_arrays["nav"].append(float(nav))
        daily_arrays["cash"].append(float(cash))
        daily_arrays["receivables"].append(float(receivable_total))
        daily_arrays["market_value"].append(float(market_value_after))
        daily_arrays["invested_value"].append(float(invested_before))
        daily_arrays["locked_value"].append(float(locked_value_after))
        daily_arrays["unresolved_value"].append(float(unresolved_value))
        daily_arrays["unresolved_carry_value"].append(float(unresolved_carry_value))
        daily_arrays["nav_pre_liquidation"].append(float(nav_pre_liquidation))
        denom = nav if abs(nav) > 1e-12 else 1.0
        daily_arrays["gross_exposure"].append(float(invested_before / denom))
        daily_arrays["locked_exposure"].append(float(locked_value_after / denom))
        daily_arrays["unresolved_exposure"].append(float(unresolved_value / denom))
        daily_arrays["spendable_cash"].append(float(cash))
        if record_details:
            daily_rows.append({
                "session_index": int(t), "trade_date": date_t, "cash": float(cash),
                "receivables": float(receivable_total), "market_value": float(market_value_after),
                "invested_value": float(invested_before), "locked_value": float(locked_value_after),
                "unresolved_value": float(unresolved_value),
                "unresolved_carry_value": float(unresolved_carry_value),
                "nav": float(nav), "nav_pre_liquidation": float(nav_pre_liquidation),
                "gross_exposure": float(invested_before / denom),
                "locked_exposure": float(locked_value_after / denom),
                "unresolved_exposure": float(unresolved_value / denom),
                "spendable_cash": float(cash),
            })
        last_daily_nav = float(nav)
        last_daily_session = t

    if not record_details:
        unpaid_receivables_count = int(unpaid_receivables_count)
    counters["receivables_unpaid_end"] = int(unpaid_receivables_count)
    summary: dict[str, Any] = {
        "label": label, "mode": mode, "unresolved_policy": unresolved_policy,
        "cost_bps": float(cost_bps), "starting_capital": float(starting_capital),
        "start_date": str(market.sessions[start_session]), "end_date": str(market.sessions[end_session]),
        "ending_nav": float(daily_arrays["nav"][-1]), "cash": float(daily_arrays["cash"][-1]),
        "receivables": float(daily_arrays["receivables"][-1]),
        "market_value": float(daily_arrays["market_value"][-1]),
        "unresolved_value": float(daily_arrays["unresolved_value"][-1]),
        "unresolved_carry_value": float(daily_arrays["unresolved_carry_value"][-1]),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(year_notional.items())},
        "annual_costs": {str(y): float(v) for y, v in sorted(year_cost.items())},
        "daily_nav": np.array(daily_arrays["nav"], dtype=np.float64),
        "daily_cash": np.array(daily_arrays["cash"], dtype=np.float64),
        "daily_receivables": np.array(daily_arrays["receivables"], dtype=np.float64),
        "daily_market_value": np.array(daily_arrays["market_value"], dtype=np.float64),
        "daily_invested_value": np.array(daily_arrays["invested_value"], dtype=np.float64),
        "daily_locked_value": np.array(daily_arrays["locked_value"], dtype=np.float64),
        "daily_unresolved_value": np.array(daily_arrays["unresolved_value"], dtype=np.float64),
        "daily_unresolved_carry_value": np.array(daily_arrays["unresolved_carry_value"], dtype=np.float64),
        "daily_gross_exposure": np.array(daily_arrays["gross_exposure"], dtype=np.float64),
        "daily_locked_exposure": np.array(daily_arrays["locked_exposure"], dtype=np.float64),
        "daily_unresolved_exposure": np.array(daily_arrays["unresolved_exposure"], dtype=np.float64),
        "daily_spendable_cash": np.array(daily_arrays["spendable_cash"], dtype=np.float64),
        "daily_dates": np.array(daily_dates, dtype=object),
        "receivable_records": receivable_records if record_details else [],
    }
    for k, v in counters.items():
        if k in {
            "fills", "buys", "sells", "missing_entries", "skipped_fills", "partial_fills",
            "locked_events", "stale_mark_events", "terminal_events", "splits_applied",
            "spinoffs_applied", "receivables_unpaid_end",
        }:
            summary[k] = int(v)
        else:
            summary[k] = float(v)
    intended_delayed = float(summary.get("delayed_intended_buy_notional", 0.0))
    filled_delayed = float(summary.get("delayed_filled_buy_notional", 0.0))
    summary["delayed_buy_utilization"] = float(filled_delayed / intended_delayed) if intended_delayed > 0 else None
    if record_details:
        summary["daily_df"] = _frame(daily_rows, DAILY_SCHEMA)
        summary["fills_df"] = _frame(fills, FILL_SCHEMA)
        summary["actions_df"] = _frame(actions, ACTION_SCHEMA)
        summary["orders_df"] = _frame(orders, ORDER_SCHEMA)
        summary["exceptions_df"] = _frame(exceptions, EXCEPTION_SCHEMA)
        summary["periods_df"] = _frame(periods, PERIOD_SCHEMA)
    return summary


def simulate_benchmark(
    market: MarketData,
    asset_id: int,
    *,
    start_session: int,
    end_session: int,
    starting_capital: float = 100_000.0,
    cost_bps: float = 10.0,
    unresolved_policy: str = "carry",
    record_details: bool = False,
    label: str = "SPY",
) -> dict[str, Any]:
    """Buy once at the first open; hold through the final close including distributions."""
    cost_rate = float(cost_bps) / 10_000.0
    shares = 0.0
    cash = float(starting_capital)
    last_mark = 0.0
    receivable_total = 0.0
    unpaid_receivables_count = 0
    next_rid = 1
    due_map: dict[int, list[tuple[int, float]]] = {}
    receivables: list[dict[str, Any]] = []
    daily_rows: list[dict[str, Any]] = []
    daily_nav: list[float] = []
    daily_cash: list[float] = []
    daily_receivables: list[float] = []
    daily_market: list[float] = []
    daily_invested: list[float] = []
    daily_unresolved: list[float] = []
    daily_unresolved_carry: list[float] = []
    fills: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    counters: dict[str, float] = {
        "fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
        "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "splits_applied": 0, "spinoffs_applied": 0, "stale_mark_events": 0,
        "terminal_events": 0, "receivables_unpaid_end": 0,
    }
    year_notional: dict[int, float] = {}
    year_cost: dict[int, float] = {}

    def record_fill(t: int, execution: str, side: str, qty: float, price: float, reason: str) -> float:
        notional = qty * price
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        yr = market.sessions[t].year
        year_notional[yr] = year_notional.get(yr, 0.0) + notional
        year_cost[yr] = year_cost.get(yr, 0.0) + fee
        if record_details:
            fills.append({
                "session_index": int(t), "trade_date": market.sessions[t], "execution": execution,
                "asset_id": int(asset_id), "ticker": market.tickers[asset_id], "side": side,
                "quantity": float(qty), "price": float(price), "notional": float(notional),
                "fee": float(fee), "cost_bps": float(cost_bps), "reason": reason, "signal_date": None,
            })
        return fee

    def log_action(t: int, event_type: str, *, amount: float = 0.0, quantity: float = 0.0,
                   pay_session: int | None = None, receivable_id: int | None = None,
                   event_id: str = "", detail: str = "") -> None:
        if record_details:
            actions.append({
                "session_index": int(t), "trade_date": market.sessions[t], "event_type": event_type,
                "asset_id": int(asset_id), "ticker": market.tickers[asset_id], "amount": float(amount),
                "quantity": float(quantity), "pay_session": pay_session, "receivable_id": receivable_id,
                "event_id": event_id, "detail": detail,
            })

    for t in range(start_session, end_session + 1):
        date_t = market.sessions[t]
        for ev in market.splits_by_session.get(t, []):
            if ev.asset_id == asset_id and shares > 0:
                shares *= float(ev.ratio)
                counters["splits_applied"] += 1
                log_action(t, "split", quantity=shares, event_id=ev.event_id, detail=f"ratio={ev.ratio!r}")
        for ev in market.spins_by_session.get(t, []):
            if ev.parent_asset == asset_id and shares > 0:
                if ev.parent_multiplier != 1.0:
                    shares *= float(ev.parent_multiplier)
                counters["spinoffs_applied"] += 1
                log_action(t, "spinoff_parent", quantity=shares, event_id=ev.event_id, detail=ev.kind)
        for ev in market.dividends_by_ex_session.get(t, []):
            if ev.asset_id == asset_id and shares > 0 and ev.cash_per_share > 0:
                amount = shares * float(ev.cash_per_share)
                receivable_total += amount
                unpaid_receivables_count += 1
                counters["dividends_accrued"] += amount
                rid = next_rid
                next_rid += 1
                if record_details:
                    receivables.append({"receivable_id": rid, "amount": amount, "ex_session": t, "pay_session": ev.pay_session, "paid_session": None})
                if ev.pay_session is not None and ev.pay_session < market.n_sessions:
                    due_map.setdefault(int(ev.pay_session), []).append((rid, amount))
                log_action(t, "dividend_accrual", amount=amount, quantity=shares, pay_session=ev.pay_session, receivable_id=rid, event_id=ev.event_id, detail=f"per_share={ev.cash_per_share!r}")
        for rid, amount in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            unpaid_receivables_count -= 1
            counters["dividends_paid"] += amount
            if record_details:
                for rec in reversed(receivables):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = t
                        break
            log_action(t, "dividend_payment", amount=amount, receivable_id=rid, detail="cash_release")

        if t == start_session:
            if not _valid_open(market, asset_id, t):
                raise RuntimeError("benchmark missing first open")
            price = float(market.opens[asset_id, t])
            notional = cash / (1.0 + cost_rate)
            qty = notional / price
            fee = record_fill(t, "open", "buy", qty, price, "benchmark_entry")
            cash -= notional + fee
            shares = qty
            last_mark = price

        missing = False
        if _valid_close(market, asset_id, t):
            last_mark = float(market.closes[asset_id, t])
            mark = last_mark
        else:
            missing = True
            mark = last_mark
            counters["stale_mark_events"] += 1
            if t > int(market.last_bar_session[asset_id]):
                counters["terminal_events"] += 1
        if t == end_session:
            price = float(market.closes[asset_id, t]) if _valid_close(market, asset_id, t) else None
            invested = shares * mark
            nav_pre_liquidation = cash + receivable_total + invested
            if shares > 0 and price is not None:
                notional = shares * price
                fee = record_fill(t, "close", "sell", shares, price, "benchmark_liquidation")
                cash += notional - fee
                shares = 0.0
            if -1e-8 < cash < 0.0:
                cash = 0.0
            mark_value = shares * mark
            nav = cash + receivable_total + mark_value
        else:
            mark_value = shares * mark
            invested = mark_value
            nav_pre_liquidation = cash + receivable_total + mark_value
            nav = nav_pre_liquidation
        daily_nav.append(float(nav))
        daily_cash.append(float(cash))
        daily_receivables.append(float(receivable_total))
        daily_market.append(float(mark_value))
        daily_invested.append(float(invested))
        daily_unresolved.append(float(mark_value if missing else 0.0))
        daily_unresolved_carry.append(float(mark_value if missing else 0.0))
        if record_details:
            daily_rows.append({
                "session_index": int(t), "trade_date": date_t, "cash": float(cash),
                "receivables": float(receivable_total), "market_value": float(mark_value),
                "invested_value": float(invested), "locked_value": 0.0,
                "unresolved_value": float(mark_value if missing else 0.0),
                "unresolved_carry_value": float(mark_value if missing else 0.0),
                "nav": float(nav), "nav_pre_liquidation": float(nav_pre_liquidation),
                "gross_exposure": float(invested / nav if nav else 0.0),
                "locked_exposure": 0.0,
                "unresolved_exposure": float((mark_value if missing else 0.0) / nav if nav else 0.0),
                "spendable_cash": float(cash),
            })
    counters["receivables_unpaid_end"] = int(unpaid_receivables_count)
    summary: dict[str, Any] = {
        "label": label, "mode": "benchmark", "unresolved_policy": unresolved_policy,
        "cost_bps": float(cost_bps), "starting_capital": float(starting_capital),
        "start_date": str(market.sessions[start_session]), "end_date": str(market.sessions[end_session]),
        "ending_nav": float(daily_nav[-1]), "cash": float(daily_cash[-1]),
        "receivables": float(daily_receivables[-1]), "market_value": float(daily_market[-1]),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(year_notional.items())},
        "annual_costs": {str(y): float(v) for y, v in sorted(year_cost.items())},
        "daily_nav": np.array(daily_nav, dtype=np.float64),
        "daily_cash": np.array(daily_cash, dtype=np.float64),
        "daily_receivables": np.array(daily_receivables, dtype=np.float64),
        "daily_market_value": np.array(daily_market, dtype=np.float64),
        "daily_invested_value": np.array(daily_invested, dtype=np.float64),
        "daily_locked_value": np.zeros(len(daily_nav), dtype=np.float64),
        "daily_unresolved_value": np.array(daily_unresolved, dtype=np.float64),
        "daily_unresolved_carry_value": np.array(daily_unresolved_carry, dtype=np.float64),
        "daily_gross_exposure": np.array(daily_invested, dtype=np.float64) / np.array(daily_nav, dtype=np.float64),
        "daily_locked_exposure": np.zeros(len(daily_nav), dtype=np.float64),
        "daily_unresolved_exposure": np.array(daily_unresolved, dtype=np.float64) / np.array(daily_nav, dtype=np.float64),
        "daily_spendable_cash": np.array(daily_cash, dtype=np.float64),
        "daily_dates": np.array([market.sessions[t] for t in range(start_session, end_session + 1)], dtype=object),
        "receivable_records": receivables if record_details else [],
    }
    for k, v in counters.items():
        if k in {"fills", "buys", "sells", "splits_applied", "spinoffs_applied", "stale_mark_events", "terminal_events", "receivables_unpaid_end"}:
            summary[k] = int(v)
        else:
            summary[k] = float(v)
    if record_details:
        summary["daily_df"] = _frame(daily_rows, DAILY_SCHEMA)
        summary["fills_df"] = _frame(fills, FILL_SCHEMA)
        summary["actions_df"] = _frame(actions, ACTION_SCHEMA)
    return summary
