"""Independent raw ETF loader, signal builders, account engine and metrics.

This module intentionally does not call the AS06/base08_20 accounting engines.
It implements the frozen timing and accounting rules directly from raw daily
bars, split records and cash distributions for independent verification.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from datetime import date
import math
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import file_hash, resolve_path


def _valid_price(x: float) -> bool:
    return bool(np.isfinite(float(x)) and float(x) > 0.0)


def _parse_date(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v
    s = str(v)[:10]
    try:
        return date.fromisoformat(s)
    except Exception:
        return None


def _session_on_or_after(sessions: list[date], d: date) -> int | None:
    i = bisect_left(sessions, d)
    return i if i < len(sessions) else None


def load_raw_etf(config: Mapping[str, Any]) -> dict[str, Any]:
    """Load raw ETF bars, splits and distributions without using AS06 loader."""
    etf_cfg = config["etf"]
    sectors = list(etf_cfg["sectors"])
    benchmark = str(etf_cfg["benchmark"])
    tickers = sectors + [benchmark]
    warmup = date.fromisoformat(config["dates"]["warmup_start"])
    end = date.fromisoformat(config["dates"]["end"])
    paths = config["paths"]
    bar_dir = resolve_path(paths["bar_dir"])
    bar_files = sorted(bar_dir.glob("year=*/data.parquet"))
    bars = (
        pl.scan_parquet([str(p) for p in bar_files], hive_partitioning=True)
        .filter(pl.col("ticker").is_in(tickers))
        .select("ticker", "ts", "open", "high", "low", "close", "volume")
        .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("trade_date"))
        .collect()
        .filter((pl.col("trade_date") >= warmup) & (pl.col("trade_date") <= end))
        .sort(["ticker", "trade_date"])
    )
    duplicate_ticker_date = int(bars.height - bars.select(["ticker", "trade_date"]).unique().height)
    sessions = sorted(bars.filter(pl.col("ticker") == benchmark)["trade_date"].unique().to_list())
    T = len(sessions)
    s_idx = {d: i for i, d in enumerate(sessions)}
    A = len(tickers)
    opens = np.full((A, T), np.nan, dtype=np.float64)
    closes = np.full((A, T), np.nan, dtype=np.float64)
    highs = np.full((A, T), np.nan, dtype=np.float64)
    lows = np.full((A, T), np.nan, dtype=np.float64)
    volumes = np.full((A, T), np.nan, dtype=np.float64)
    for i, tk in enumerate(tickers):
        sub = bars.filter(pl.col("ticker") == tk)
        for r in sub.iter_rows(named=True):
            j = s_idx.get(r["trade_date"])
            if j is None:
                continue
            opens[i, j] = float(r["open"]) if r["open"] is not None else np.nan
            closes[i, j] = float(r["close"]) if r["close"] is not None else np.nan
            highs[i, j] = float(r["high"]) if r["high"] is not None else np.nan
            lows[i, j] = float(r["low"]) if r["low"] is not None else np.nan
            volumes[i, j] = float(r["volume"]) if r["volume"] is not None else np.nan
    missing_close = {tk: int(np.sum(~np.isfinite(closes[i]))) for i, tk in enumerate(tickers)}
    missing_open = {tk: int(np.sum(~np.isfinite(opens[i]))) for i, tk in enumerate(tickers)}
    invalid_ohlc = 0
    for i in range(A):
        for j in range(T):
            o, h, l, c, v = opens[i, j], highs[i, j], lows[i, j], closes[i, j], volumes[i, j]
            if not all(np.isfinite(x) for x in (o, h, l, c, v)) or o <= 0 or h <= 0 or l <= 0 or c <= 0 or v < 0:
                invalid_ohlc += 1
            elif h < max(o, c) - 1e-8 or l > min(o, c) + 1e-8:
                invalid_ohlc += 1
    calendar_gaps = [
        {"from": str(a), "to": str(b), "calendar_days": (b - a).days}
        for a, b in zip(sessions, sessions[1:]) if (b - a).days > 4
    ]

    splits_df = (
        pl.read_parquet(resolve_path(paths["splits"]))
        .filter(pl.col("ticker").is_in(tickers))
        .with_columns(pl.col("execution_date").str.slice(0, 10).str.to_date().alias("ex_date"))
        .filter((pl.col("ex_date") >= warmup) & (pl.col("ex_date") <= end))
        .sort(["ticker", "ex_date"])
    )
    split_events = []
    splits_by_session: dict[int, list[tuple[int, float]]] = defaultdict(list)
    split_ratio_by_asset_session: dict[tuple[int, int], float] = {}
    for r in splits_df.iter_rows(named=True):
        d = r["ex_date"]
        si = s_idx.get(d)
        if si is None:
            si = _session_on_or_after(sessions, d)
        if si is None:
            continue
        i = tickers.index(str(r["ticker"]))
        ratio = float(r["ratio"])
        ev = {"ticker": str(r["ticker"]), "execution_date": str(d), "session_index": int(si), "ratio": ratio}
        split_events.append(ev)
        splits_by_session[int(si)].append((i, ratio))
        split_ratio_by_asset_session[(i, int(si))] = ratio

    div_df = (
        pl.read_parquet(resolve_path(paths["dividends"]))
        .filter(pl.col("ticker").is_in(tickers))
        .with_columns(
            pl.col("ex_dividend_date").str.slice(0, 10).str.to_date().alias("ex_date"),
            pl.when(pl.col("pay_date").is_not_null())
            .then(pl.col("pay_date").str.slice(0, 10).str.to_date())
            .otherwise(None).alias("pay_dt"),
        )
        .filter((pl.col("ex_date") >= warmup) & (pl.col("ex_date") <= end))
        .sort(["ticker", "ex_date", "id"])
    )
    div_ids = div_df["id"].to_list() if div_df.height else []
    duplicate_div_id_rows = int(len(div_ids) - len(set(div_ids)))
    div_type_counts = {str(k): int(v) for k, v in div_df.group_by("dividend_type").len().iter_rows()} if div_df.height else {}
    duplicates = []
    if div_df.height:
        for (tk, ex), grp in div_df.group_by(["ticker", "ex_date"]):
            if grp.height > 1:
                duplicates.append({"ticker": tk, "ex_date": str(ex), "rows": int(grp.height)})
    dividends_by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    divide_total_by_session: dict[tuple[int, int], float] = defaultdict(float)
    dividend_records = []
    for r in div_df.iter_rows(named=True):
        i = tickers.index(str(r["ticker"]))
        ex_d = r["ex_date"]
        ex_i = s_idx.get(ex_d)
        if ex_i is None:
            ex_i = _session_on_or_after(sessions, ex_d)
        if ex_i is None:
            continue
        amount = float(r["cash_amount"])
        if not np.isfinite(amount) or amount <= 0:
            continue
        pay_dt = r.get("pay_dt")
        pay_i = None
        if pay_dt is not None:
            pay_i = s_idx.get(pay_dt)
            if pay_i is None:
                pay_i = _session_on_or_after(sessions, pay_dt)
            if pay_i is not None and (pay_i >= T or pay_dt > end):
                pay_i = None
        ev = {
            "asset_idx": int(i), "ticker": str(r["ticker"]), "ex_date": str(ex_d),
            "ex_session": int(ex_i), "pay_date": str(pay_dt) if pay_dt else None,
            "pay_session": int(pay_i) if pay_i is not None else None,
            "cash_amount": amount, "dividend_type": str(r["dividend_type"]),
        }
        dividend_records.append(ev)
        dividends_by_session[int(ex_i)].append(ev)
        divide_total_by_session[(i, int(ex_i))] += amount

    # Independent causal split-consistent total-return index.
    tr_index = np.full((A, T), np.nan, dtype=np.float64)
    if T:
        tr_index[:, 0] = 100.0
        for i in range(A):
            for j in range(1, T):
                c0, c1 = closes[i, j - 1], closes[i, j]
                if not (_valid_price(c0) and _valid_price(c1)) or not np.isfinite(tr_index[i, j - 1]):
                    tr_index[i, j] = np.nan
                    continue
                factor = split_ratio_by_asset_session.get((i, j), 1.0)
                div = divide_total_by_session.get((i, j), 0.0)
                tr_index[i, j] = tr_index[i, j - 1] * (factor * (c1 + div) / c0)

    blockers = []
    if duplicate_ticker_date:
        blockers.append(f"duplicate ticker/date rows: {duplicate_ticker_date}")
    if any(v > 0 for v in missing_close.values()) or any(v > 0 for v in missing_open.values()):
        blockers.append(f"missing ETF bars: closes={missing_close}, opens={missing_open}")
    if invalid_ohlc:
        blockers.append(f"invalid ETF OHLCV rows: {invalid_ohlc}")
    if calendar_gaps:
        blockers.append(f"ETF calendar gaps >4 days: {calendar_gaps}")
    if duplicate_div_id_rows or duplicates:
        blockers.append("duplicate ETF dividend records")
    if any(k != "CD" for k in div_type_counts):
        blockers.append(f"unexpected ETF distribution types: {div_type_counts}")
    if not dividend_records:
        blockers.append("empty ETF distribution feed")

    return {
        "sectors": sectors, "benchmark": benchmark, "tickers": tickers, "A": A, "T": T,
        "sessions": sessions, "s_idx": s_idx, "opens": opens, "closes": closes,
        "highs": highs, "lows": lows, "volumes": volumes,
        "splits_by_session": dict(splits_by_session), "split_events": split_events,
        "dividends_by_session": dict(dividends_by_session), "dividend_records": dividend_records,
        "tr_index": tr_index,
        "validation": {
            "bar_files": [str(p) for p in bar_files],
            "bar_rows": int(bars.height), "duplicate_ticker_date_rows": duplicate_ticker_date,
            "missing_close_by_ticker": missing_close, "missing_open_by_ticker": missing_open,
            "invalid_ohlc_rows": invalid_ohlc, "calendar_gaps_gt_4_days": calendar_gaps,
            "split_events": split_events, "dividend_rows": int(div_df.height),
            "dividend_type_counts": div_type_counts, "duplicate_dividend_id_rows": duplicate_div_id_rows,
            "duplicate_ticker_ex_date_groups": duplicates,
            "blockers": blockers, "passed": not blockers,
            "first_session": str(sessions[0]) if sessions else None,
            "last_session": str(sessions[-1]) if sessions else None,
        },
    }


def month_end_sessions(sessions: list[date], start_ym: str, end: date) -> list[date]:
    by_month: dict[str, date] = {}
    for d in sessions:
        if d > end:
            break
        if d.year == end.year and d.month == end.month and end.day <= 28:
            continue
        by_month[f"{d.year:04d}-{d.month:02d}"] = d
    return [by_month[m] for m in sorted(by_month) if m >= start_ym]


def compute_as19_close_state(closes: np.ndarray, enter_lookback: int = 126, exit_lookback: int = 63,
                              *, require_full_history: bool = False) -> np.ndarray:
    """Daily channel state on raw split-consistent closes; excluded t from windows."""
    closes = np.asarray(closes, dtype=np.float64)
    state = np.zeros(len(closes), dtype=np.int8)
    for t in range(1, len(closes)):
        c = closes[t]
        enter = False
        exit_ = False
        if np.isfinite(c) and t >= enter_lookback:
            win = closes[t - enter_lookback : t]
            if np.isfinite(win).all():
                enter = bool(c > float(np.max(win)))
        if np.isfinite(c) and t >= exit_lookback:
            win = closes[t - exit_lookback : t]
            if np.isfinite(win).all():
                exit_ = bool(c < float(np.min(win)))
        if enter:
            state[t] = 1
        elif exit_:
            state[t] = 0
        else:
            state[t] = state[t - 1] if not require_full_history else 0
    return state


def build_as17_signals(raw: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    """Recompute AS17 month-end total-return rankings and schedules from raw data."""
    sessions = raw["sessions"]
    s_idx = raw["s_idx"]
    tr = np.asarray(raw["tr_index"], dtype=np.float64)
    tickers = raw["tickers"]
    sectors = list(raw["sectors"])
    end = date.fromisoformat(config["dates"]["end"])
    all_signals = month_end_sessions(sessions, "2020-11", end)
    signals = [d for d in all_signals if d >= date(2020, 12, 31)]

    def ranking_at(d: date, lookback: int) -> list[str]:
        si = s_idx.get(d)
        if si is None or si - lookback < 0:
            return []
        scores = {}
        for tk in sectors:
            i = tickers.index(tk)
            a, b = tr[i, si], tr[i, si - lookback]
            scores[tk] = float(a / b - 1.0) if np.isfinite(a) and np.isfinite(b) and b > 0 else float("nan")
        return sorted(sectors, key=lambda tk: (-(scores[tk] if np.isfinite(scores[tk]) else -1e99), tk))

    prev_top = ranking_at(all_signals[0], 63)[:3] if all_signals else []
    primary, persistent, count_matched, rot126 = {}, {}, {}, {}
    meta = []
    for d in signals:
        rank63 = ranking_at(d, 63)
        top3 = rank63[:3]
        entrants = [t for t in top3 if t not in set(prev_top)]
        n = len(entrants)
        primary[d] = [(tickers.index(t), 1.0 / 3.0) for t in entrants]
        persistent[d] = [(tickers.index(t), 1.0 / 3.0) for t in top3]
        count_matched[d] = [(tickers.index(t), 1.0 / 3.0) for t in rank63[:n]]
        rank126 = ranking_at(d, 126)
        rot126[d] = [(tickers.index(t), 1.0 / 3.0) for t in rank126[:3]]
        continuing = [t for t in top3 if t in set(prev_top)]
        meta.append({
            "signal_date": str(d), "ranking_63": rank63, "ranking_126": rank126,
            "top3": top3, "continuing": continuing, "entrants": entrants,
            "entry_count": n, "continuing_count": len(continuing),
            "primary_cash_fraction": max(0.0, 1.0 - n / 3.0),
        })
        prev_top = top3
    equal = {d: [(tickers.index(t), 1.0 / 11.0) for t in sectors] for d in signals}
    return {
        "signals": signals, "has_ranking": {d: bool(ranking_at(d, 63)) for d in signals},
        "primary": primary, "persistent": persistent, "count_matched": count_matched,
        "rotation_126": rot126, "equal_sectors": equal, "meta": meta,
        "zero_entrant_months": sum(1 for m in meta if m["entry_count"] == 0),
    }


def schedule_from_monthly_state(signals: list[date], states: list[int], spy_index: int) -> dict[date, list[tuple[int, float]]]:
    sched: dict[date, list[tuple[int, float]]] = {}
    prev = 0
    for d, st in zip(signals, states):
        st = int(st)
        if st != prev:
            sched[d] = [(spy_index, 1.0)] if st == 1 else []
        prev = st
    return sched


def schedule_from_opening_targets(sessions: list[date], start_idx: int, end_idx: int,
                                  target_states: np.ndarray, asset_idx: int) -> dict[date, list[tuple[int, float]]]:
    """Map a per-funded-session opening target state to close-date signals.

    target_states[j] is the target held after the open of funded session j
    (session index start_idx + j). A change from session j-1 to j is signalled
    at the prior session close j-1 and executed at open j. The first session is
    signalled at the preceding session close (or omitted if target is cash).
    """
    target = np.asarray(target_states, dtype=int)
    n = end_idx - start_idx + 1
    if len(target) != n:
        raise ValueError(f"opening target length {len(target)} != funded sessions {n}")
    sched: dict[date, list[tuple[int, float]]] = {}
    if target[0] == 1:
        sched[sessions[start_idx - 1]] = [(asset_idx, 1.0)]
    elif target[0] not in (0, 1):
        raise ValueError("target states must be 0 or 1")
    for j in range(1, n):
        if target[j] != target[j - 1]:
            if target[j] not in (0, 1):
                raise ValueError("target states must be 0 or 1")
            sched[sessions[start_idx + j - 1]] = [(asset_idx, 1.0)] if target[j] == 1 else []
    return sched


def simulate_etf_schedule(
    raw: Mapping[str, Any],
    schedule: Mapping[date, list[tuple[int, float]]],
    *,
    cost_bps: float,
    starting_capital: float,
    start_date: date,
    end_date: date,
    delay_rebalance_sessions: int = 0,
    record_details: bool = True,
) -> dict[str, Any]:
    """Independent ETF cash account simulation matching frozen timing rules.

    Open fills use signal-date close locked target shares, sells before buys,
    pro-rata buy scaling after fees, zero cash interest, dividend receivables paid
    on pay session, splits before open and final-close liquidation.
    """
    sessions = raw["sessions"]
    s_idx = raw["s_idx"]
    opens = raw["opens"]
    closes = raw["closes"]
    A = int(raw["A"])
    start = s_idx[start_date]
    end = s_idx[end_date]
    cost_rate = float(cost_bps) / 10000.0
    tol_qty = 1e-12

    shares: dict[int, float] = {}
    last_mark: dict[int, float] = {}
    cash = float(starting_capital)
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float, int]]] = defaultdict(list)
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
        "splits_applied": 0, "missing_open_events": 0, "partial_scales": 0,
    }
    annual_notional: dict[int, float] = defaultdict(float)
    fills: list[dict[str, Any]] = []
    ledger_events: list[dict[str, Any]] = []
    daily_dates: list[date] = []
    daily_nav: list[float] = []
    daily_cash: list[float] = []
    daily_recv: list[float] = []
    daily_eq: list[float] = []
    daily_pos: list[float] = []
    daily_holdings: list[dict[int, float]] = []

    def log_fill(t: int, a: int, side: str, qty: float, px: float, reason: str) -> None:
        nonlocal cash
        notional = qty * px
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        annual_notional[sessions[t].year] += notional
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
                "session_index": int(t), "trade_date": sessions[t], "asset_id": int(a),
                "ticker": raw["tickers"][a], "side": side, "quantity": float(qty),
                "price": float(px), "notional": float(notional), "fee": float(fee),
                "cost_bps": float(cost_bps), "reason": reason,
            })
            ledger_events.append({
                "session_index": int(t), "event": "trade", "side": side, "asset_id": int(a),
                "quantity": float(qty), "price": float(px), "notional": float(notional),
                "fee": float(fee), "cash_delta": float(-(notional + fee) if side == "buy" else notional - fee),
            })

    def add_receivable(t: int, a: int, amount: float, pay_session: int | None) -> None:
        nonlocal next_rid, receivable_total, cash
        rid = next_rid
        next_rid += 1
        receivable_total += amount
        counters["dividends_accrued"] += amount
        if record_details:
            ledger_events.append({"session_index": int(t), "event": "dividend_accrual", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
        if pay_session is not None and pay_session <= t:
            cash += amount
            receivable_total -= amount
            counters["dividends_paid"] += amount
            if record_details:
                ledger_events.append({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})
        elif pay_session is not None and pay_session <= end:
            due_map[int(pay_session)].append((rid, amount, a))

    def release_due(t: int) -> None:
        nonlocal cash, receivable_total
        for rid, amount, a in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            counters["dividends_paid"] += amount
            if record_details:
                ledger_events.append({"session_index": int(t), "event": "dividend_payment", "asset_id": int(a), "amount": float(amount), "receivable_id": rid})

    # initial signal before start
    for si, entry in sorted(signal_to_entry.items()):
        if si < start and entry >= start:
            sd = sessions[si]
            pending_targets = {}
            for a, w in schedule.get(sd, []):
                px = float(closes[int(a), si])
                if _valid_price(px):
                    pending_targets[int(a)] = starting_capital * float(w) / px
            break

    splits_by_session = raw["splits_by_session"]
    div_by_session = raw["dividends_by_session"]
    for t in range(start, end + 1):
        release_due(t)
        for a, ratio in splits_by_session.get(t, []):
            if a in shares and shares[a] > tol_qty:
                shares[a] *= ratio
                if a in last_mark:
                    last_mark[a] /= ratio
                counters["splits_applied"] += 1
                if record_details:
                    ledger_events.append({"session_index": int(t), "event": "split", "asset_id": int(a), "ratio": float(ratio)})
            if a in pending_targets:
                pending_targets[a] *= ratio
        for ev in div_by_session.get(t, []):
            a = int(ev["asset_idx"])
            qty = shares.get(a, 0.0)
            if qty > tol_qty:
                add_receivable(t, a, qty * float(ev["cash_amount"]), ev.get("pay_session"))
        if t in entry_signal:
            sd = sessions[entry_signal[t]]
            target = dict(pending_targets)
            for a in sorted(list(shares.keys())):
                qty = shares.get(a, 0.0)
                tgt = target.get(a, 0.0)
                if qty > tgt + tol_qty:
                    if _valid_price(float(opens[a, t])):
                        log_fill(t, a, "sell", qty - tgt, float(opens[a, t]), "rebalance")
                    else:
                        counters["missing_open_events"] += 1
            desired = {}
            for a, tgt in target.items():
                cur = shares.get(a, 0.0)
                need = tgt - cur
                if need > tol_qty and _valid_price(float(opens[a, t])):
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
            _ = sd
        if record_details:
            daily_holdings.append({int(k): float(v) for k, v in shares.items() if v > tol_qty})
        equity = 0.0
        for a in list(shares.keys()):
            q = shares.get(a, 0.0)
            if q <= tol_qty:
                shares.pop(a, None)
                continue
            c = float(closes[a, t])
            if _valid_price(c):
                last_mark[a] = c
                mark = c
            else:
                mark = float(last_mark.get(a, 0.0))
            equity += q * mark
        if t == end:
            for a in sorted(list(shares.keys())):
                q = shares.get(a, 0.0)
                if q > tol_qty and _valid_price(float(closes[a, t])):
                    log_fill(t, a, "sell", q, float(closes[a, t]), "final_liquidation")
            equity = 0.0
        if -1e-7 < cash < 0:
            cash = 0.0
        nav = cash + receivable_total + equity
        daily_dates.append(sessions[t])
        daily_nav.append(float(nav))
        daily_cash.append(float(cash))
        daily_recv.append(float(receivable_total))
        daily_eq.append(float(equity))
        daily_pos.append(float(sum(1 for q in shares.values() if q > tol_qty)))
        if t in signal_to_entry:
            sd = sessions[t]
            pending_targets = {}
            for a, w in schedule.get(sd, []):
                px = float(closes[int(a), t])
                if _valid_price(px):
                    pending_targets[int(a)] = nav * float(w) / px
    return {
        "cost_bps": float(cost_bps), "start_date": sessions[start], "end_date": sessions[end],
        "starting_capital": float(starting_capital),
        "daily_dates": daily_dates, "daily_nav": np.asarray(daily_nav, dtype=np.float64),
        "daily_cash": np.asarray(daily_cash, dtype=np.float64),
        "daily_receivables": np.asarray(daily_recv, dtype=np.float64),
        "daily_equity": np.asarray(daily_eq, dtype=np.float64),
        "daily_positions": np.asarray(daily_pos, dtype=np.float64),
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(annual_notional.items())},
        "total_fees": float(counters["fees"]),
        "dividends_accrued": float(counters["dividends_accrued"]),
        "dividends_paid": float(counters["dividends_paid"]),
        "terminal_receivables": float(receivable_total),
        "ending_cash": float(cash),
        "ending_nav": float(daily_nav[-1]),
        "fills": int(counters["fills"]), "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "splits_applied": int(counters["splits_applied"]),
        "missing_open_events": int(counters["missing_open_events"]),
        "partial_scales": int(counters["partial_scales"]),
        "fills_df": pl.DataFrame(fills) if (record_details and fills) else pl.DataFrame(),
        "daily_holdings": daily_holdings if record_details else [],
        "ledger_events": ledger_events if record_details else [],
    }


def simulate_spy_single(raw: Mapping[str, Any], *, cost_bps: float, starting_capital: float,
                        start_date: date, end_date: date, record_details: bool = True) -> dict[str, Any]:
    """Single SPY purchase at first open, hold to final close, cash dividends not reinvested."""
    sessions = raw["sessions"]
    s_idx = raw["s_idx"]
    opens = raw["opens"]
    closes = raw["closes"]
    spy_i = raw["tickers"].index(raw["benchmark"])
    start = s_idx[start_date]
    end = s_idx[end_date]
    cost_rate = float(cost_bps) / 10000.0
    px0 = float(opens[spy_i, start])
    if not _valid_price(px0):
        raise ValueError("missing initial SPY open")
    notional0 = starting_capital / (1.0 + cost_rate)
    qty = notional0 / px0
    fee0 = notional0 * cost_rate
    cash = float(starting_capital) - notional0 - fee0
    shares_out = qty
    buy_notional = notional0
    sell_notional = 0.0
    total_fees = fee0
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float]]] = defaultdict(list)
    fills = []
    ledger = []
    if record_details:
        fills.append({"session_index": int(start), "trade_date": sessions[start], "asset_id": int(spy_i),
                      "ticker": raw["benchmark"], "side": "buy", "quantity": float(qty),
                      "price": float(px0), "notional": float(notional0), "fee": float(fee0),
                      "cost_bps": float(cost_bps), "reason": "initial_purchase"})
        ledger.append({"session_index": int(start), "event": "trade", "side": "buy", "asset_id": int(spy_i),
                       "quantity": float(qty), "price": float(px0), "notional": float(notional0),
                       "fee": float(fee0), "cash_delta": float(-notional0 - fee0)})
    daily_nav, daily_cash, daily_recv, daily_eq = [], [], [], []
    dividends_accrued = 0.0
    dividends_paid = 0.0
    next_rid = 1
    for t in range(start, end + 1):
        for rid, amount in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            dividends_paid += amount
            if record_details:
                ledger.append({"session_index": int(t), "event": "dividend_payment", "asset_id": int(spy_i), "amount": float(amount), "receivable_id": int(rid)})
        # Splits before open.
        for a, ratio in raw["splits_by_session"].get(t, []):
            if a == spy_i:
                shares_out *= ratio
                if record_details:
                    ledger.append({"session_index": int(t), "event": "split", "asset_id": int(spy_i), "ratio": float(ratio)})
        # Dividends to pre-open holders on ex-date.
        for ev in raw["dividends_by_session"].get(t, []):
            if int(ev["asset_idx"]) != spy_i:
                continue
            amount = shares_out * float(ev["cash_amount"])
            receivable_total += amount
            dividends_accrued += amount
            rid = next_rid
            if record_details:
                ledger.append({"session_index": int(t), "event": "dividend_accrual", "asset_id": int(spy_i),
                               "amount": float(amount), "receivable_id": rid})
            pay_s = ev.get("pay_session")
            if pay_s is not None and pay_s <= t:
                cash += amount
                receivable_total -= amount
                dividends_paid += amount
                if record_details:
                    ledger.append({"session_index": int(t), "event": "dividend_payment", "asset_id": int(spy_i),
                                   "amount": float(amount), "receivable_id": rid})
            elif pay_s is not None and pay_s <= end:
                due_map[int(pay_s)].append((rid, amount))
            next_rid += 1
        equity = shares_out * float(closes[spy_i, t])
        if t == end:
            px = float(closes[spy_i, t])
            notional = shares_out * px
            fee = notional * cost_rate
            sell_notional += notional
            total_fees += fee
            cash += notional - fee
            if record_details:
                fills.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(spy_i),
                              "ticker": raw["benchmark"], "side": "sell", "quantity": float(shares_out),
                              "price": float(px), "notional": float(notional), "fee": float(fee),
                              "cost_bps": float(cost_bps), "reason": "final_liquidation"})
                ledger.append({"session_index": int(t), "event": "trade", "side": "sell", "asset_id": int(spy_i),
                               "quantity": float(shares_out), "price": float(px), "notional": float(notional),
                               "fee": float(fee), "cash_delta": float(notional - fee)})
            shares_out = 0.0
            equity = 0.0
        daily_nav.append(cash + receivable_total + equity)
        daily_cash.append(cash)
        daily_recv.append(receivable_total)
        daily_eq.append(equity)
    total_notional = buy_notional + sell_notional
    return {
        "cost_bps": float(cost_bps), "start_date": sessions[start], "end_date": sessions[end],
        "starting_capital": float(starting_capital), "daily_dates": sessions[start : end + 1],
        "daily_nav": np.asarray(daily_nav), "daily_cash": np.asarray(daily_cash),
        "daily_receivables": np.asarray(daily_recv), "daily_equity": np.asarray(daily_eq),
        "total_gross_traded_notional": float(total_notional), "total_fees": float(total_fees),
        "dividends_accrued": float(dividends_accrued), "dividends_paid": float(dividends_paid),
        "terminal_receivables": float(receivable_total), "ending_cash": float(cash),
        "ending_nav": float(daily_nav[-1]), "fills": len(fills),
        "buys": 1, "sells": 1, "fills_df": pl.DataFrame(fills) if (record_details and fills) else pl.DataFrame(),
        "ledger_events": ledger if record_details else [],
    }


def simulate_spy_reinvested(raw: Mapping[str, Any], *, cost_bps: float, starting_capital: float,
                            start_date: date, end_date: date, record_details: bool = True) -> dict[str, Any]:
    """SPY initial purchase with cash dividends reinvested at pay-date open (same as AS06 rule)."""
    sessions = raw["sessions"]
    s_idx = raw["s_idx"]
    opens = raw["opens"]
    closes = raw["closes"]
    spy_i = raw["tickers"].index(raw["benchmark"])
    start = s_idx[start_date]
    end = s_idx[end_date]
    cost_rate = float(cost_bps) / 10000.0
    shares = 0.0
    cash = float(starting_capital)
    receivable_total = 0.0
    due_map: dict[int, list[tuple[int, float]]] = defaultdict(list)
    next_rid = 1
    fills = []
    ledger = []
    counters = {"fills": 0, "buys": 0, "sells": 0, "buy_notional": 0.0, "sell_notional": 0.0, "fees": 0.0}
    dividends_accrued = 0.0
    dividends_paid = 0.0
    daily_nav, daily_cash, daily_recv, daily_eq = [], [], [], []

    def trade(t: int, side: str, qty: float, px: float, reason: str) -> None:
        nonlocal cash, shares
        notional = qty * px
        fee = notional * cost_rate
        counters["fills"] += 1
        counters["buys" if side == "buy" else "sells"] += 1
        counters["buy_notional" if side == "buy" else "sell_notional"] += notional
        counters["fees"] += fee
        if side == "buy":
            shares += qty
            cash -= notional + fee
        else:
            shares -= qty
            cash += notional - fee
        if record_details:
            fills.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(spy_i),
                          "ticker": raw["benchmark"], "side": side, "quantity": float(qty),
                          "price": float(px), "notional": float(notional), "fee": float(fee),
                          "cost_bps": float(cost_bps), "reason": reason})
            ledger.append({"session_index": int(t), "event": "trade", "side": side, "asset_id": int(spy_i),
                           "quantity": float(qty), "price": float(px), "notional": float(notional),
                           "fee": float(fee), "cash_delta": float(-(notional + fee) if side == "buy" else notional - fee)})

    # Initial purchase at first open.
    px0 = float(opens[spy_i, start])
    notional0 = cash / (1.0 + cost_rate)
    qty0 = notional0 / px0
    trade(start, "buy", qty0, px0, "initial_purchase")
    if cash < 0 and cash > -1e-7:
        cash = 0.0

    for t in range(start, end + 1):
        # release dividend payments due today
        for rid, amount in due_map.pop(t, []):
            cash += amount
            receivable_total -= amount
            dividends_paid += amount
            if record_details:
                ledger.append({"session_index": int(t), "event": "dividend_payment", "amount": float(amount), "receivable_id": rid})
        # splits before open
        for a, ratio in raw["splits_by_session"].get(t, []):
            if a == spy_i:
                shares *= ratio
                if record_details:
                    ledger.append({"session_index": int(t), "event": "split", "asset_id": int(spy_i), "ratio": float(ratio)})
        # dividends on ex-date
        for ev in raw["dividends_by_session"].get(t, []):
            if int(ev["asset_idx"]) != spy_i:
                continue
            amount = shares * float(ev["cash_amount"])
            receivable_total += amount
            dividends_accrued += amount
            rid = next_rid
            next_rid += 1
            if record_details:
                ledger.append({"session_index": int(t), "event": "dividend_accrual", "asset_id": int(spy_i),
                               "amount": float(amount), "receivable_id": rid})
            pay_s = ev.get("pay_session")
            if pay_s is not None and pay_s <= t:
                cash += amount
                receivable_total -= amount
                dividends_paid += amount
                if record_details:
                    ledger.append({"session_index": int(t), "event": "dividend_payment", "amount": float(amount), "receivable_id": rid})
            elif pay_s is not None and pay_s <= end:
                due_map[int(pay_s)].append((rid, amount))
        # same-session reinvestment of available cash after payment release (matches frozen AS06 rule)
        if t > start and cash > 1e-9:
            px = float(opens[spy_i, t])
            if _valid_price(px):
                notional = cash / (1.0 + cost_rate)
                fee = notional * cost_rate
                qty = notional / px
                # log with exact cash-to-zero semantics
                counters["fills"] += 1
                counters["buys"] += 1
                counters["buy_notional"] += notional
                counters["fees"] += fee
                shares += qty
                cash = 0.0
                if record_details:
                    fills.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(spy_i),
                                  "ticker": raw["benchmark"], "side": "buy", "quantity": float(qty),
                                  "price": float(px), "notional": float(notional), "fee": float(fee),
                                  "cost_bps": float(cost_bps), "reason": "dividend_reinvest"})
                    ledger.append({"session_index": int(t), "event": "trade", "side": "buy", "asset_id": int(spy_i),
                                   "quantity": float(qty), "price": float(px), "notional": float(notional),
                                   "fee": float(fee), "cash_delta": float(-notional - fee)})
        equity = shares * float(closes[spy_i, t])
        if t == end:
            px = float(closes[spy_i, t])
            q = shares
            notional = q * px
            fee = notional * cost_rate
            cash += notional - fee
            shares = 0.0
            counters["fills"] += 1
            counters["sells"] += 1
            counters["sell_notional"] += notional
            counters["fees"] += fee
            if record_details:
                fills.append({"session_index": int(t), "trade_date": sessions[t], "asset_id": int(spy_i),
                              "ticker": raw["benchmark"], "side": "sell", "quantity": float(q),
                              "price": float(px), "notional": float(notional), "fee": float(fee),
                              "cost_bps": float(cost_bps), "reason": "final_liquidation"})
                ledger.append({"session_index": int(t), "event": "trade", "side": "sell", "asset_id": int(spy_i),
                               "quantity": float(q), "price": float(px), "notional": float(notional),
                               "fee": float(fee), "cash_delta": float(notional - fee)})
            equity = 0.0
        daily_nav.append(cash + receivable_total + equity)
        daily_cash.append(cash)
        daily_recv.append(receivable_total)
        daily_eq.append(equity)
    return {
        "cost_bps": float(cost_bps), "start_date": sessions[start], "end_date": sessions[end],
        "starting_capital": float(starting_capital), "daily_dates": sessions[start : end + 1],
        "daily_nav": np.asarray(daily_nav), "daily_cash": np.asarray(daily_cash),
        "daily_receivables": np.asarray(daily_recv), "daily_equity": np.asarray(daily_eq),
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "total_fees": float(counters["fees"]), "dividends_accrued": float(dividends_accrued),
        "dividends_paid": float(dividends_paid), "terminal_receivables": float(receivable_total),
        "ending_cash": float(cash), "ending_nav": float(daily_nav[-1]),
        "fills": int(counters["fills"]), "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "fills_df": pl.DataFrame(fills) if (record_details and fills) else pl.DataFrame(),
        "ledger_events": ledger if record_details else [],
    }


def series_metrics(nav: np.ndarray, dates: list[date], starting_capital: float) -> dict[str, Any]:
    nav = np.asarray(nav, dtype=np.float64)
    if len(nav) == 0 or len(nav) != len(dates):
        return {}
    cap = float(starting_capital)
    end_nav = float(nav[-1])
    total_return = end_nav / cap - 1.0
    elapsed = int((dates[-1] - dates[0]).days) + 1
    cagr = (1.0 + total_return) ** (365.25 / elapsed) - 1.0 if total_return > -1.0 else -1.0
    daily_returns = np.diff(np.r_[cap, nav]) / np.r_[cap, nav][:-1]
    vol = float(np.std(daily_returns, ddof=1) * math.sqrt(252.0)) if len(daily_returns) > 1 else 0.0
    peaks = np.maximum.accumulate(np.r_[cap, nav])[1:]
    max_dd = float(np.min(nav / peaks - 1.0))
    years = []
    for y in sorted({d.year for d in dates}):
        idx = [i for i, d in enumerate(dates) if d.year == y]
        if not idx:
            continue
        start_nav = float(nav[idx[0] - 1]) if idx[0] > 0 else cap
        end_y = float(nav[idx[-1]])
        partial = bool(y == dates[-1].year and (dates[idx[-1]].month != 12 or dates[idx[-1]].day != 31))
        years.append({
            "year": int(y), "return": float(end_y / start_nav - 1.0),
            "pnl_dollars": float(end_y - start_nav), "start_nav": start_nav,
            "end_nav": end_y, "partial": partial,
        })
    return {
        "ending_nav": end_nav, "total_return": float(total_return), "cagr": float(cagr),
        "elapsed_days": elapsed, "annualized_volatility": vol,
        "max_drawdown_signed": max_dd, "max_drawdown_abs": abs(max_dd),
        "annual_returns": years,
    }


def account_metrics(result: Mapping[str, Any], *, starting_capital: float,
                    spy_nav: np.ndarray | None = None) -> dict[str, Any]:
    dates = list(result["daily_dates"])
    nav = np.asarray(result["daily_nav"], dtype=np.float64)
    base = series_metrics(nav, dates, starting_capital)
    if not base:
        return {}
    equity = np.asarray(result.get("daily_equity", np.zeros(len(nav))), dtype=np.float64)
    denom = np.where(np.abs(nav) > 1e-12, nav, 1.0)
    mean_nav = float(np.mean(nav))
    elapsed_years = base["elapsed_days"] / 365.25
    turnover = float(result.get("total_gross_traded_notional", 0.0)) / mean_nav / elapsed_years if mean_nav > 0 and elapsed_years > 0 else 0.0
    out = dict(base)
    out.update({
        "cost_bps": float(result.get("cost_bps", 0.0)),
        "start_date": str(dates[0]), "end_date": str(dates[-1]),
        "daily_observations": int(len(nav)), "starting_capital": float(starting_capital),
        "annualized_traded_notional_over_mean_nav": turnover,
        "mean_utilization": float(np.mean(equity / denom)),
        "ending_cash": float(result.get("ending_cash", 0.0)),
        "ending_receivables": float(result.get("terminal_receivables", 0.0)),
        "fees": float(result.get("total_fees", 0.0)),
        "dividends_accrued": float(result.get("dividends_accrued", 0.0)),
        "dividends_paid": float(result.get("dividends_paid", 0.0)),
        "fills": int(result.get("fills", 0)),
        "buys": int(result.get("buys", 0)), "sells": int(result.get("sells", 0)),
    })
    if spy_nav is not None and len(spy_nav) == len(nav):
        sm = series_metrics(np.asarray(spy_nav, dtype=np.float64), dates, starting_capital)
        out["spy_cagr"] = sm["cagr"]
        out["spy_max_drawdown_abs"] = sm["max_drawdown_abs"]
        out["spy_ending_nav"] = sm["ending_nav"]
        out["gap_vs_spy_pp"] = (base["cagr"] - sm["cagr"]) * 100.0
        out["drawdown_difference_vs_spy_pp"] = (base["max_drawdown_abs"] - sm["max_drawdown_abs"]) * 100.0
    return out


def replay_independent_ledger(raw: Mapping[str, Any], result: Mapping[str, Any],
                              start_date: date, end_date: date) -> dict[str, Any]:
    """Replay a result's recorded ledger events independently from raw closes."""
    events = result.get("ledger_events") or []
    if not events:
        return {"status": "NOT_RUN", "reason": "no recorded ledger events", "passed": False}
    sessions = raw["sessions"]
    s_idx = raw["s_idx"]
    start = s_idx[start_date]
    end = s_idx[end_date]
    by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for ev in events:
        by_session[int(ev["session_index"])].append(ev)
    A = int(raw["A"])
    shares = np.zeros(A, dtype=np.float64)
    cash = float(result["starting_capital"])
    receivables: dict[int, tuple[int, float]] = {}
    recv_total = 0.0
    nav_replay = []
    issues = []
    closes = raw["closes"]
    for t in range(start, end + 1):
        for ev in by_session.get(t, []):
            typ = ev["event"]
            if typ == "dividend_accrual":
                rid = int(ev["receivable_id"])
                amt = float(ev["amount"])
                receivables[rid] = (int(ev["asset_id"]), amt)
                recv_total += amt
            elif typ == "dividend_payment":
                rid = int(ev["receivable_id"])
                if rid in receivables:
                    _, amt = receivables.pop(rid)
                    recv_total -= amt
                cash += float(ev["amount"])
            elif typ == "split":
                shares[int(ev["asset_id"])] *= float(ev["ratio"])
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
                issues.append(f"unknown event {typ}")
        equity = 0.0
        for a in range(A):
            if abs(shares[a]) > 1e-12:
                px = float(closes[a, t])
                if not _valid_price(px):
                    issues.append(f"missing close for replay asset {a} at {t}")
                    px = 0.0
                equity += shares[a] * px
        nav_replay.append(cash + recv_total + equity)
    expected = np.asarray(result["daily_nav"], dtype=np.float64)
    replay = np.asarray(nav_replay, dtype=np.float64)
    max_diff = float(np.max(np.abs(expected - replay))) if len(expected) == len(replay) else None
    return {
        "status": "PASSED" if (len(expected) == len(replay) and max_diff is not None and max_diff <= 0.01 and not issues) else "FAILED",
        "passed": bool(len(expected) == len(replay) and max_diff is not None and max_diff <= 0.01 and not issues),
        "days_compared": len(replay), "max_abs_daily_nav_difference": max_diff,
        "ending_expected_nav": float(expected[-1]) if len(expected) else None,
        "ending_replayed_nav": float(replay[-1]) if len(replay) else None,
        "issues": issues,
    }
