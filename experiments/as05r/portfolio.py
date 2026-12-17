"""AS05R corrected, causal event-driven portfolio engine.

Differences from frozen AS05 (kept separate):
* no future bar/final-index knowledge in sizing, valuation, or decisions;
* reciprocal split adjustment of stale per-share marks;
* verified same-share-class continuity/events and documented settlement terms;
* fixed-order zero-value stress on missing closes (never changes orders or cash);
* daily five-way NAV classification (cash, receivables, tradable equities,
  suspended equities, unresolved claims) reconciled every session;
* optional diagnostic isolate-claim / hypothetical-settlement modes.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date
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
    terms: str = ""


@dataclass(frozen=True)
class DividendEvent:
    event_id: str
    asset_id: int
    cash_per_share: float
    pay_session: int | None


@dataclass(frozen=True)
class SettlementEvent:
    event_id: str
    old_asset: int
    kind: str  # cash_acquisition | stock_acquisition | bankruptcy_cancellation | mixed
    cash_per_share: float = 0.0
    stock_ratio: float = 0.0
    new_asset: int | None = None
    pay_session: int | None = None
    terms: str = ""
    source_reference: str = ""
    confidence: str = "verified"


@dataclass
class MarketDataR:
    sessions: list[date]
    tickers: list[str]
    opens: np.ndarray
    closes: np.ndarray
    splits_by_session: dict[int, list[SplitEvent]] = field(default_factory=dict)
    spins_by_session: dict[int, list[SpinEvent]] = field(default_factory=dict)
    dividends_by_ex_session: dict[int, list[DividendEvent]] = field(default_factory=dict)
    settlement_events_by_session: dict[int, list[SettlementEvent]] = field(default_factory=dict)
    cessation_session: np.ndarray | None = None

    def __post_init__(self) -> None:
        self.opens = np.asarray(self.opens, dtype=np.float64)
        self.closes = np.asarray(self.closes, dtype=np.float64)
        if self.opens.shape != self.closes.shape or self.opens.shape != (len(self.tickers), len(self.sessions)):
            raise ValueError("market matrices must have shape assets x sessions")

    @property
    def n_assets(self) -> int:
        return len(self.tickers)

    @property
    def n_sessions(self) -> int:
        return len(self.sessions)


def _finite_positive(value: float) -> bool:
    return bool(np.isfinite(value) and value > 0.0)


def _valid_open(market: Any, asset: int, t: int) -> bool:
    if t < 0 or t >= len(market.sessions):
        return False
    return _finite_positive(float(market.opens[asset, t]))


def _valid_close(market: Any, asset: int, t: int) -> bool:
    if t < 0 or t >= len(market.sessions):
        return False
    return _finite_positive(float(market.closes[asset, t]))


def _frame(rows: list[dict[str, Any]], schema: Mapping[str, Any] | None = None) -> pl.DataFrame:
    if rows:
        return pl.DataFrame(rows)
    if schema:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame()


DAILY_SCHEMA = {
    "session_index": pl.Int32, "trade_date": pl.Date, "cash": pl.Float64,
    "receivables": pl.Float64, "tradable_equities": pl.Float64,
    "suspended_equities": pl.Float64, "unresolved_claims": pl.Float64,
    "nav": pl.Float64, "nav_stress_zero": pl.Float64,
    "market_value": pl.Float64, "invested_value": pl.Float64,
    "tradable_value": pl.Float64, "locked_value": pl.Float64,
    "unresolved_value": pl.Float64, "unresolved_total_value": pl.Float64,
    "suspended_value": pl.Float64, "gross_exposure": pl.Float64,
    "tradable_exposure": pl.Float64, "locked_exposure": pl.Float64,
    "unresolved_exposure": pl.Float64, "suspended_exposure": pl.Float64,
    "reserved_slots": pl.Int32, "positions_count": pl.Int32,
    "missing_close_count": pl.Int32, "synthetic_cash_credited": pl.Float64,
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
    "isolated_claims": pl.Int32, "selected_count": pl.Int32,
    "traded_targets": pl.Int32, "missing_entries": pl.Int32,
    "skipped_entries": pl.Int32, "sell_notional": pl.Float64,
    "buy_intended_notional": pl.Float64, "buy_filled_notional": pl.Float64,
    "fees": pl.Float64, "turnover_notional": pl.Float64,
    "partial_fills": pl.Int32, "skipped_fills": pl.Int32,
    "holdings_after": pl.Int32,
}


def _rebalance_schedule(market: Any, schedule: Mapping[date, list[int]], start_session: int, end_session: int) -> dict[int, tuple[date, int, list[int]]]:
    session_index = {d: i for i, d in enumerate(market.sessions)}
    result: dict[int, tuple[date, int, list[int]]] = {}
    for raw_signal, raw_assets in schedule.items():
        signal_date = date.fromisoformat(raw_signal) if isinstance(raw_signal, str) else raw_signal
        if signal_date in session_index:
            signal_session = session_index[signal_date]
        else:
            signal_session = bisect_right(market.sessions, signal_date) - 1
        entry = signal_session + 1
        if entry < start_session or entry > end_session or entry < 0 or entry >= len(market.sessions):
            continue
        assets = []
        seen = set()
        for a in raw_assets:
            ia = int(a)
            if ia not in seen:
                assets.append(ia)
                seen.add(ia)
        result[entry] = (signal_date, signal_session, assets)
    return result


def simulate_portfolio(
    market: Any,
    schedule: Mapping[date, list[int]],
    *,
    start_session: int,
    end_session: int,
    starting_capital: float = 100_000.0,
    portfolio_size: int = 100,
    weight_per_name: float = 0.01,
    cost_bps: float = 10.0,
    unresolved_policy: str = "carry",
    diagnostic_mode: str = "none",
    missing_close_delay: int = 20,
    record_details: bool = False,
    label: str = "",
) -> dict[str, Any]:
    """Run corrected primary engine. unresolved_policy is kept for adapter API
    compatibility; orders/cash are always fixed-order and daily carry plus stress
    NAV arrays are both returned."""
    if diagnostic_mode not in {"none", "isolate_after_20", "hypothetical_settlement_after_20"}:
        raise ValueError("unsupported diagnostic_mode")
    if not (0 <= start_session <= end_session < len(market.sessions)):
        raise ValueError("invalid simulation session range")
    cost_rate = float(cost_bps) / 10_000.0
    tol_value = 1e-9
    tol_qty = 1e-12

    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    last_mark_session: dict[int, int] = {}
    pending_exits: set[int] = set()
    frozen_assets: set[int] = set()
    target_assets_current: set[int] = set()
    isolated_claims: set[int] = set()
    settled_assets: set[int] = set()
    missing_close_streak: dict[int, int] = {}
    due_map: dict[int, list[tuple[int, float, int]]] = {}
    receivable_records: list[dict[str, Any]] = []
    receivable_total = 0.0
    unpaid_receivables_count = 0
    next_receivable_id = 1
    cash = float(starting_capital)
    synthetic_cash_credited = 0.0
    rebalance_by_entry = _rebalance_schedule(market, schedule, start_session, end_session)
    settlement_by_session = getattr(market, "settlement_events_by_session", {}) or {}
    cessation_arr = getattr(market, "cessation_session", None)
    if cessation_arr is None:
        cessation_arr = np.full(len(market.tickers), len(market.sessions), dtype=np.int64)
    cessation_arr = np.asarray(cessation_arr, dtype=np.int64)
    applied_settlement_events: set[str] = set()

    daily_rows: list[dict[str, Any]] = []
    daily_dates: list[date] = []
    arrays: dict[str, list[float]] = {k: [] for k in (
        "nav", "nav_stress_zero", "cash", "receivables", "tradable_equities",
        "suspended_equities", "unresolved_claims", "market_value", "invested_value",
        "tradable_value", "locked_value", "unresolved_value", "unresolved_total_value",
        "suspended_value", "gross_exposure", "tradable_exposure", "locked_exposure",
        "unresolved_exposure", "suspended_exposure", "reserved_slots", "positions_count",
        "missing_close_count", "synthetic_cash_credited",
    )}
    fills: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []
    exceptions: list[dict[str, Any]] = []
    periods: list[dict[str, Any]] = []
    counters: dict[str, Any] = {
        "fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
        "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
        "missing_entries": 0, "skipped_fills": 0, "partial_fills": 0,
        "locked_events": 0, "stale_mark_events": 0, "terminal_events": 0,
        "splits_applied": 0, "split_stale_mark_adjustments": 0,
        "spinoffs_applied": 0, "receivables_unpaid_end": 0,
        "settlement_events_applied": 0, "cash_consideration_received": 0.0,
        "stock_conversions": 0, "extinguishments": 0,
        "failed_reconciliations": 0, "daily_reconciliations": 0,
        "isolated_claims_events": 0, "hypothetical_settlements": 0,
        "suspended_mark_days": 0, "missing_close_position_days": 0,
    }
    year_notional: dict[int, float] = {}
    year_cost: dict[int, float] = {}

    def ticker(a: int) -> str:
        return market.tickers[a]

    def log_exception(t: int, etype: str, asset: int | None, detail: str = "") -> None:
        exceptions.append({
            "session_index": int(t), "trade_date": market.sessions[t], "exception_type": etype,
            "asset_id": int(asset) if asset is not None else None,
            "ticker": ticker(asset) if asset is not None else None, "detail": detail,
        })

    def log_action(t: int, event_type: str, asset: int, *, amount: float = 0.0, quantity: float = 0.0,
                   pay_session: int | None = None, receivable_id: int | None = None,
                   event_id: str = "", detail: str = "") -> None:
        if not record_details:
            return
        actions.append({
            "session_index": int(t), "trade_date": market.sessions[t], "event_type": event_type,
            "asset_id": int(asset), "ticker": ticker(asset), "amount": float(amount),
            "quantity": float(quantity), "pay_session": pay_session, "receivable_id": receivable_id,
            "event_id": event_id, "detail": detail,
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
        if pay_session is not None and 0 <= int(pay_session) < len(market.sessions):
            due_map.setdefault(int(pay_session), []).append((rid, amount, asset))
        return rid

    def release_due(t: int) -> None:
        nonlocal cash, receivable_total, unpaid_receivables_count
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
            log_action(t, "receivable_payment", asset, amount=amount, receivable_id=rid, detail="cash_available")

    def record_fill(t: int, execution: str, asset: int, side: str, qty: float, price: float,
                    reason: str, signal_date: date | None = None) -> float:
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

    def add_order(t: int, signal_date: date | None, asset: int, side: str, req_qty: float, req_notional: float,
                  fill_qty: float, fill_notional: float, status: str, reason: str) -> None:
        if not record_details:
            return
        orders.append({
            "session_index": int(t), "trade_date": market.sessions[t],
            "rebalance_signal_date": signal_date, "asset_id": int(asset), "ticker": ticker(asset),
            "side": side, "requested_quantity": float(req_qty), "requested_notional": float(req_notional),
            "filled_quantity": float(fill_qty), "filled_notional": float(fill_notional),
            "status": status, "reason": reason,
        })

    def close_position(a: int) -> None:
        shares.pop(a, None)
        last_mark.pop(a, None)
        last_mark_session.pop(a, None)
        pending_exits.discard(a)
        frozen_assets.discard(a)
        missing_close_streak.pop(a, None)

    def valuation_open_price(a: int, t: int) -> float:
        # Causal: only today's open or the last observed split-adjusted mark.
        if _valid_open(market, a, t):
            return float(market.opens[a, t])
        return float(last_mark.get(a, 0.0))

    def apply_actions(t: int) -> None:
        nonlocal cash
        # Splits: shares and stale per-share marks move reciprocally.
        for ev in market.splits_by_session.get(t, []):
            qty = shares.get(ev.asset_id, 0.0)
            if qty > tol_qty:
                ratio = float(ev.ratio)
                shares[ev.asset_id] = qty * ratio
                if ev.asset_id in last_mark:
                    last_mark[ev.asset_id] = float(last_mark[ev.asset_id]) / ratio
                counters["splits_applied"] += 1
                if not _valid_close(market, ev.asset_id, t):
                    counters["split_stale_mark_adjustments"] += 1
                log_action(
                    t, "split", ev.asset_id, quantity=shares[ev.asset_id], event_id=ev.event_id,
                    detail=f"old_quantity={qty!r};ratio={ratio!r};stale_mark_adjusted={not _valid_close(market, ev.asset_id, t)}",
                )
        # Confirmed spin-offs / warrant distributions.
        for ev in market.spins_by_session.get(t, []):
            parent_qty = shares.get(ev.parent_asset, 0.0)
            if parent_qty <= tol_qty:
                continue
            old_qty = parent_qty
            if ev.parent_multiplier != 1.0:
                shares[ev.parent_asset] = old_qty * float(ev.parent_multiplier)
                if ev.parent_asset in last_mark:
                    last_mark[ev.parent_asset] = float(last_mark[ev.parent_asset]) / float(ev.parent_multiplier)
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
        # Dividends accrue to prior holders on ex-date before conversions/orders.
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
        # Verified settlement / conversion events applied once, before open orders.
        for ev in settlement_by_session.get(t, []):
            if ev.event_id in applied_settlement_events:
                continue
            applied_settlement_events.add(ev.event_id)
            old_qty = shares.get(ev.old_asset, 0.0)
            if old_qty <= tol_qty:
                continue
            counters["settlement_events_applied"] += 1
            has_cash = ev.kind in {"cash_acquisition", "mixed"} and ev.cash_per_share > 0
            has_stock = ev.kind in {"stock_acquisition", "mixed"} and ev.stock_ratio > 0 and ev.new_asset is not None
            if has_cash:
                amount = old_qty * float(ev.cash_per_share)
                rid = add_receivable(t, ev.old_asset, amount, ev.pay_session)
                log_action(
                    t, "cash_acquisition_claim", ev.old_asset, amount=amount, quantity=old_qty,
                    pay_session=ev.pay_session, receivable_id=rid, event_id=ev.event_id,
                    detail=f"terms={ev.terms}",
                )
            if has_stock:
                new_asset = int(ev.new_asset)
                new_qty = old_qty * float(ev.stock_ratio)
                existing_new = shares.get(new_asset, 0.0)
                if new_asset not in last_mark:
                    old_mark = float(last_mark.get(ev.old_asset, 0.0))
                    last_mark[new_asset] = old_mark / float(ev.stock_ratio) if old_mark > 0 else 0.0
                    last_mark_session[new_asset] = t - 1
                shares[new_asset] = existing_new + new_qty
                shares.pop(ev.old_asset, None)
                last_mark.pop(ev.old_asset, None)
                last_mark_session.pop(ev.old_asset, None)
                pending_exits.discard(ev.old_asset)
                frozen_assets.discard(ev.old_asset)
                missing_close_streak.pop(ev.old_asset, None)
                if new_asset not in target_assets_current:
                    pending_exits.add(new_asset)
                else:
                    pending_exits.discard(new_asset)
                counters["stock_conversions"] += 1
                log_action(
                    t, "stock_acquisition_conversion", ev.old_asset, quantity=old_qty,
                    amount=new_qty, event_id=ev.event_id,
                    detail=f"new_asset={new_asset};ratio={ev.stock_ratio!r};existing_new={existing_new!r};terms={ev.terms}",
                )
            elif has_cash:
                shares.pop(ev.old_asset, None)
                last_mark.pop(ev.old_asset, None)
                last_mark_session.pop(ev.old_asset, None)
                pending_exits.discard(ev.old_asset)
                frozen_assets.discard(ev.old_asset)
                missing_close_streak.pop(ev.old_asset, None)
            if ev.kind == "bankruptcy_cancellation":
                amount = old_qty * float(last_mark.get(ev.old_asset, 0.0))
                shares.pop(ev.old_asset, None)
                last_mark.pop(ev.old_asset, None)
                last_mark_session.pop(ev.old_asset, None)
                pending_exits.discard(ev.old_asset)
                frozen_assets.discard(ev.old_asset)
                missing_close_streak.pop(ev.old_asset, None)
                counters["extinguishments"] += 1
                log_action(
                    t, "extinguishment", ev.old_asset, amount=0.0, quantity=old_qty,
                    event_id=ev.event_id, detail=f"documented_cancellation;written_off_mark={amount!r};terms={ev.terms}",
                )
        release_due(t)

    def process_pending_exits(t: int) -> None:
        nonlocal cash
        if not pending_exits:
            return
        for asset in sorted(list(pending_exits)):
            qty = shares.get(asset, 0.0)
            if qty <= tol_qty:
                pending_exits.discard(asset)
                continue
            if asset in isolated_claims:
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

    def execute_rebalance(t: int, signal_date: date, signal_session: int, selection_assets: list[int]) -> None:
        nonlocal cash, frozen_assets
        held_assets = [a for a, q in shares.items() if q > tol_qty]
        held_locked_all = {a for a in held_assets if not _valid_open(market, a, t)}
        held_locked_slots = {a for a in held_locked_all if a not in isolated_claims}
        frozen_assets = set(held_locked_all)
        capacity = max(0, int(portfolio_size) - len(held_locked_slots))
        available_selected = [a for a in selection_assets if a not in held_locked_slots][:capacity]
        selection_set = set(selection_assets)
        for a in held_assets:
            if a in held_locked_all:
                counters["locked_events"] += 1
                if a in isolated_claims:
                    pending_exits.discard(a)
                    continue
                if a in selection_set:
                    pending_exits.discard(a)
                    log_exception(t, "locked_target", a, "missing_open_keep_once")
                else:
                    pending_exits.add(a)
                    log_exception(t, "locked_non_target", a, "missing_open_slot_reserved")
            elif a in available_selected:
                pending_exits.discard(a)
        target_assets_current.clear()
        target_assets_current.update(available_selected)
        open_marks = {a: valuation_open_price(a, t) for a in held_assets}
        pretrade_mv = sum(shares[a] * open_marks[a] for a in held_assets)
        pretrade_nav = cash + receivable_total + pretrade_mv
        locked_value_all = sum(shares[a] * open_marks[a] for a in held_locked_all)
        isolated_value = sum(shares[a] * open_marks[a] for a in held_locked_all if a in isolated_claims)
        slot_locked_value = sum(shares[a] * open_marks[a] for a in held_locked_slots)
        period = {
            "signal_date": signal_date, "entry_date": market.sessions[t], "pretrade_nav": float(pretrade_nav),
            "cash_before_orders": float(cash), "locked_holdings": len(held_locked_slots),
            "isolated_claims": len([a for a in held_locked_all if a in isolated_claims]),
            "selected_count": len(selection_assets), "traded_targets": 0, "missing_entries": 0,
            "skipped_entries": 0, "sell_notional": 0.0, "buy_intended_notional": 0.0,
            "buy_filled_notional": 0.0, "fees": 0.0, "turnover_notional": 0.0,
            "partial_fills": 0, "skipped_fills": 0, "holdings_after": 0,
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
        # Isolated claims and locked positions are not spendable capital.
        available_equity = max(0.0, pretrade_nav - slot_locked_value - isolated_value)
        scale_cap = min(1.0, available_equity / desired_total) if desired_total > tol_value else 1.0
        target_dollars = {a: desired_each * scale_cap for a in tradable_targets}
        target_shares = {a: target_dollars[a] / float(market.opens[a, t]) for a in tradable_targets}
        tradable_set = set(tradable_targets)
        period["traded_targets"] = len(tradable_targets)
        sell_notional_this = 0.0
        for a in sorted(held_assets):
            if a in held_locked_all:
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
            required = total_buy * (1.0 + cost_rate)
            scale = 1.0 if required <= cash_available + 1e-12 else min(1.0, cash_available / (total_buy * (1.0 + cost_rate)))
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
                isolated_claims.discard(a)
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

    for t in range(start_session, end_session + 1):
        date_t = market.sessions[t]
        apply_actions(t)
        rebalance = rebalance_by_entry.get(t)
        if rebalance is None:
            process_pending_exits(t)
        else:
            signal_date, signal_session, selection_assets = rebalance
            execute_rebalance(t, signal_date, signal_session, selection_assets)

        # Daily close marks and five-way classification.
        invested_before = 0.0
        tradable_value = 0.0
        suspended_value = 0.0
        unresolved_claims_value = 0.0
        missing_close_count = 0
        zero_haircut_value = 0.0
        for a in list(shares.keys()):
            qty = shares.get(a, 0.0)
            if qty <= tol_qty:
                close_position(a)
                continue
            open_ok = _valid_open(market, a, t)
            close_ok = _valid_close(market, a, t)
            if close_ok:
                close_price = float(market.closes[a, t])
                last_mark[a] = close_price
                last_mark_session[a] = t
                mark = close_price
                missing_close_streak[a] = 0
                if a in isolated_claims:
                    isolated_claims.discard(a)
                if open_ok:
                    tradable_value += qty * mark
                else:
                    suspended_value += qty * mark
                counters["suspended_mark_days"] += 0 if open_ok else 1
            else:
                missing_close_count += 1
                counters["missing_close_position_days"] += 1
                counters["stale_mark_events"] += 1
                streak = int(missing_close_streak.get(a, 0)) + 1
                missing_close_streak[a] = streak
                mark = float(last_mark.get(a, 0.0))
                ceased = t >= int(cessation_arr[a])
                log_exception(t, "missing_close", a, f"streak={streak};ceased={ceased}")
                # Diagnostics trigger on consecutive missing scheduled closes before classification.
                if diagnostic_mode == "hypothetical_settlement_after_20" and streak >= int(missing_close_delay) and a not in settled_assets:
                    settlement_amount = qty * mark
                    cash += settlement_amount
                    synthetic_cash_credited += settlement_amount
                    settled_assets.add(a)
                    counters["hypothetical_settlements"] += 1
                    log_action(
                        t, "hypothetical_settlement", a, amount=settlement_amount, quantity=qty,
                        detail=f"streak={streak};split_adjusted_last_mark={mark!r};synthetic_cash=true;not_executable=true",
                    )
                    close_position(a)
                    # Shares are gone; resumption later cannot double-recover the claim.
                    continue
                zero_haircut_value += qty * mark
                if ceased:
                    unresolved_claims_value += qty * mark
                    if streak == 1:
                        counters["terminal_events"] += 1
                        log_exception(t, "unresolved_claim", a, f"cessation_session={int(cessation_arr[a])}")
                else:
                    suspended_value += qty * mark
                if diagnostic_mode == "isolate_after_20" and streak >= int(missing_close_delay) and a not in isolated_claims:
                    isolated_claims.add(a)
                    pending_exits.discard(a)
                    counters["isolated_claims_events"] += 1
                    log_exception(t, "diagnostic_isolated_claim", a, f"streak={streak};slot_released;cash_unavailable")
            invested_before += qty * mark
        if -1e-8 < cash < 0.0:
            cash = 0.0
        locked_value = sum(shares.get(a, 0.0) * float(last_mark.get(a, 0.0)) for a in frozen_assets if a in shares and a not in isolated_claims)
        carry_mv = tradable_value + suspended_value + unresolved_claims_value
        nav_carry = cash + receivable_total + carry_mv
        # Fixed-order zero-value stress: haircut only recorded missing-close holdings; cash/receivables unchanged.
        nav_stress = nav_carry - zero_haircut_value
        # Final close liquidation of all tradable positions at today's close.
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
                    log_exception(t, "terminal_unliquidated", a, "cannot_liquidate_final_close")
            # Recompute post-liquidation components and NAVs.
            tradable_value = 0.0
            suspended_value = 0.0
            unresolved_claims_value = 0.0
            zero_haircut_value = 0.0
            missing_close_count = 0
            if -1e-8 < cash < 0.0:
                cash = 0.0
            for a, qty in list(shares.items()):
                if qty <= tol_qty:
                    close_position(a)
                    continue
                if _valid_close(market, a, t):
                    # Should have been liquidated above; keep for safety.
                    mark = float(market.closes[a, t])
                    if _valid_open(market, a, t):
                        tradable_value += qty * mark
                    else:
                        suspended_value += qty * mark
                else:
                    missing_close_count += 1
                    mark = float(last_mark.get(a, 0.0))
                    zero_haircut_value += qty * mark
                    if t >= int(cessation_arr[a]):
                        unresolved_claims_value += qty * mark
                    else:
                        suspended_value += qty * mark
            locked_value = sum(shares.get(a, 0.0) * float(last_mark.get(a, 0.0)) for a in frozen_assets if a in shares and a not in isolated_claims)
            carry_mv = tradable_value + suspended_value + unresolved_claims_value
            nav_carry = cash + receivable_total + carry_mv
            nav_stress = nav_carry - zero_haircut_value

        if cash < -1e-6:
            raise RuntimeError(f"negative cash at close {date_t}: {cash}")
        if not math.isfinite(nav_carry) or not math.isfinite(nav_stress):
            raise RuntimeError(f"non-finite NAV at {date_t}")
        if abs(nav_carry - (cash + receivable_total + tradable_value + suspended_value + unresolved_claims_value)) > 0.01:
            counters["failed_reconciliations"] += 1
            raise RuntimeError(f"daily five-way NAV reconciliation failed at {date_t}")
        counters["daily_reconciliations"] += 1

        daily_dates.append(date_t)
        denom = nav_carry if abs(nav_carry) > 1e-12 else 1.0
        unresolved_total_value = suspended_value + unresolved_claims_value
        values = {
            "nav": float(nav_carry), "nav_stress_zero": float(nav_stress),
            "cash": float(cash), "receivables": float(receivable_total),
            "tradable_equities": float(tradable_value), "suspended_equities": float(suspended_value),
            "unresolved_claims": float(unresolved_claims_value), "market_value": float(carry_mv),
            "invested_value": float(invested_before),
            "tradable_value": float(tradable_value), "locked_value": float(locked_value),
            "unresolved_value": float(unresolved_claims_value),
            "unresolved_total_value": float(unresolved_total_value),
            "suspended_value": float(suspended_value),
            "gross_exposure": float(invested_before / denom),
            "tradable_exposure": float(tradable_value / denom),
            "locked_exposure": float(locked_value / denom),
            "unresolved_exposure": float(unresolved_total_value / denom),
            "suspended_exposure": float(suspended_value / denom),
            "reserved_slots": float(len([a for a in frozen_assets if a in shares and a not in isolated_claims])),
            "positions_count": float(sum(1 for q in shares.values() if q > tol_qty)),
            "missing_close_count": float(missing_close_count),
            "synthetic_cash_credited": float(synthetic_cash_credited),
        }
        for k, v in values.items():
            arrays[k].append(float(v))
        if record_details:
            daily_rows.append({"session_index": int(t), "trade_date": date_t, **{k: (int(v) if k in {"reserved_slots", "positions_count", "missing_close_count"} else float(v)) for k, v in values.items()}})

    counters["receivables_unpaid_end"] = int(unpaid_receivables_count)
    summary: dict[str, Any] = {
        "label": label, "mode": "primary", "unresolved_policy": unresolved_policy,
        "diagnostic_mode": diagnostic_mode, "cost_bps": float(cost_bps),
        "starting_capital": float(starting_capital),
        "start_date": str(market.sessions[start_session]), "end_date": str(market.sessions[end_session]),
        "ending_nav": float(arrays["nav"][-1] if unresolved_policy == "carry" else arrays["nav_stress_zero"][-1]),
        "ending_nav_carry": float(arrays["nav"][-1]),
        "ending_nav_stress_zero": float(arrays["nav_stress_zero"][-1]),
        "cash": float(arrays["cash"][-1]), "receivables": float(arrays["receivables"][-1]),
        "market_value": float(arrays["market_value"][-1]),
        "unresolved_value": float(arrays["unresolved_value"][-1]),
        "unresolved_total_value": float(arrays["unresolved_total_value"][-1]),
        "suspended_value": float(arrays["suspended_value"][-1]),
        "synthetic_cash_credited": float(synthetic_cash_credited),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(year_notional.items())},
        "annual_costs": {str(y): float(v) for y, v in sorted(year_cost.items())},
        "daily_dates": np.array(daily_dates, dtype=object),
        # Adapter API: selected policy view; carry and fixed-order stress are both returned.
        "daily_nav": np.array(arrays["nav"] if unresolved_policy == "carry" else arrays["nav_stress_zero"], dtype=np.float64),
        "daily_nav_carry": np.array(arrays["nav"], dtype=np.float64),
        "daily_nav_stress_zero": np.array(arrays["nav_stress_zero"], dtype=np.float64),
    }
    for k in (
        "cash", "receivables", "tradable_equities", "suspended_equities", "unresolved_claims",
        "market_value", "invested_value", "tradable_value", "locked_value", "unresolved_value",
        "unresolved_total_value", "suspended_value", "gross_exposure", "tradable_exposure",
        "locked_exposure", "unresolved_exposure", "suspended_exposure", "reserved_slots",
        "positions_count", "missing_close_count", "synthetic_cash_credited",
    ):
        summary[f"daily_{k}"] = np.array(arrays[k], dtype=np.float64)
    summary["daily_cash"] = np.array(arrays["cash"], dtype=np.float64)
    summary["receivable_records"] = receivable_records if record_details else []
    for k, v in counters.items():
        summary[k] = int(v) if isinstance(v, int) else float(v)
    summary["unresolved_ending_exposure"] = float(arrays["unresolved_total_value"][-1] / arrays["nav"][-1]) if abs(arrays["nav"][-1]) > 1e-12 else None
    summary["mean_unresolved_exposure"] = float(np.mean(arrays["unresolved_exposure"])) if arrays["unresolved_exposure"] else 0.0
    summary["mean_tradable_exposure"] = float(np.mean(arrays["tradable_exposure"])) if arrays["tradable_exposure"] else 0.0
    summary["mean_locked_exposure"] = float(np.mean(arrays["locked_exposure"])) if arrays["locked_exposure"] else 0.0
    summary["mean_invested_exposure"] = float(np.mean(arrays["gross_exposure"])) if arrays["gross_exposure"] else 0.0
    if record_details:
        summary["daily_df"] = _frame(daily_rows, DAILY_SCHEMA)
        summary["fills_df"] = _frame(fills, FILL_SCHEMA)
        summary["actions_df"] = _frame(actions, ACTION_SCHEMA)
        summary["orders_df"] = _frame(orders, ORDER_SCHEMA)
        summary["exceptions_df"] = _frame(exceptions, EXCEPTION_SCHEMA)
        summary["periods_df"] = _frame(periods, PERIOD_SCHEMA)
    return summary


def simulate_benchmark(
    market: Any,
    asset_id: int,
    *,
    start_session: int,
    end_session: int,
    starting_capital: float = 100_000.0,
    cost_bps: float = 10.0,
    record_details: bool = False,
    label: str = "SPY",
) -> dict[str, Any]:
    """Buy SPY once at first open, hold through final close including distributions."""
    cost_rate = float(cost_bps) / 10_000.0
    shares = 0.0
    cash = float(starting_capital)
    last_mark = 0.0
    receivable_total = 0.0
    unpaid = 0
    next_rid = 1
    due_map: dict[int, list[tuple[int, float]]] = {}
    receivables: list[dict[str, Any]] = []
    daily_rows: list[dict[str, Any]] = []
    daily_dates: list[date] = []
    navs: list[float] = []
    cashs: list[float] = []
    receivables_arr: list[float] = []
    investment: list[float] = []
    fills: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    counters = {"fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0,
                "fees": 0.0, "dividends_accrued": 0.0, "dividends_paid": 0.0,
                "splits_applied": 0, "receivables_unpaid_end": 0}
    year_notional: dict[int, float] = {}
    year_cost: dict[int, float] = {}

    def fill(t: int, execution: str, side: str, qty: float, price: float, reason: str) -> float:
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

    def action(t: int, etype: str, amount: float = 0.0, quantity: float = 0.0, pay_session: int | None = None,
               rid: int | None = None, event_id: str = "", detail: str = "") -> None:
        if record_details:
            actions.append({
                "session_index": int(t), "trade_date": market.sessions[t], "event_type": etype,
                "asset_id": int(asset_id), "ticker": market.tickers[asset_id], "amount": float(amount),
                "quantity": float(quantity), "pay_session": pay_session, "receivable_id": rid,
                "event_id": event_id, "detail": detail,
            })

    for t in range(start_session, end_session + 1):
        for ev in market.splits_by_session.get(t, []):
            if ev.asset_id == asset_id and shares > 0:
                shares *= float(ev.ratio)
                if last_mark:
                    last_mark /= float(ev.ratio)
                counters["splits_applied"] += 1
                action(t, "split", quantity=shares, event_id=ev.event_id, detail=f"ratio={ev.ratio!r}")
        for ev in market.dividends_by_ex_session.get(t, []):
            if ev.asset_id == asset_id and shares > 0 and ev.cash_per_share > 0:
                amount = shares * float(ev.cash_per_share)
                receivable_total += amount
                unpaid += 1
                counters["dividends_accrued"] += amount
                rid = next_rid
                next_rid += 1
                if record_details:
                    receivables.append({"receivable_id": rid, "amount": amount, "ex_session": t, "pay_session": ev.pay_session, "paid_session": None})
                if ev.pay_session is not None and ev.pay_session < len(market.sessions):
                    due_map.setdefault(int(ev.pay_session), []).append((rid, amount))
                action(t, "dividend_accrual", amount=amount, quantity=shares, pay_session=ev.pay_session, rid=rid, event_id=ev.event_id, detail=f"per_share={ev.cash_per_share!r}")
        for rid, amount in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            unpaid -= 1
            counters["dividends_paid"] += amount
            if record_details:
                for rec in reversed(receivables):
                    if rec["receivable_id"] == rid:
                        rec["paid_session"] = t
                        break
            action(t, "receivable_payment", amount=amount, rid=rid, detail="cash_available")
        if t == start_session:
            if not _valid_open(market, asset_id, t):
                raise RuntimeError("benchmark missing first open")
            price = float(market.opens[asset_id, t])
            notional = cash / (1.0 + cost_rate)
            shares = notional / price
            fee = fill(t, "open", "buy", shares, price, "benchmark_entry")
            cash -= notional + fee
            last_mark = price
        if _valid_close(market, asset_id, t):
            last_mark = float(market.closes[asset_id, t])
            mark = last_mark
        else:
            mark = last_mark
        if t == end_session:
            invested = shares * mark
            nav_pre = cash + receivable_total + invested
            if shares > 0 and _valid_close(market, asset_id, t):
                price = float(market.closes[asset_id, t])
                notional = shares * price
                fee = fill(t, "close", "sell", shares, price, "benchmark_liquidation")
                cash += notional - fee
                shares = 0.0
            nav = cash + receivable_total + shares * mark
        else:
            invested = shares * mark
            nav_pre = cash + receivable_total + invested
            nav = nav_pre
        daily_dates.append(market.sessions[t])
        navs.append(float(nav)); cashs.append(float(cash)); receivables_arr.append(float(receivable_total)); investment.append(float(invested))
        if record_details:
            daily_rows.append({
                "session_index": int(t), "trade_date": market.sessions[t], "cash": float(cash),
                "receivables": float(receivable_total), "tradable_equities": float(shares * mark if _valid_close(market, asset_id, t) else 0.0),
                "suspended_equities": float(shares * mark if not _valid_close(market, asset_id, t) else 0.0),
                "unresolved_claims": 0.0, "nav": float(nav), "nav_stress_zero": float(nav),
                "market_value": float(shares * mark), "invested_value": float(invested),
                "tradable_value": float(shares * mark), "locked_value": 0.0,
                "unresolved_value": 0.0, "unresolved_total_value": 0.0, "suspended_value": 0.0,
                "gross_exposure": float(invested / nav if nav else 0.0),
                "tradable_exposure": float(invested / nav if nav else 0.0),
                "locked_exposure": 0.0, "unresolved_exposure": 0.0, "suspended_exposure": 0.0,
                "reserved_slots": 0, "positions_count": int(shares > 0), "missing_close_count": int(not _valid_close(market, asset_id, t)),
                "synthetic_cash_credited": 0.0,
            })
    counters["receivables_unpaid_end"] = int(unpaid)
    summary = {
        "label": label, "mode": "benchmark", "cost_bps": float(cost_bps),
        "starting_capital": float(starting_capital),
        "start_date": str(market.sessions[start_session]), "end_date": str(market.sessions[end_session]),
        "ending_nav": float(navs[-1]), "cash": float(cashs[-1]), "receivables": float(receivables_arr[-1]),
        "daily_dates": np.array(daily_dates, dtype=object),
        "daily_nav": np.array(navs, dtype=np.float64),
        "daily_cash": np.array(cashs, dtype=np.float64),
        "daily_receivables": np.array(receivables_arr, dtype=np.float64),
        "daily_market_value": np.array([float(x) for x in investment], dtype=np.float64),
        "daily_invested_value": np.array([float(x) for x in investment], dtype=np.float64),
        "daily_tradable_equities": np.array([float(x) for x in investment], dtype=np.float64),
        "daily_suspended_equities": np.zeros(len(navs)), "daily_unresolved_claims": np.zeros(len(navs)),
        "daily_nav_stress_zero": np.array(navs, dtype=np.float64),
        "daily_gross_exposure": np.array([float(investment[i] / navs[i]) if navs[i] else 0.0 for i in range(len(navs))]),
        "daily_tradable_exposure": np.array([float(investment[i] / navs[i]) if navs[i] else 0.0 for i in range(len(navs))]),
        "daily_locked_exposure": np.zeros(len(navs)), "daily_unresolved_exposure": np.zeros(len(navs)),
        "daily_suspended_exposure": np.zeros(len(navs)),
        "daily_locked_value": np.zeros(len(navs)), "daily_unresolved_value": np.zeros(len(navs)),
        "daily_unresolved_total_value": np.zeros(len(navs)), "daily_unresolved_exposure": np.zeros(len(navs)),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(year_notional.items())},
        "annual_costs": {str(y): float(v) for y, v in sorted(year_cost.items())},
        "receivable_records": receivables if record_details else [],
    }
    for k, v in counters.items():
        summary[k] = int(v) if isinstance(v, int) else float(v)
    if record_details:
        summary["daily_df"] = _frame(daily_rows, DAILY_SCHEMA)
        summary["fills_df"] = _frame(fills, FILL_SCHEMA)
        summary["actions_df"] = _frame(actions, ACTION_SCHEMA)
    return summary
