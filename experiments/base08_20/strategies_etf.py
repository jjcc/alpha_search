"""ETF timing and leadership transition signal builders (AS17, AS18, AS19)."""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping

import numpy as np
import polars as pl


def entrants_between(prev_top: list[str], current_top: list[str]) -> list[str]:
    return [t for t in current_top if t not in set(prev_top)]


def breadth_state(fraction: float | None, coverage_ok: bool) -> bool:
    return bool(coverage_ok and fraction is not None and float(fraction) > 0.50)


def channel_state_series(closes: np.ndarray) -> np.ndarray:
    closes = np.asarray(closes, dtype=float)
    state = np.zeros(len(closes), dtype=np.int8)
    for t in range(1, len(closes)):
        enter = False; exit_ = False
        c = closes[t]
        if np.isfinite(c) and t >= 126:
            prev_high = closes[t - 126 : t]
            if np.isfinite(prev_high).all():
                enter = bool(c > float(np.max(prev_high)))
        if np.isfinite(c) and t >= 63:
            prev_low = closes[t - 63 : t]
            if np.isfinite(prev_low).all():
                exit_ = bool(c < float(np.min(prev_low)))
        if enter:
            state[t] = 1
        elif exit_:
            state[t] = 0
        else:
            state[t] = state[t - 1]
    return state


def _month_end_sessions(sessions: list[date], start_ym: str, end: date) -> list[date]:
    by_month = {}
    for d in sessions:
        if d > end:
            break
        if d.year == end.year and d.month == end.month and end.day <= 28:
            continue
        by_month[f"{d.year:04d}-{d.month:02d}"] = d
    return [by_month[m] for m in sorted(by_month) if m >= start_ym]


