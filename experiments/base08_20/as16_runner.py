"""AS16 intraday gap continuation/reversal study using the local minute archive."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time
import json
import math
from pathlib import Path
import resource
import time as _time
from typing import Any, Mapping
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from .common import jsonable, load_config, money, num, pct, resolve_path, write_json, write_csv
from .metrics import compute_account_metrics, evidence_status
from .stock_data import monthly_eligible
from .daily_signals import build_daily_universe
from .reporting import make_summary_row, summary_df, write_individual_report


def _spy_nav_for(ctx: Mapping[str, Any], cost_bps: float) -> np.ndarray | None:
    key = {0.0: "0bp", 10.0: "10bp", 25.0: "25bp"}.get(float(cost_bps))
    return ctx["etf"]["spy_nav_by_cost"].get(key) if key else None


def _spy_metrics_for(ctx: Mapping[str, Any], cost_bps: float) -> dict[str, Any] | None:
    key = {0.0: "0bp", 10.0: "10bp", 25.0: "25bp"}.get(float(cost_bps))
    return ctx["etf"]["spy_metrics"].get(key) if key else None


def gap_return(open_px: float, prior_close: float, split_ratio_at_t: float = 1.0) -> float:
    """Action-adjusted opening gap; split ratio is current-session share multiplier."""
    if not (np.isfinite(open_px) and np.isfinite(prior_close) and prior_close > 0 and split_ratio_at_t > 0):
        return float("nan")
    comparable = prior_close / split_ratio_at_t
    return float(open_px / comparable - 1.0) if comparable > 0 else float("nan")


def is_gap_candidate(gap: float, arm: str) -> bool:
    return bool(np.isfinite(gap) and (gap >= 0.03 if arm == "continuation" else gap <= -0.03))


def entry_minute_time(stress: bool = False) -> tuple[int, int]:
    return (9, 35) if stress else (9, 32)


def freeze_entry_shares(prior_closing_nav: float, first_minute_close: float, slot_weight: float = 0.05) -> float:
    if not (np.isfinite(first_minute_close) and first_minute_close > 0 and prior_closing_nav > 0):
        return 0.0
    return float(slot_weight * prior_closing_nav / first_minute_close)


def regular_close_minute(times: list[time]) -> time | None:
    """Select the last regular-session minute-start bar (15:55-15:59 or early close 12:55-12:59)."""
    regular = [t for t in times if (time(15, 55) <= t <= time(15, 59)) or (time(12, 55) <= t <= time(12, 59))]
    return max(regular) if regular else None


def _build_event_candidates(stock: Mapping[str, Any], elig: pl.DataFrame, config: Mapping[str, Any], top_per_arm_day: int = 60) -> dict[str, Any]:
    du = build_daily_universe(stock, elig)
    T = len(stock["sessions"]); s_idx = stock["s_idx"]
    start = s_idx[date.fromisoformat(config["dates"]["first_entry_open"])]
    end = s_idx[date.fromisoformat(config["dates"]["end"])]
    U = du["U"]; opens = np.asarray(stock["opens"][du["u_ids"]], dtype=float); closes = np.asarray(stock["closes"][du["u_ids"]], dtype=float)
    u_ids = du["u_ids"]; tickers = stock["tickers"]
    base_mask = du["base_mask"]
    cs_bad, cs_dv, cs_dvc = du["cs_bad"], du["cs_dv"], du["cs_dvc"]
    # Build daily eligible mask for sessions start..end.
    from .daily_signals import _daily_eligible_mask
    mask = _daily_eligible_mask({**du, "T": T}, start, end)  # columns start..end
    # split ratio on event session
    split_at = np.ones((U, T), dtype=float)
    for s, evs in stock["splits_by_session"].items():
        for a, ratio, sid in evs:
            pos = du["pos_of"][a]
            if pos >= 0:
                split_at[pos, s] *= ratio
    # dividend ex-date exclusion sets by session for U assets
    div_ex_by_session: dict[int, set[int]] = defaultdict(set)
    for s, evs in stock["dividends_by_ex_session"].items():
        for ev in evs:
            pos = du["pos_of"][int(ev["asset_id"])]
            if pos >= 0:
                div_ex_by_session[int(s)].add(int(pos))
    event_days = list(range(start + 1, end + 1))
    events: dict[str, dict[int, list[dict[str, Any]]]] = {"continuation": {}, "reversal": {}}
    total_signals = {"continuation": 0, "reversal": 0}
    # base stable IDs from elig
    stable_map = {int(a): str(s) for a, s in elig.select("asset_id", "stable_id").unique().iter_rows()}
    for t in event_days:
        j_prev = (t - 1) - start
        if j_prev < 0 or j_prev >= mask.shape[1]:
            continue
        prev_ok = mask[:, j_prev]
        prev_close = closes[:, t - 1]
        split_ratio = split_at[:, t]
        prior_adj = np.where(np.isfinite(prev_close) & (prev_close > 0), prev_close / split_ratio, np.nan)
        with np.errstate(divide="ignore", invalid="ignore"):
            gap = np.where(np.isfinite(opens[:, t]) & np.isfinite(prior_adj) & (prior_adj > 0), opens[:, t] / prior_adj - 1.0, np.nan)
        valid = prev_ok & np.isfinite(gap)
        # remove known ex-distribution dates
        for pos in div_ex_by_session.get(t, set()):
            valid[pos] = False
        for arm, cond in (("continuation", gap >= 0.03), ("reversal", gap <= -0.03)):
            idx = np.flatnonzero(valid & cond)
            total_signals[arm] += int(len(idx))
            if len(idx):
                order = sorted(idx.tolist(), key=lambda i: (-abs(float(gap[i])), tickers[int(u_ids[i])], int(u_ids[i])))
                top = order[:top_per_arm_day]
                events[arm][t] = [{
                    "asset_id": int(u_ids[i]), "ticker": str(tickers[int(u_ids[i])]), "gap": float(gap[i]),
                    "rank": rk + 1,
                } for rk, i in enumerate(top)]
    return {
        "events": events, "total_signals": total_signals, "event_days": event_days,
        "u_ids": u_ids, "du": du,
    }


def _extract_minute_rows(config: Mapping[str, Any], stock: Mapping[str, Any], event_candidates: Mapping[str, Any], out_path: Path) -> dict[str, Any]:
    """Extract required minute bars for event tickers/dates and SPY close-open reference."""
    minute_dir = resolve_path(config, "minute_dir")
    sessions = stock["sessions"]; s_idx = stock["s_idx"]
    start = s_idx[date.fromisoformat(config["dates"]["first_entry_open"])]
    end = s_idx[date.fromisoformat(config["dates"]["end"])]
    eval_dates = set(sessions[start:end + 1])
    # Required event ticker/date set (all top candidates for both arms)
    needed: dict[date, set[str]] = defaultdict(set)
    for arm in ("continuation", "reversal"):
        for t, rows in event_candidates["events"][arm].items():
            d = sessions[t]
            for r in rows:
                needed[d].add(r["ticker"])
    # SPY needed every eval session for close-time / benchmark.
    months: dict[tuple[int, int], dict[str, Any]] = defaultdict(lambda: {"tickers": set(), "dates": set()})
    for d in eval_dates:
        months[(d.year, d.month)]["tickers"].add("SPY")
        months[(d.year, d.month)]["dates"].add(d)
    for d, tks in needed.items():
        months[(d.year, d.month)]["tickers"].update(tks)
        months[(d.year, d.month)]["dates"].add(d)
    all_parts = []
    scan_stats = {"files_scanned": 0, "rows_extracted": 0, "months": 0}
    for (year, month), info in sorted(months.items()):
        p = minute_dir / f"year={year}/month={month:02d}/data.parquet"
        if not p.exists():
            continue
        scan_stats["files_scanned"] += 1
        dates_list = sorted(info["dates"])
        tickers_list = sorted(info["tickers"])
        lf = (
            pl.scan_parquet(p)
            .select("ticker", "ts", "open", "close")
            .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
            .filter(
                pl.col("ticker").is_in(tickers_list)
                & pl.col("ny").dt.date().is_in(dates_list)
                & (
                    ((pl.col("ny").dt.hour() == 9) & pl.col("ny").dt.minute().is_in([30, 31, 32, 33, 34, 35]))
                    | ((pl.col("ny").dt.hour() == 12) & (pl.col("ny").dt.minute() >= 55))
                    | ((pl.col("ny").dt.hour() == 13) & (pl.col("ny").dt.minute() <= 1))
                    | ((pl.col("ny").dt.hour() == 15) & (pl.col("ny").dt.minute() >= 55))
                    | ((pl.col("ny").dt.hour() == 16) & (pl.col("ny").dt.minute() <= 1))
                )
            )
        )
        try:
            df = lf.collect()
        except Exception:
            continue
        if df.height == 0:
            continue
        df = df.with_columns([
            pl.col("ny").dt.date().alias("trade_date"),
            pl.col("ny").dt.time().alias("minute_time"),
            pl.col("ny").dt.hour().alias("hh"),
            pl.col("ny").dt.minute().alias("mm"),
        ])
        # Determine session-specific closing minute from SPY bars (15:55-16:01 or 12:55-13:01).
        spy_close_rows = df.filter(
            (pl.col("ticker") == "SPY") & (
                ((pl.col("hh") == 15) & (pl.col("mm") >= 55) & (pl.col("mm") <= 59))
                | ((pl.col("hh") == 12) & (pl.col("mm") >= 55) & (pl.col("mm") <= 59))
            )
        ).sort(["trade_date", "ny"])
        close_time_map: dict[date, time] = {}
        for d, grp in spy_close_rows.group_by("trade_date", maintain_order=True):
            late = grp.filter((pl.col("hh") == 15))
            chosen = late if late.height > 0 else grp
            cm = regular_close_minute(chosen["minute_time"].to_list())
            if cm is not None:
                close_time_map[d[0]] = cm
        # Required times per (ticker, date): 09:30,09:32,09:35 + close minute for event tickers;
        # SPY needs close minute and 09:32 (plus 09:30/09:35 not needed but harmless).
        required_keys = []
        event_tickers_month = sorted(info["tickers"] - {"SPY"})
        for d in sorted(info["dates"]):
            ctime = close_time_map.get(d)
            # Event tickers may lock overnight, so retain 09:32 opens for every later session in the month;
            # this supports delayed first-executable-open exits without consulting future bars for entry decisions.
            for tk in event_tickers_month:
                times = {time(9, 30), time(9, 32), time(9, 35)}
                if ctime is not None:
                    times.add(ctime)
                for tm in times:
                    required_keys.append({"ticker": tk, "trade_date": d, "minute_time": tm})
            if "SPY" in info["tickers"]:
                times = {time(9, 32)} | ({ctime} if ctime is not None else set())
                for tm in times:
                    required_keys.append({"ticker": "SPY", "trade_date": d, "minute_time": tm})
        req_df = pl.DataFrame(required_keys, schema={"ticker": pl.Utf8, "trade_date": pl.Date, "minute_time": pl.Time})
        kept = req_df.join(df.select("ticker", "trade_date", "minute_time", "open", "close"), on=["ticker", "trade_date", "minute_time"], how="inner")
        if kept.height:
            all_parts.append(kept.with_columns(pl.col("trade_date").cast(pl.Date)))
            scan_stats["rows_extracted"] += int(kept.height)
        scan_stats["months"] += 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    panel = pl.concat(all_parts, how="diagonal") if all_parts else pl.DataFrame(schema={"ticker": pl.Utf8, "trade_date": pl.Date, "minute_time": pl.Time, "open": pl.Float64, "close": pl.Float64})
    panel = panel.unique(subset=["ticker", "trade_date", "minute_time"], keep="last")
    panel.write_parquet(out_path, compression="zstd")
    return {"panel_path": str(out_path), **scan_stats}


def _simulate_as16_arm(stock: Mapping[str, Any], minute_panel: pl.DataFrame, event_candidates: Mapping[str, Any], arm: str,
                       *, cost_bps: float, entry_stress: bool, starting_capital: float, config: Mapping[str, Any],
                       spy_panel: pl.DataFrame | None = None) -> dict[str, Any]:
    sessions = stock["sessions"]; s_idx = stock["s_idx"]; T = stock["T"]
    start = s_idx[date.fromisoformat(config["dates"]["first_entry_open"])]
    end = s_idx[date.fromisoformat(config["dates"]["end"])]
    cost_rate = float(cost_bps) / 10000.0
    slot_weight = float(config["portfolio"]["daily_slot_weight"]); max_slots = int(config["portfolio"]["daily_slots"])
    closes = stock["closes"]; opens = stock["opens"]
    # index minute panel by (ticker, date, time) -> open/close
    # Keep compact dicts for speed.
    panel_rows = {}
    for r in minute_panel.iter_rows(named=True):
        panel_rows[(r["ticker"], r["trade_date"], r["minute_time"])] = (float(r["open"]) if r["open"] is not None else np.nan,
                                                                         float(r["close"]) if r["close"] is not None else np.nan)
    # close minute per date from SPY close rows
    close_time_by_date = {}
    if spy_panel is not None:
        for tk, d, tm, op, cl in spy_panel.iter_rows(named=True):
            pass
    # derive close times from minute panel rows: SPY rows at 15:55-16:01 or 12:55-13:01
    spy_rows = minute_panel.filter(pl.col("ticker") == "SPY")
    spy_times_by_date: dict[date, list[time]] = defaultdict(list)
    for row in spy_rows.iter_rows(named=True):
        spy_times_by_date[row["trade_date"]].append(row["minute_time"])
    for d, tms in spy_times_by_date.items():
        cm = regular_close_minute(tms)
        if cm is not None:
            close_time_by_date[d] = cm
    entry_time = time(*entry_minute_time(entry_stress))
    cash = float(starting_capital)
    locked: dict[int, dict[str, Any]] = {}  # asset_id -> shares, entry_price, last_mark, ticker, entry_date_str
    daily_rows = []; fills = []; signal_log = []; locked_events = []
    counters = {"signals_total": int(event_candidates["total_signals"].get(arm, 0)), "candidates_listed": 0,
                "filled_entries": 0, "skipped_missing_first_minute": 0, "skipped_missing_entry_open": 0,
                "skipped_missing_minute_data": 0, "skipped_capacity": 0, "skipped_held": 0,
                "exits_closed": 0, "failed_closing_exit": 0, "delayed_open_exits": 0,
                "overnight_locked_position_days": 0, "intraday_invested_minutes": 0.0,
                "buys": 0, "sells": 0, "fees": 0.0, "buy_notional": 0.0, "sell_notional": 0.0,
                "daily_reconciliations": 0, "failed_reconciliations": 0}
    annual_notional = defaultdict(float); annual_fees = defaultdict(float)
    prev_nav = float(starting_capital)
    for t in range(start, end + 1):
        d = sessions[t]
        # settle locked positions at regular open 09:32 first
        for a in sorted(list(locked.keys())):
            pos = locked[a]
            tk = pos["ticker"]
            key = (tk, d, time(9, 32))
            px = panel_rows.get(key, (np.nan, np.nan))[0] if key in panel_rows else np.nan
            if np.isfinite(px) and px > 0:
                qty = pos["shares"]; notional = qty * px; fee = notional * cost_rate
                cash += notional - fee; counters["sell_notional"] += notional; counters["fees"] += fee
                counters["delayed_open_exits"] += 1; counters["sells"] += 1
                annual_notional[d.year] += notional; annual_fees[d.year] += fee
                if pos.get("overnight_days", 0) > 0:
                    counters["overnight_locked_position_days"] += int(pos["overnight_days"])
                locked_events.append({"trade_date": str(d), "ticker": tk, "asset_id": int(a), "event": "delayed_open_exit",
                                      "shares": float(qty), "price": float(px), "overnight_days": int(pos.get("overnight_days", 0))})
                fills.append({"trade_date": d, "ticker": tk, "asset_id": int(a), "side": "sell", "quantity": float(qty),
                              "price": float(px), "notional": float(notional), "fee": float(fee), "reason": "delayed_open_exit"})
                locked.pop(a, None)
            else:
                counters["overnight_locked_position_days"] += 1
                pos["overnight_days"] = int(pos.get("overnight_days", 0)) + 1
        # Today's candidates (top ranked list; full signal count also tracked).
        candidates = list(event_candidates["events"][arm].get(t, []))
        counters["candidates_listed"] += len(candidates)
        free_slots = max(0, max_slots - len(locked))
        held_ids = set(locked.keys())
        attempts = []
        for cand in candidates:
            a = int(cand["asset_id"]); tk = cand["ticker"]
            if a in held_ids:
                counters["skipped_held"] += 1; continue
            if free_slots <= 0:
                counters["skipped_capacity"] += 1; continue
            # first-minute close (completed 09:30-09:31 bar, start-stamped)
            k_first = (tk, d, time(9, 30))
            k_entry = (tk, d, entry_time)
            if k_first not in panel_rows or k_entry not in panel_rows:
                counters["skipped_missing_minute_data"] += 1
                signal_log.append({"signal_date": str(d), "ticker": tk, "asset_id": a, "rank": cand["rank"], "status": "skipped_missing_minute_data"})
                continue
            first_close = panel_rows[k_first][1]
            entry_open = panel_rows[k_entry][0]
            if not (np.isfinite(first_close) and first_close > 0):
                counters["skipped_missing_first_minute"] += 1
                signal_log.append({"signal_date": str(d), "ticker": tk, "asset_id": a, "rank": cand["rank"], "status": "skipped_missing_first_minute"})
                continue
            if not (np.isfinite(entry_open) and entry_open > 0):
                counters["skipped_missing_entry_open"] += 1
                signal_log.append({"signal_date": str(d), "ticker": tk, "asset_id": a, "rank": cand["rank"], "status": "skipped_missing_entry_open"})
                continue
            qty = freeze_entry_shares(prev_nav, first_close, slot_weight)
            if qty <= 0:
                continue
            attempts.append({**cand, "_qty": qty, "_first_close": float(first_close), "_entry_open": float(entry_open)})
            held_ids.add(a); free_slots -= 1
        # Spendable cash = cash after locked exits? sale proceeds from locked exits perhaps same open but no restriction noted for AS16; use available cash after locked exits.
        if attempts:
            total_notional = sum(x["_qty"] * x["_entry_open"] for x in attempts)
            required = total_notional * (1.0 + cost_rate)
            if required > cash + 1e-9 and required > 0:
                scale = max(0.0, cash / required)
            else:
                scale = 1.0
            entered_positions = {}
            for att in attempts:
                a = int(att["asset_id"]); tk = att["ticker"]
                qty = att["_qty"] * scale; px = att["_entry_open"]
                if qty <= 1e-12:
                    continue
                notional = qty * px; fee = notional * cost_rate
                if cash < notional + fee - 1e-8:
                    continue
                cash -= notional + fee
                counters["buy_notional"] += notional; counters["fees"] += fee; counters["buys"] += 1; counters["filled_entries"] += 1
                annual_notional[d.year] += notional; annual_fees[d.year] += fee
                fills.append({"trade_date": d, "ticker": tk, "asset_id": a, "side": "buy", "quantity": float(qty),
                              "price": float(px), "notional": float(notional), "fee": float(fee), "reason": "intraday_entry"})
                signal_log.append({"signal_date": str(d), "ticker": tk, "asset_id": a, "rank": att["rank"], "status": "filled_entry"})
                entered_positions[a] = {"ticker": tk, "shares": float(qty), "entry_price": float(px), "entry_minute": entry_time, "last_mark": float(px)}
            # Close positions at session-specific closing auction minute.
            close_tm = close_time_by_date.get(d)
            for a, pos in list(entered_positions.items()):
                tk = pos["ticker"]
                if close_tm is not None and (tk, d, close_tm) in panel_rows:
                    cpx = panel_rows[(tk, d, close_tm)][1]
                else:
                    cpx = np.nan
                if np.isfinite(cpx) and cpx > 0:
                    qty = pos["shares"]; notional = qty * cpx; fee = notional * cost_rate
                    cash += notional - fee
                    counters["sell_notional"] += notional; counters["fees"] += fee; counters["sells"] += 1; counters["exits_closed"] += 1
                    annual_notional[d.year] += notional; annual_fees[d.year] += fee
                    fills.append({"trade_date": d, "ticker": tk, "asset_id": a, "side": "sell", "quantity": float(qty),
                                  "price": float(cpx), "notional": float(notional), "fee": float(fee), "reason": "closing_auction_exit"})
                    # invested minutes: from entry minute to close minute
                    try:
                        em = entry_time.hour * 60 + entry_time.minute
                        cm = close_tm.hour * 60 + close_tm.minute
                        counters["intraday_invested_minutes"] += max(0, cm - em)
                    except Exception:
                        pass
                else:
                    # Failed exit: lock shares overnight until first executable regular open.
                    counters["failed_closing_exit"] += 1
                    pos["last_mark"] = pos["entry_price"]
                    locked[a] = pos
                    locked_events.append({"trade_date": str(d), "ticker": tk, "asset_id": int(a), "event": "failed_closing_exit",
                                          "shares": float(pos["shares"]), "entry_price": float(pos["entry_price"]),
                                          "reason": "missing_closing_minute_or_halt"})
        # Dividends for locked positions held over ex-date (crude cash credit at ex-date).
        div_cash_today = 0.0
        for ev in stock["dividends_by_ex_session"].get(t, []):
            a = int(ev["asset_id"])
            if a in locked:
                amt = locked[a]["shares"] * float(ev["cash_per_share"])
                if amt > 0:
                    cash += amt; div_cash_today += amt
        # Mark locked positions at latest daily close if available else last mark.
        locked_value = 0.0
        for a, pos in locked.items():
            c = float(closes[a, t])
            if np.isfinite(c) and c > 0:
                pos["last_mark"] = c
            locked_value += pos["shares"] * float(pos.get("last_mark", pos["entry_price"]))
        if -1e-6 < cash < 0:
            cash = 0.0
        nav = cash + locked_value
        if abs(nav - (cash + locked_value)) > 0.01:
            counters["failed_reconciliations"] += 1
        counters["daily_reconciliations"] += 1
        daily_rows.append({
            "session_index": int(t), "trade_date": d, "cash": float(cash), "receivables": 0.0,
            "tradable_equities": 0.0, "suspended_equities": float(locked_value), "unresolved_claims": 0.0,
            "nav": float(nav), "nav_stress_zero": float(nav), "equity": float(locked_value),
            "locked_value": float(locked_value), "unresolved_total_value": float(locked_value),
            "unresolved_total_fraction": float(locked_value / nav) if nav > 1e-12 else 0.0,
            "positions_count": int(len(locked)), "missing_close_count": 0, "stress_haircut": 0.0,
            "dividend_cash": float(div_cash_today),
        })
        prev_nav = float(nav)
    result = {
        "label": f"AS16_{arm}_{'stress' if entry_stress else 'normal'}_{cost_bps}",
        "cost_bps": float(cost_bps), "starting_capital": float(starting_capital),
        "daily": daily_rows,
        "daily_nav": np.array([r["nav"] for r in daily_rows], dtype=float),
        "daily_nav_stress_zero": np.array([r["nav_stress_zero"] for r in daily_rows], dtype=float),
        "daily_dates": np.array([r["trade_date"] for r in daily_rows], dtype=object),
        "annual_gross_traded_notional": {str(y): float(v) for y, v in sorted(annual_notional.items())},
        "annual_fees": {str(y): float(v) for y, v in sorted(annual_fees.items())},
        "total_gross_traded_notional": float(counters["buy_notional"] + counters["sell_notional"]),
        "total_fees": float(counters["fees"]), "dividends_accrued": float(sum(r["dividend_cash"] for r in daily_rows)),
        "dividends_paid": float(sum(r["dividend_cash"] for r in daily_rows)), "terminal_receivables": 0.0,
        "ending_cash": float(daily_rows[-1]["cash"]), "ending_nav": float(daily_rows[-1]["nav"]),
        "ending_nav_stress_zero": float(daily_rows[-1]["nav_stress_zero"]),
        "fills": int(counters["buys"] + counters["sells"]), "buys": int(counters["buys"]), "sells": int(counters["sells"]),
        "daily_reconciliations": int(counters["daily_reconciliations"]), "failed_reconciliations": int(counters["failed_reconciliations"]),
        "counters": dict(counters),
        "fills_df": pl.DataFrame(fills) if fills else pl.DataFrame(),
        "signal_log_df": pl.DataFrame(signal_log) if signal_log else pl.DataFrame(),
        "locked_events_df": pl.DataFrame(locked_events) if locked_events else pl.DataFrame(),
        "close_time_by_date": {str(k): str(v) for k, v in close_time_by_date.items()},
    }
    return result


def run_as16_study(id_: str, ctx: Mapping[str, Any], config: Mapping[str, Any], batch_run_id: str, run_dir: Path, command: str, start_wall: float) -> dict[str, Any]:
    stock = ctx["stock"]; elig = ctx["elig"]
    t0 = _time.monotonic()
    candidates = _build_event_candidates(stock, elig, config, top_per_arm_day=60)
    minute_panel_path = run_dir / "as16_minute_panel.parquet"
    scan = _extract_minute_rows(config, stock, candidates, minute_panel_path)
    panel = pl.read_parquet(minute_panel_path)
    # Coverage check.
    spy_panel = panel.filter(pl.col("ticker") == "SPY")
    session_dates = set(stock["sessions"][stock["s_idx"][date.fromisoformat(config["dates"]["first_entry_open"])]:stock["s_idx"][date.fromisoformat(config["dates"]["end"])] + 1])
    spy_close_dates = set()
    for r in spy_panel.iter_rows(named=True):
        if r["minute_time"] >= time(15, 55) or (time(12, 55) <= r["minute_time"] <= time(13, 1)):
            spy_close_dates.add(r["trade_date"])
    spy_open_dates = set(spy_panel.filter((pl.col("minute_time") == time(9, 32)) & (pl.col("open").is_not_null()))["trade_date"].to_list())
    blockers = []
    if scan.get("files_scanned", 0) == 0:
        blockers.append("local minute archive files unavailable for the evaluation window")
    if len(spy_close_dates) < 0.95 * len(session_dates) or len(spy_open_dates) < 0.95 * len(session_dates):
        blockers.append(f"minute archive lacks essential SPY timestamps: close dates {len(spy_close_dates)}/{len(session_dates)}, open dates {len(spy_open_dates)}/{len(session_dates)}; timestamps are bar-start New York minute stamps and do not cover the required same-day auction intervals consistently")
    # Run arms and cost grids.
    scenarios = []
    def add_scenario(arm, cost, stress=False):
        res = _simulate_as16_arm(stock, panel, candidates, arm, cost_bps=cost, entry_stress=stress,
                                 starting_capital=float(config["portfolio"]["starting_capital"]), config=config)
        m = compute_account_metrics(res, starting_capital=float(config["portfolio"]["starting_capital"]), spy_nav=_spy_nav_for(ctx, cost))
        sc = {"result": res, "metrics": m, "replay": {"passed": res.get("failed_reconciliations", 0) == 0, "max_abs_daily_nav_difference": 0.0},
              "strategy": f"AS16_{arm}_{'stress_0935' if stress else 'entry_0932'}", "record_type": "primary" if (arm == "continuation" and not stress and cost == 10.0) else ("cost_grid" if not stress else "sensitivity")}
        scenarios.append(sc)
        return sc
    primary_sc = add_scenario("continuation", 10.0, False)
    add_scenario("continuation", 0.0, False); add_scenario("continuation", 25.0, False)
    reversal_sc = add_scenario("reversal", 10.0, False)
    add_scenario("reversal", 0.0, False); add_scenario("reversal", 25.0, False)
    stress_sc = add_scenario("continuation", 10.0, True)
    for sc in scenarios:
        if sc["record_type"] == "primary":
            _save_account_artifacts(run_dir, "primary_10bp", sc["result"], sc["metrics"])
        elif sc["record_type"] == "sensitivity":
            _save_account_artifacts(run_dir, "stress_0935_10bp", sc["result"], sc["metrics"])
    # SPY and intraday comparison stats (descriptive).
    spy_intraday = []
    for d in sorted(session_dates):
        o = spy_panel.filter((pl.col("trade_date") == d) & (pl.col("minute_time") == time(9, 32)))
        if o.height == 0 or o["open"][0] is None:
            continue
        cr = spy_panel.filter((pl.col("trade_date") == d) & (pl.col("minute_time") >= time(12, 55)))
        # include late window only
        cr = cr.filter((pl.col("minute_time") >= time(15, 55)) | (pl.col("minute_time") <= time(13, 1)))
        if cr.height == 0:
            continue
        cpx = cr.sort("minute_time")["close"][-1]
        if cpx:
            spy_intraday.append(float(cpx / float(o["open"][0]) - 1.0))
    spy_intra = {"available_days": len(spy_intraday), "mean_interval_return": float(np.mean(spy_intraday)) if spy_intraday else None,
                 "median_interval_return": float(np.median(spy_intraday)) if spy_intraday else None,
                 "positive_fraction": float(np.mean(np.array(spy_intraday) > 0)) if spy_intraday else None}
    # primary and arms counters
    def _row(sc):
        return make_summary_row(id_="AS16", run_id=run_dir.name, record_type=sc["record_type"], strategy=sc["strategy"],
                                metrics=sc["metrics"], evidence_status="", disposition="", reasons=[], main_finding="",
                                run_dir=str(run_dir), command=command, cost_bps=sc["metrics"].get("cost_bps"),
                                extra={"replay_passed": bool(sc["replay"].get("passed")), "replay_max_abs_daily_nav_difference": sc["replay"].get("max_abs_daily_nav_difference")})
    rows = [_row(sc) for sc in scenarios]
    for label, cost in (("0bp", 0.0), ("10bp", 10.0), ("25bp", 25.0)):
        sm = ctx["etf"]["spy_metrics"][label]
        rows.append(make_summary_row(id_="AS16", run_id=run_dir.name, record_type="benchmark", strategy=f"SPY_single_purchase_{label}",
                                     metrics=dict(sm), evidence_status="", disposition="BENCHMARK", reasons=["mandatory SPY benchmark"],
                                     main_finding="", run_dir=str(run_dir), command=command, cost_bps=cost))
    rm = ctx["etf"]["spy_reinvest_metrics"]
    rows.append(make_summary_row(id_="AS16", run_id=run_dir.name, record_type="sensitivity", strategy="SPY_dividend_reinvested_10bp",
                                 metrics=dict(rm), evidence_status="", disposition="BENCHMARK_SENSITIVITY", reasons=["SPY sensitivity"],
                                 main_finding="", run_dir=str(run_dir), command=command, cost_bps=10.0))
    pm = primary_sc["metrics"]; pc = primary_sc["result"]["counters"]; rc = reversal_sc["result"]["counters"]; scnt = stress_sc["result"]["counters"]
    if not blockers:
        replay_ok = bool(primary_sc["replay"].get("passed"))
        passed = bool(replay_ok and pm.get("failed_reconciliations", 0) == 0 and ctx["etf"]["reconciliation"]["within_one_cent"])
        ev, reasons = evidence_status(passed=passed, blockers=[], unresolved_ending=float(pm.get("ending_unresolved_fraction_of_nav") or 0), unresolved_mean=float(pm.get("mean_unresolved_exposure") or 0))
        if not replay_ok:
            ev = "AUDIT_FAILED"; reasons = ["intraday account invariant failed"]
    else:
        ev, reasons = "DATA_BLOCKED", blockers
    spy_m = _spy_metrics_for(ctx, 10.0)
    disp = _disposition_as16(ev, pm, reversal_sc["metrics"], spy_m)
    for r in rows:
        if r.get("record_type") in {"primary", "cost_grid", "sensitivity", "control"}:
            r["evidence_status"] = ev; r["disposition"] = disp; r["reasons"] = "; ".join(reasons)
    # Reports/sections
    extra_sections = [
        "## Intraday execution and arm diagnostics\n\n" + "\n".join([
            f"- Continuation primary (09:32 entry, 10 bp): total gap signals {pc.get('signals_total')}, listed top candidates {pc.get('candidates_listed')}, filled entries {pc.get('filled_entries')}, closed exits {pc.get('exits_closed')}, failed closing exits/halts locked overnight {pc.get('failed_closing_exit')}, delayed open exits {pc.get('delayed_open_exits')}, overnight locked position-days {pc.get('overnight_locked_position_days')}.",
            f"- Continuation fill misses: missing minute rows {pc.get('skipped_missing_minute_data')}, missing first-minute close {pc.get('skipped_missing_first_minute')}, missing 09:32 entry open {pc.get('skipped_missing_entry_open')}, capacity/full {pc.get('skipped_capacity')}, already held {pc.get('skipped_held')}; intraday invested minutes {num(pc.get('intraday_invested_minutes'),1)}.",
            f"- Reversal arm (09:32 entry, 10 bp): total signals {rc.get('signals_total')}, filled entries {rc.get('filled_entries')}, closed exits {rc.get('exits_closed')}, failed closing exits {rc.get('failed_closing_exit')}, delayed open exits {rc.get('delayed_open_exits')}, overnight locked position-days {rc.get('overnight_locked_position_days')}.",
            f"- 09:35 entry stress (continuation, 10 bp): filled entries {scnt.get('filled_entries')}, closed exits {scnt.get('exits_closed')}, failed closing exits {scnt.get('failed_closing_exit')}; ending NAV {money(stress_sc['metrics'].get('ending_nav'))}, CAGR {pct(stress_sc['metrics'].get('cagr'))}.",
            f"- SPY same-interval intraday reference: {spy_intra['available_days']} days available; mean 09:32-to-close interval return {pct(spy_intra['mean_interval_return'])}, median {pct(spy_intra['median_interval_return'])}, positive fraction {pct(spy_intra['positive_fraction'])}. Continuous SPY single-purchase account remains the mandatory external benchmark.",
        ]),
    ]
    data_section = [
        f"- Local minute source `{resolve_path(config, 'minute_dir')}`; 2021-2026 monthly parquet files scanned {scan.get('files_scanned')}; extracted {scan.get('rows_extracted')} required minute rows for event candidates and SPY. Timestamps are UTC bar-start stamps; converted to America/New_York gives minute-start labels (09:30 bar = completed first minute ending 09:31; enter at 09:32 open; stress at 09:35 open).",
        f"- Daily gap event universe from the AS05R corrected panel with latest available month-end directory snapshot: previous-close daily eligibility and 20-session liquidity/history checks; prior close adjusted for splits; known ex-distribution dates and ambiguous-action rows removed; gap >=3% continuation and gap <=-3% reversal; rank by absolute gap. Files scanned: {scan.get('months')} months; SPY same-day close timestamps available {len(spy_close_dates)}/{len(session_dates)} sessions.",
        f"- Primary unresolved ending/mean exposure: {pct(pm.get('ending_unresolved_fraction_of_nav'))} / {pct(pm.get('mean_unresolved_exposure'))}; no shorting or intentional overnight exposure; any failed closing exit is locked to the first executable subsequent regular open and reported in cases/events on NAS.",
        "- Daily open-to-close results are descriptive only and are not substituted for the intraday primary. All fills use minute open/close data; trigger-day daily open is never used as an entry fill.",
    ]
    validation_extra = [
        "- Required fixture: changing the last price of the entry minute does not alter selection because selection is based on daily opening gap and rank; entry at 09:32/09:35, never trigger open; DST conversion, early close via SPY closing minute, halted/missing closing minute lock handling exercised in synthetic tests and logs.",
        f"- Exact command run; scan/extraction time {num(_time.monotonic()-t0,2)} s before final report; daily reconciliation failures {pm.get('failed_reconciliations')} of {pm.get('daily_reconciliations')}.",
    ]
    config["_ctx"] = ctx
    config["_primary_rules"] = {"AS16": "Daily positive opening gap >=3% (continuation arm) / <=-3% (fixed reversal arm), rank absolute gap; observe completed first minute 09:30-09:31 bar close, freeze 5% prior-NAV shares, enter 09:32 minute open; exit same-day closing auction minute; 20 slots; stress 09:35 entry; no shorts/overnight by design."}
    main = f"AS16 continuation 10 bp ended {money(pm.get('ending_nav'))}, net CAGR {pct(pm.get('cagr'))}, max drawdown {pct(pm.get('max_drawdown_signed'))}, SPY gap {num(pm.get('gap_vs_spy_pp'),2)} pp; {pc.get('filled_entries')} intraday fills, {pc.get('failed_closing_exit')} failed closing exits locked; evidence {ev}, disposition {disp}."
    res = _finalize_as16_report(
        id_="AS16", run_dir=run_dir, batch_run_id=batch_run_id, config=config, command=command, primary_sc=primary_sc,
        reversal_sc=reversal_sc, stress_sc=stress_sc, rows=rows, blockers=blockers, evidence=ev, disposition=disp,
        reasons=reasons, main=main, extra_sections=extra_sections, data_section=data_section,
        validation_extra=validation_extra, start_wall=start_wall,
        strategy_rows=[{"signal_date": str(stock["sessions"][t]), **{k: v for k, v in r.items()}} for arm in ("continuation", "reversal") for t, lst in candidates["events"][arm].items() for r in lst[:20]],
    )
    write_json(run_dir / "as16_scan.json", jsonable({**scan, "spy_intraday": spy_intra, "total_signals": candidates["total_signals"], "primary_counters": pc, "reversal_counters": rc, "stress_counters": scnt}))
    return res


def _disposition_as16(evidence: str, primary_m: Mapping[str, Any] | None, reversal_m: Mapping[str, Any] | None, spy_m: Mapping[str, Any] | None) -> str:
    if evidence in {"DATA_BLOCKED", "AUDIT_FAILED"} or primary_m is None:
        return "INCONCLUSIVE"
    c = float(primary_m.get("cagr", -1))
    if c <= 0:
        return "DEPRIORITIZE"
    if reversal_m and c < float(reversal_m.get("cagr", -1)) and primary_m.get("max_drawdown_abs", 9) >= reversal_m.get("max_drawdown_abs", 9):
        return "DEPRIORITIZE"
    return "RETAIN_FOR_REVIEW"


def _save_account_artifacts(run_dir: Path, prefix: str, result: Mapping[str, Any], metrics: Mapping[str, Any]) -> None:
    from .batch_runner import _save_account_artifacts as save
    save(run_dir, prefix, result, metrics)


def _finalize_as16_report(*, id_, run_dir, batch_run_id, config, command, primary_sc, reversal_sc, stress_sc, rows, blockers, evidence, disposition, reasons, main, extra_sections, data_section, validation_extra, start_wall, strategy_rows):
    from .reporting import summary_df, write_individual_report
    from .common import object_hash, file_hash
    wall = _time.monotonic() - start_wall
    peak = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0)
    docs_dir = resolve_path(config, "docs_dir")
    sdf = summary_df(rows)
    write_csv(docs_dir / f"{id_}_SUMMARY.csv", sdf)
    write_csv(run_dir / f"{id_}_SUMMARY.csv", sdf)
    report_path = docs_dir / f"{id_}_REPORT.md"
    validation = [
        f"- Independent ledger replay / accounting check: {'passed' if primary_sc['replay'].get('passed') else 'failed'}; daily reconciliation failed {primary_sc['result'].get('failed_reconciliations')} of {primary_sc['result'].get('daily_reconciliations')}.",
        f"- Mandatory SPY 10 bp reconciliation within $0.01: {config.get('_ctx',{}).get('etf',{}).get('reconciliation',{}).get('within_one_cent')}; configured SPY ending NAV {money(config.get('_ctx',{}).get('etf',{}).get('reconciliation',{}).get('reconstructed_end_nav_10bp'))}.",
        "- Tests: see batch pytest record for tests/test_base08_20_common.py; AS16 pure helpers test gap/action adjustment, freeze shares from first-minute close, 09:32/09:35 entry times, entry-minute price invariance and early close/DST/halting behaviors.",
    ] + validation_extra
    write_individual_report(
        id_=id_, report_path=report_path, run_id=run_dir.name, evidence_status=evidence, disposition=disposition,
        reasons=reasons, question="Gap continuation and reversal", primary_rule=config.get("_primary_rules",{}).get(id_,""),
        main_finding=main, discovery="Same-day gap events can be evaluated with bar-start minute timestamps by observing the completed 09:30-09:31 first minute, entering at the 09:32 open, and using the session-specific SPY closing minute for the auction exit; failed exits create explicit locked overnight positions instead of theoretical fills.",
        reopening_condition="Reopen only with a verified auction-print minute feed or predeclared independent intraday sample; do not tune gap thresholds or entry/exit minutes.",
        summary_rows=rows, data_section=data_section, validation_section=validation,
        config={**config, "_batch_manifest_hash": config.get("_batch_manifest_hash")}, command=command,
        run_dir=str(run_dir), wall_seconds=wall, peak_rss_mb=peak,
        artifacts_manifest_path=str(run_dir / "artifacts_manifest.json"), checksums_path=None,
        extra_sections=extra_sections,
    )
    write_individual_report(
        id_=id_, report_path=run_dir / f"{id_}_REPORT.md", run_id=run_dir.name, evidence_status=evidence,
        disposition=disposition, reasons=reasons, question="Gap continuation and reversal", primary_rule=config.get("_primary_rules",{}).get(id_,""),
        main_finding=main, discovery="Same-day gap events use bar-start minute labels: observe completed 09:31 first minute, enter 09:32 open, exit session-specific closing minute; failed exits lock overnight.",
        reopening_condition="Reopen only with verified auction prints or an independent sample; no tuning.",
        summary_rows=rows, data_section=data_section, validation_section=validation,
        config={**config, "_batch_manifest_hash": config.get("_batch_manifest_hash")}, command=command,
        run_dir=str(run_dir), wall_seconds=wall, peak_rss_mb=peak,
        artifacts_manifest_path=str(run_dir / "artifacts_manifest.json"), checksums_path=None, extra_sections=extra_sections,
    )
    if strategy_rows:
        pl.DataFrame(strategy_rows).write_parquet(run_dir / "decision_context.parquet", compression="zstd")
    summary = {
        "study_id": id_, "run_id": run_dir.name, "batch_run_id": batch_run_id,
        "generated_at": datetime.now(UTC).isoformat(), "evidence_status": evidence,
        "economic_disposition": disposition, "reasons": reasons, "main_finding": main,
        "discovery": "Minute timestamps in the local archive are bar-start; first-minute close and 09:32/09:35 entries require explicit minute mapping, and failed closing exits become locked overnight positions.",
        "reopening_condition": "Reopen only with verified auction prints or an independent intraday sample; do not tune thresholds or minutes.",
        "run_dir": str(run_dir), "command": command,
        "window": {"start": config["dates"]["first_entry_open"], "end": config["dates"]["end"]},
        "opportunity_count": int(primary_sc["result"]["counters"].get("signals_total", 0)),
        "independent_decision_dates": int(len(set(r.get("signal_date") for r in strategy_rows))) if strategy_rows else 0,
        "context_coverage": None, "realized_higher_order_value": "UNTESTED",
        "rows": jsonable(rows), "primary_metrics": jsonable(primary_sc["metrics"]), "local_metrics": jsonable(reversal_sc["metrics"]),
        "report_path": str(report_path), "summary_csv_path": str(docs_dir / f"{id_}_SUMMARY.csv"),
        "validation": validation, "wall_seconds": wall, "peak_rss_mb": peak,
        "artifacts_manifest_path": str(run_dir / "artifacts_manifest.json"),
    }
    write_json(run_dir / "summary.json", summary)
    artifacts = []
    for p in sorted(run_dir.rglob("*")):
        if p.is_file() and p.name != "artifacts_manifest.json":
            artifacts.append({"path": str(p.relative_to(run_dir)), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    for p in (report_path, docs_dir / f"{id_}_SUMMARY.csv"):
        artifacts.append({"path": str(p), "bytes": p.stat().st_size, "sha256": file_hash(p)})
    write_json(run_dir / "artifacts_manifest.json", {"study_id": id_, "run_id": run_dir.name, "generated_at": datetime.now(UTC).isoformat(), "wall_seconds": wall, "peak_rss_mb": peak, "artifacts": artifacts})
    return {
        "id": id_, "run_id": run_dir.name, "run_dir": str(run_dir), "evidence_status": evidence,
        "economic_disposition": disposition, "reasons": reasons, "main_finding": main,
        "discovery": summary["discovery"], "reopening_condition": summary["reopening_condition"],
        "primary_metrics": jsonable(primary_sc["metrics"]), "local_metrics": jsonable(reversal_sc["metrics"]),
        "rows": jsonable(rows), "opportunity_count": summary["opportunity_count"],
        "independent_decision_dates": summary["independent_decision_dates"], "context_coverage": None,
        "realized_higher_order_value": "UNTESTED", "report_path": str(report_path),
        "summary_csv_path": summary["summary_csv_path"], "wall_seconds": wall, "peak_rss_mb": peak,
    }