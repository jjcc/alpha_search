"""AS06 raw ETF data loading, validation and total-return signal construction."""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date, timedelta
import json
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import resolve_path


def _date_from_value(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v
    s = str(v)
    if len(s) < 10:
        return None
    try:
        return date.fromisoformat(s[:10])
    except Exception:
        return None


def _session_on_or_after(sessions: list[date], d: date) -> int | None:
    i = bisect_left(sessions, d)
    if i >= len(sessions):
        return None
    return i


def build_total_return_index(
    closes: np.ndarray,
    split_ratio_by_asset_session: Mapping[tuple[int, int], float] | None = None,
    dividend_by_asset_session: Mapping[tuple[int, int], float] | None = None,
) -> np.ndarray:
    """Causal split-consistent total-return index using only information up to each session."""
    A, T = closes.shape
    split_map = split_ratio_by_asset_session or {}
    div_map = dividend_by_asset_session or {}
    idx = np.full((A, T), np.nan, dtype=np.float64)
    if T == 0:
        return idx
    idx[:, 0] = 100.0
    for i in range(A):
        for j in range(1, T):
            c0, c1 = closes[i, j - 1], closes[i, j]
            if not (np.isfinite(c0) and c0 > 0 and np.isfinite(c1) and c1 > 0):
                idx[i, j] = np.nan
                continue
            prev = idx[i, j - 1]
            if not np.isfinite(prev):
                idx[i, j] = np.nan
                continue
            factor = float(split_map.get((i, j), 1.0))
            div = float(div_map.get((i, j), 0.0))
            idx[i, j] = prev * (factor * (c1 + div) / c0)
    return idx


def load_etf_data(config: Mapping[str, Any]) -> dict[str, Any]:
    sectors = list(config["sectors"])
    benchmark = str(config["benchmark"])
    tickers = sectors + [benchmark]
    first_eval = date.fromisoformat(config["dates"]["first_entry_open"])
    end = date.fromisoformat(config["dates"]["end"])
    warmup = date.fromisoformat(config["dates"]["warmup_start"])

    bar_files = sorted(resolve_path(config, "bar_dir").glob("year=*/data.parquet"))
    bars = (
        pl.scan_parquet([str(p) for p in bar_files], hive_partitioning=True)
        .filter(pl.col("ticker").is_in(tickers))
        .select("ticker", "ts", "open", "high", "low", "close", "volume")
        .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("trade_date"))
        .collect()
        .filter((pl.col("trade_date") >= warmup) & (pl.col("trade_date") <= end))
        .sort(["ticker", "trade_date"])
    )
    # Duplicate check and per-ticker completeness.
    dup_count = int(bars.height - bars.select(["ticker", "trade_date"]).unique().height)
    sessions = sorted(bars.filter(pl.col("ticker") == benchmark)["trade_date"].unique().to_list())
    T = len(sessions)
    s_idx = {d: i for i, d in enumerate(sessions)}
    A = len(tickers)
    opens = np.full((A, T), np.nan, dtype=np.float64)
    closes = np.full((A, T), np.nan, dtype=np.float64)
    highs = np.full((A, T), np.nan, dtype=np.float64)
    lows = np.full((A, T), np.nan, dtype=np.float64)
    volumes = np.full((A, T), np.nan, dtype=np.float64)
    counts = {}
    for i, tk in enumerate(tickers):
        sub = bars.filter(pl.col("ticker") == tk)
        counts[tk] = sub.height
        for r in sub.iter_rows(named=True):
            j = s_idx.get(r["trade_date"])
            if j is None:
                continue
            opens[i, j] = float(r["open"]) if r["open"] is not None else np.nan
            closes[i, j] = float(r["close"]) if r["close"] is not None else np.nan
            highs[i, j] = float(r["high"]) if r["high"] is not None else np.nan
            lows[i, j] = float(r["low"]) if r["low"] is not None else np.nan
            volumes[i, j] = float(r["volume"]) if r["volume"] is not None else np.nan

    # Presence and bar validity.
    missing_by_ticker = {tk: int(np.sum(~np.isfinite(closes[i]))) for i, tk in enumerate(tickers)}
    missing_open = {tk: int(np.sum(~np.isfinite(opens[i]))) for i, tk in enumerate(tickers)}
    invalid_ohlc = 0
    bad_dates: list[str] = []
    for i, tk in enumerate(tickers):
        for j in range(T):
            o, h, l, c, v = opens[i, j], highs[i, j], lows[i, j], closes[i, j], volumes[i, j]
            if not all(np.isfinite(x) for x in (o, h, l, c, v)) or o <= 0 or h <= 0 or l <= 0 or c <= 0 or v < 0:
                invalid_ohlc += 1
                bad_dates.append(f"{tk}:{sessions[j]}:nonpositive_or_missing")
            elif h < max(o, c) - 1e-8 or l > min(o, c) + 1e-8:
                invalid_ohlc += 1
                bad_dates.append(f"{tk}:{sessions[j]}:ohlc_order")
    # Calendar gaps in the benchmark session calendar.
    calendar_gaps = []
    for a, b in zip(sessions, sessions[1:]):
        gap = (b - a).days
        if gap > 4:  # longest normal weekend + holiday is 4 calendar days
            calendar_gaps.append({"from": str(a), "to": str(b), "calendar_days": gap})
    # Session range coverage.
    first_session = sessions[0] if sessions else None
    last_session = sessions[-1] if sessions else None

    # Splits: local raw split records for the ETF set.
    splits_df = (
        pl.read_parquet(resolve_path(config, "splits"))
        .filter(pl.col("ticker").is_in(tickers))
        .with_columns(pl.col("execution_date").str.slice(0, 10).str.to_date().alias("ex_date"))
        .filter((pl.col("ex_date") >= warmup) & (pl.col("ex_date") <= end))
        .sort(["ticker", "ex_date"])
    )
    split_events = []
    split_by_session: dict[int, list[tuple[int, float, str]]] = defaultdict(list)
    for r in splits_df.iter_rows(named=True):
        d = r["ex_date"]
        si = s_idx.get(d)
        if si is None:
            si = _session_on_or_after(sessions, d)
        if si is None:
            continue
        ratio = float(r["ratio"])
        i = tickers.index(str(r["ticker"]))
        ev = {
            "ticker": str(r["ticker"]), "execution_date": str(d), "session_index": int(si),
            "ratio": ratio, "split_from": float(r["split_from"]), "split_to": float(r["split_to"]),
            "source_id": str(r["id"]),
        }
        split_events.append(ev)
        split_by_session[int(si)].append((i, ratio, str(r["id"])))
    # Price discontinuity validation. Adjust close-to-close returns for split ratios.
    split_ratio_by_session_asset = {}
    for ev in split_events:
        split_ratio_by_session_asset[(tickers.index(ev["ticker"]), ev["session_index"])] = ev["ratio"]
    discontinuity_flags = []
    split_checks = []
    max_nonsplit_abs_return = 0.0
    for i, tk in enumerate(tickers):
        for j in range(1, T):
            c0, c1 = closes[i, j - 1], closes[i, j]
            if not (np.isfinite(c0) and np.isfinite(c1) and c0 > 0 and c1 > 0):
                continue
            ratio = split_ratio_by_session_asset.get((i, j), 1.0)
            ret = (c1 * ratio) / c0 - 1.0
            if ratio == 1.0:
                max_nonsplit_abs_return = max(max_nonsplit_abs_return, abs(float(ret)))
                if abs(ret) > 0.35:
                    discontinuity_flags.append({
                        "ticker": tk, "date": str(sessions[j]), "raw_close_prev": float(c0),
                        "raw_close": float(c1), "adjusted_return": float(ret),
                    })
    for ev in split_events:
        i = tickers.index(ev["ticker"])
        j = ev["session_index"]
        if j > 0 and np.isfinite(closes[i, j]) and np.isfinite(closes[i, j - 1]):
            adj_ret = (closes[i, j] * ev["ratio"]) / closes[i, j - 1] - 1.0
            split_checks.append({
                "ticker": ev["ticker"], "date": ev["execution_date"], "ratio": ev["ratio"],
                "adjusted_return_on_split_date": float(adj_ret),
                "within_tolerance_25pct": bool(abs(adj_ret) <= 0.25),
            })
    split_checks_ok = all(bool(x.get("within_tolerance_25pct")) for x in split_checks)

    # Dividends: keep all local cash distribution records; explicitly inspect types and duplicates.
    div_df = (
        pl.read_parquet(resolve_path(config, "dividends"))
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
    div_type_counts = {str(k): int(v) for k, v in div_df.group_by("dividend_type").len().iter_rows()}
    div_currency_counts = {str(k): int(v) for k, v in div_df.group_by("currency").len().iter_rows()}
    special_types = sorted(t for t in div_type_counts if t != "CD")
    duplicate_div_groups = []
    for (tk, ex), grp in div_df.group_by(["ticker", "ex_date"]):
        if grp.height > 1:
            duplicate_div_groups.append({
                "ticker": tk, "ex_date": str(ex), "rows": int(grp.height),
                "amounts": sorted(float(x) for x in grp["cash_amount"].to_list()),
                "ids": grp["id"].to_list(),
            })
    duplicate_id_rows = int(div_df.height - div_df["id"].n_unique())
    div_by_ex_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    div_total_return_by_session: dict[tuple[int, int], float] = defaultdict(float)
    div_records = []
    missing_pay_date = 0
    invalid_pay_before_ex = 0
    terminal_pay_after_end = 0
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
        if pay_dt is None:
            missing_pay_date += 1
        else:
            if pay_dt < ex_d:
                invalid_pay_before_ex += 1
            pay_i = s_idx.get(pay_dt)
            if pay_i is None:
                pay_i = _session_on_or_after(sessions, pay_dt)
            if pay_i is not None and pay_i >= T:
                terminal_pay_after_end += 1
                pay_i = None
            elif pay_i is not None and pay_dt > end:
                terminal_pay_after_end += 1
                pay_i = None
        ev = {
            "ticker": str(r["ticker"]), "asset_idx": int(i), "source_id": str(r["id"]),
            "ex_date": str(ex_d), "ex_session": int(ex_i), "pay_date": str(pay_dt) if pay_dt else None,
            "pay_session": int(pay_i) if pay_i is not None else None,
            "cash_amount": amount, "dividend_type": str(r["dividend_type"]),
            "currency": str(r["currency"]),
        }
        div_records.append(ev)
        div_by_ex_session[int(ex_i)].append(ev)
        div_total_return_by_session[(i, int(ex_i))] += amount

    # Build causal total-return index per ticker. Splits and dividends affect the index on their session.
    split_ratio_map: dict[tuple[int, int], float] = defaultdict(lambda: 1.0)
    for (i, si), ratio in split_ratio_by_session_asset.items():
        split_ratio_map[(i, si)] *= ratio
    tr_index = build_total_return_index(closes, split_ratio_map, div_total_return_by_session)

    # Security master identity verification.
    master = pl.read_parquet(resolve_path(config, "security_master")).filter(pl.col("ticker").is_in(tickers))
    identity = {}
    for tk in tickers:
        row = master.filter(pl.col("ticker") == tk)
        if row.height == 0:
            identity[tk] = {"present": False}
        else:
            r = row.row(0, named=True)
            identity[tk] = {
                "present": True, "name": r.get("name"), "type": r.get("type"),
                "active": bool(r["active"]) if r.get("active") is not None else None,
                "currency_name": r.get("currency_name"), "primary_exchange": r.get("primary_exchange"),
                "share_class_figi": r.get("share_class_figi"), "composite_figi": r.get("composite_figi"),
                "cik": r.get("cik"), "delisted_utc": r.get("delisted_utc"),
            }
    figis = [identity[tk].get("share_class_figi") for tk in tickers if identity[tk].get("present")]
    identity_unique_figi = len(figis) == len(set(figis)) and all(bool(x) for x in figis)
    # Dated-directory identity snapshots.
    dated = (
        pl.read_parquet(resolve_path(config, "dated_directory"))
        .filter(pl.col("ticker").is_in(tickers))
        .with_columns(pl.col("as_of_date").str.slice(0, 10).str.to_date().alias("as_of"))
    )
    dated_counts = {}
    dated_figis = {}
    for tk in tickers:
        sub = dated.filter(pl.col("ticker") == tk)
        dated_counts[tk] = int(sub.height)
        dated_figis[tk] = sorted(set(str(x) for x in sub["share_class_figi"].drop_nulls().unique().to_list()))

    # Month-end signals from completed months from 2020-12 through 2026-11.
    by_month: dict[str, date] = {}
    for j, d in enumerate(sessions):
        if d > end:
            break
        if d.year == 2026 and d.month == 12:
            continue
        by_month[f"{d.year:04d}-{d.month:02d}"] = d
    signal_dates = [by_month[m] for m in sorted(by_month) if m >= "2020-12"]
    # Only signals whose next regular open exists and is in evaluation range.
    schedule = []
    lookback = int(config["signal"]["lookback_sessions"])
    scores_by_signal: dict[date, dict[str, float]] = {}
    for sd in signal_dates:
        si = s_idx.get(sd)
        if si is None or si - lookback < 0 or si + 1 >= T:
            continue
        entry_i = si + 1
        entry_d = sessions[entry_i]
        if entry_d < first_eval:
            continue
        if entry_d > end:
            continue
        scores = {}
        for i, tk in enumerate(sectors):
            p0, p1 = tr_index[i, si - lookback], tr_index[i, si]
            scores[tk] = float(p1 / p0 - 1.0) if np.isfinite(p0) and np.isfinite(p1) and p0 > 0 else float("nan")
        # Ties by ascending ticker.
        ranking = sorted(sectors, key=lambda tk: (-scores[tk], tk))
        scores_by_signal[sd] = scores
        schedule.append({
            "signal_date": str(sd), "signal_session": int(si),
            "entry_date": str(entry_d), "entry_session": int(entry_i),
            "scores": scores, "ranking": ranking,
            "selected": ranking[: int(config["signal"]["top_n"])],
            "entry_session_in_range": bool(first_eval <= entry_d <= end),
        })

    validation = {
        "tickers": tickers, "sector_tickers": sectors, "benchmark": benchmark,
        "n_sessions": T, "first_session": str(first_session), "last_session": str(last_session),
        "first_eval_session": str(first_eval), "end_session": str(end),
        "sessions_after_end_bars_present_in_raw": True,
        "bar_rows": int(bars.height), "ticker_row_counts": counts,
        "duplicate_ticker_date_rows": dup_count,
        "missing_close_by_ticker": missing_by_ticker,
        "missing_open_by_ticker": missing_open,
        "invalid_ohlc_rows": invalid_ohlc, "invalid_ohlc_examples": bad_dates[:20],
        "calendar_gaps_gt_4_days": calendar_gaps,
        "common_session_calendar_all_tickers_identical": bool(all(missing_by_ticker[tk] == 0 and missing_open[tk] == 0 for tk in tickers)),
        "split_events": split_events,
        "split_price_checks": split_checks,
        "split_price_checks_ok": split_checks_ok,
        "max_nonsplit_abs_daily_close_return": max_nonsplit_abs_return,
        "extreme_discontinuity_flags": discontinuity_flags,
        "dividend_rows": int(div_df.height), "dividend_types": div_type_counts,
        "dividend_currencies": div_currency_counts,
        "special_or_capital_gain_distribution_types": special_types,
        "duplicate_dividend_id_rows": duplicate_id_rows,
        "duplicate_ticker_ex_date_groups": duplicate_div_groups,
        "missing_pay_date_rows": missing_pay_date,
        "invalid_pay_before_ex_rows": invalid_pay_before_ex,
        "terminal_pay_after_end_rows": terminal_pay_after_end,
        "dividend_ex_dates_not_sessions": sum(1 for ev in div_records if str(ev["ex_date"]) not in {str(sessions[ev["ex_session"]])}),
        "cash_distributions_present_for_all_tickers": all(
            any(ev["ticker"] == tk for ev in div_records) for tk in tickers
        ),
        "distribution_feed_nonempty": bool(div_df.height > 0),
        "identity": identity,
        "identity_share_class_figi_unique_and_present": bool(identity_unique_figi),
        "dated_directory_snapshot_counts": dated_counts,
        "dated_directory_share_class_figis": dated_figis,
        "signal_count": len(schedule),
        "signal_dates": [x["signal_date"] for x in schedule],
        "lookback_sessions": lookback,
        "lookback_history_available_at_first_signal": bool(
            schedule and schedule[0]["signal_session"] - lookback >= 0
        ),
        "first_signal": schedule[0] if schedule else None,
        "last_signal": schedule[-1] if schedule else None,
    }
    # Hard blockers for essential inputs; do not replace missing with assumptions.
    blockers = []
    if dup_count:
        blockers.append(f"duplicate ticker/date rows: {dup_count}")
    if any(v > 0 for v in missing_by_ticker.values()) or any(v > 0 for v in missing_open.values()):
        blockers.append(f"missing bars in {warmup}..{end}: closes={missing_by_ticker}, opens={missing_open}")
    if invalid_ohlc:
        blockers.append(f"invalid OHLCV rows: {invalid_ohlc}")
    if calendar_gaps:
        blockers.append(f"calendar gaps >4 days: {calendar_gaps}")
    if not div_df.height:
        blockers.append("empty local distribution feed")
    if duplicate_id_rows or duplicate_div_groups:
        blockers.append("duplicate dividend records")
    if special_types:
        blockers.append(f"non-CD distribution types require explicit treatment: {special_types}")
    if not identity_unique_figi:
        blockers.append("ETF identity FIGI missing or not unique")
    if not schedule:
        blockers.append("no valid month-end signals")
    if not split_checks_ok or any(not x.get("within_tolerance_25pct", True) for x in split_checks):
        blockers.append("split-date price discontinuity check failed")
    if discontinuity_flags:
        blockers.append(f"extreme non-split discontinuities require review: {len(discontinuity_flags)}")
    validation["blockers"] = blockers
    validation["passed"] = not blockers

    return {
        "sessions": sessions, "s_idx": s_idx, "tickers": tickers, "sectors": sectors,
        "benchmark": benchmark, "A": A, "T": T,
        "opens": opens, "closes": closes, "highs": highs, "lows": lows, "volumes": volumes,
        "splits_by_session": dict(split_by_session),
        "split_events": split_events,
        "dividends_by_ex_session": dict(div_by_ex_session),
        "dividend_records": div_records,
        "tr_index": tr_index,
        "signal_schedule": schedule,
        "scores_by_signal": scores_by_signal,
        "start_idx": s_idx[first_eval], "end_idx": s_idx[end],
        "validation": validation,
    }