def build_as17_schedules(etf_market: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    sessions = etf_market["sessions"]; s_idx = etf_market["s_idx"]
    tr = np.asarray(etf_market["tr_index"], dtype=np.float64)
    tickers = etf_market["tickers"]
    sectors = list(etf_market["sectors"])
    sector_indices = [tickers.index(t) for t in sectors]
    # Month-end signals from Nov 2020 (prior state) through Nov 2026.
    all_signals = _month_end_sessions(sessions, "2020-11", date(2026, 12, 14))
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
    # Prior Nov2020 top3 for 63d.
    prev_top = ranking_at(all_signals[0], 63)[:3] if all_signals else []
    primary = {}; persistent = {}; count_matched = {}; rot126 = {}
    meta = []
    for d in signals:
        si = s_idx.get(d)
        rank63 = ranking_at(d, 63)
        top3 = rank63[:3]
        entrants = entrants_between(prev_top, top3)
        primary[d] = [(tickers.index(t), 1.0 / 3.0) for t in entrants]
        persistent[d] = [(tickers.index(t), 1.0 / 3.0) for t in top3]
        n = len(entrants)
        strongest_same_count = rank63[:n] if n > 0 else []
        count_matched[d] = [(tickers.index(t), 1.0 / 3.0) for t in strongest_same_count]
        rank126 = ranking_at(d, 126)
        rot126[d] = [(tickers.index(t), 1.0 / 3.0) for t in rank126[:3]]
        meta.append({"signal_date": str(d), "ranking_63": rank63, "top3": top3, "entrants": entrants,
                     "entry_count": n, "primary_cash_fraction": max(0.0, 1.0 - n / 3.0)})
        prev_top = top3
    equal = {d: [(tickers.index(t), 1.0 / 11.0) for t in sectors] for d in signals}
    return {
        "signals": signals,
        "primary": primary, "persistent_top3": persistent, "count_matched_strongest": count_matched,
        "rotation_126": rot126, "equal_sectors": equal,
        "meta": meta,
        "zero_entrant_months": sum(1 for m in meta if m["entry_count"] == 0),
        "mean_primary_cash_fraction": float(np.mean([m["primary_cash_fraction"] for m in meta])) if meta else None,
    }


def breadth_at_signal(stock: Mapping[str, Any], ids: np.ndarray, si: int, *, window: int = 200) -> tuple[float | None, int, int]:
    P = stock["P"]
    if si - window + 1 < 0:
        return None, 0, len(ids)
    win = np.asarray(P[ids, si - window + 1 : si + 1], dtype=np.float64)
    valid = np.isfinite(win).all(axis=1) & (win > 0).all(axis=1)
    nvalid = int(valid.sum())
    if nvalid == 0:
        return None, 0, len(ids)
    p_t = win[valid, -1]
    sma = win[valid].mean(axis=1)
    frac = float(np.mean(p_t > sma))
    return frac, nvalid, len(ids)


def build_as18_states(stock: Mapping[str, Any], elig: pl.DataFrame, etf_market: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    # Shared monthly signals: completed month ends from Dec 2020 through Nov 2026.
    signals = _month_end_sessions(stock["sessions"], "2020-12", date(2026, 12, 14))
    s_idx_stock = stock["s_idx"]
    rows = []
    state_primary = []
    state_spy_sma = []
    common_prev_set = None
    spy_closes = np.asarray(etf_market["closes"][etf_market["tickers"].index("SPY")], dtype=float)
    s_idx_etf = etf_market["s_idx"]
    for sd in signals:
        si = s_idx_stock.get(sd)
        grp = elig.filter(pl.col("signal_date") == sd)
        ids = grp["asset_id"].to_numpy().astype(np.int64)
        frac, nvalid, nelig = breadth_at_signal(stock, ids, si)
        coverage_ok = bool(nelig >= 500 and nvalid >= 0.95 * nelig)
        common_prev_set = set(int(x) for x in ids.tolist()) if common_prev_set is None else common_prev_set
        invested = breadth_state(frac, coverage_ok)
        # SPY above 200-session SMA on the same monthly date.
        ei = s_idx_etf.get(sd)
        if ei is not None and ei >= 199:
            w = spy_closes[ei - 199 : ei + 1]
            spy_state = bool(np.isfinite(w).all() and spy_closes[ei] > float(np.mean(w)))
        else:
            spy_state = False
        state_primary.append(1 if invested else 0)
        state_spy_sma.append(1 if spy_state else 0)
        rows.append({
            "signal_date": str(sd), "eligible": int(nelig), "valid_history": int(nvalid),
            "breadth": frac, "coverage_ok": coverage_ok, "primary_invested": invested,
            "spy_above_sma200": spy_state,
        })
    return {"signals": signals, "rows": rows, "primary_state": state_primary, "spy_sma_state": state_spy_sma}


def schedule_from_monthly_state(signals: list[date], states: list[int], spy_index: int) -> dict[date, list[tuple[int, float]]]:
    """Trade only on state changes; first signal invests if state 1; exit uses empty target."""
    sched: dict[date, list[tuple[int, float]]] = {}
    prev = 0  # account starts in cash
    for d, st in zip(signals, states):
        st = int(st)
        if st != prev:
            sched[d] = [(spy_index, 1.0)] if st == 1 else []
        prev = st
    return sched


def build_as19_states(etf_market: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    sessions = etf_market["sessions"]; s_idx = etf_market["s_idx"]
    spy_i = etf_market["tickers"].index("SPY")
    closes = np.asarray(etf_market["closes"][spy_i], dtype=float)
    start_idx = s_idx[date(2021, 1, 4)]
    end_idx = s_idx[date(2026, 12, 14)]
    state = channel_state_series(closes)
    # Build daily state-change schedule for the funded period.
    sched: dict[date, list[tuple[int, float]]] = {}
    prev_state = 0
    carry_state = int(state[start_idx - 1]) if start_idx > 0 else 0
    if carry_state == 1:
        sched[sessions[start_idx - 1]] = [(spy_i, 1.0)]
        prev_state = 1
    for t in range(start_idx, end_idx):
        st = int(state[t])
        if st != prev_state:
            sched[sessions[t]] = [(spy_i, 1.0)] if st == 1 else []
            prev_state = st
    # Monthly SPY SMA200 schedule matched dates.
    signals = _month_end_sessions(sessions, "2020-12", date(2026, 12, 14))
    monthly_states = []
    for d in signals:
        si = s_idx.get(d)
        if si is not None and si >= 199:
            w = closes[si - 199 : si + 1]
            monthly_states.append(1 if (np.isfinite(w).all() and closes[si] > float(np.mean(w))) else 0)
        else:
            monthly_states.append(0)
    monthly_sched = schedule_from_monthly_state(signals, monthly_states, spy_i)
    # state transition summary
    switches = []
    prev = int(state[0]) if len(state) else 0
    run_start = None if prev == 0 else 0
    for t in range(1, len(sessions)):
        if int(state[t]) != prev:
            switches.append({"date": str(sessions[t]), "from": prev, "to": int(state[t])})
            if prev == 0 and int(state[t]) == 1:
                run_start = t
            prev = int(state[t])
    return {
        "state": state.astype(int).tolist(), "daily_schedule": sched,
        "monthly_signals": signals, "monthly_states": monthly_states, "monthly_schedule": monthly_sched,
        "switch_count": len(switches), "switches": switches[:100],
        "first_funded_carry_state": carry_state,
    }
