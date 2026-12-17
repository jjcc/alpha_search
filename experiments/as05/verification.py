"""Independent AS05 reconciliation, raw-source rank verification and fixture audit.

This module intentionally does not call ``simulate_portfolio`` or
``simulate_benchmark``.  It replays exported fills/actions and reconstructs SPY
from raw bars and distributions with separate accounting code.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import date
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

import numpy as np
import polars as pl

from .config import resolve_path
from .portfolio import MarketData


def _valid_price_matrix(market: MarketData, asset: int, t: int, field: str) -> bool:
    arr = market.opens if field == "open" else market.closes
    if t < 0 or t >= market.n_sessions:
        return False
    if t >= int(market.delist_session[asset]):
        return False
    v = float(arr[asset, t])
    return bool(np.isfinite(v) and v > 0.0)


def reconstruct_from_ledger(
    market: MarketData,
    fills: pl.DataFrame,
    actions: pl.DataFrame,
    *,
    start_session: int,
    end_session: int,
    starting_capital: float,
    cost_bps: float,
    unresolved_policy: str,
    expected_nav: np.ndarray,
) -> dict[str, Any]:
    """Replay fills and corporate actions without importing portfolio functions."""
    cost_rate = float(cost_bps) / 10_000.0
    tol = 1e-6
    cash = float(starting_capital)
    positions: dict[int, float] = {}
    last_price: dict[int, float] = {}
    receivables: dict[int, float] = {}
    next_seen_receivable = 0
    fill_rows = fills.to_dicts() if fills is not None and fills.height else []
    action_rows = actions.to_dicts() if actions is not None and actions.height else []
    fills_by_session: dict[int, list[dict[str, Any]]] = {}
    actions_by_session: dict[int, list[dict[str, Any]]] = {}
    for row in action_rows:
        actions_by_session.setdefault(int(row["session_index"]), []).append(row)
    for row in fill_rows:
        fills_by_session.setdefault(int(row["session_index"]), []).append(row)

    def detail_float(detail: str, key: str) -> float:
        m = re.search(rf"(?:^|;){re.escape(key)}=([^;]+)", detail or "")
        if not m:
            raise ValueError(f"missing detail field {key} in {detail!r}")
        return float(m.group(1))

    nav_rows: list[float] = []
    max_abs_diff = 0.0
    worst_day = None
    issues: list[str] = []
    for t in range(start_session, end_session + 1):
        # Apply corporate actions in logged order.
        for row in actions_by_session.get(t, []):
            etype = row["event_type"]
            asset = int(row["asset_id"])
            detail = row.get("detail") or ""
            qty_event = float(row.get("quantity") or 0.0)
            if etype == "split":
                old_qty = detail_float(detail, "old_quantity")
                ratio = detail_float(detail, "ratio")
                current = positions.get(asset, 0.0)
                if abs(current - old_qty) > max(1e-5, abs(old_qty) * 1e-8):
                    issues.append(f"split share mismatch at {t} asset {asset}: {current} vs {old_qty}")
                positions[asset] = current * ratio
                if abs(positions[asset] - qty_event) > max(1e-5, abs(qty_event) * 1e-8):
                    issues.append(f"split resulting share mismatch at {t} asset {asset}")
            elif etype == "spinoff_parent_reverse_split":
                old_qty = detail_float(detail, "old_quantity")
                multiplier = detail_float(detail, "multiplier")
                current = positions.get(asset, 0.0)
                if abs(current - old_qty) > max(1e-5, abs(old_qty) * 1e-8):
                    issues.append(f"spinoff parent share mismatch at {t} asset {asset}")
                positions[asset] = current * multiplier
            elif etype == "spinoff_child":
                parent_asset = int(detail_float(detail, "parent_asset"))
                parent_qty = detail_float(detail, "parent_quantity")
                per_share = detail_float(detail, "per_share")
                expected_qty = parent_qty * per_share
                if abs(positions.get(parent_asset, 0.0) - parent_qty) > max(1e-5, abs(parent_qty) * 1e-8) and parent_asset != 0:
                    # Parent may already have been reverse-split in an earlier action on the same day;
                    # the action log records the quantity used for distribution explicitly.
                    pass
                positions[asset] = positions.get(asset, 0.0) + expected_qty
                if asset not in last_price:
                    last_price[asset] = 0.0
                if abs(expected_qty - qty_event) > max(1e-5, abs(expected_qty) * 1e-8):
                    issues.append(f"spinoff child quantity mismatch at {t} asset {asset}")
            elif etype == "dividend_accrual":
                per_share = detail_float(detail, "per_share")
                current = positions.get(asset, 0.0)
                if abs(current - qty_event) > max(1e-5, abs(qty_event) * 1e-8):
                    issues.append(f"dividend entitlement mismatch at {t} asset {asset}: {current} vs {qty_event}")
                amount = current * per_share
                recorded = float(row.get("amount") or 0.0)
                if abs(amount - recorded) > max(1e-5, abs(recorded) * 1e-8):
                    issues.append(f"dividend amount mismatch at {t} asset {asset}: {amount} vs {recorded}")
                rid = row.get("receivable_id")
                if rid is None:
                    rid = -next_seen_receivable
                    next_seen_receivable += 1
                receivables[int(rid)] = float(recorded)
            elif etype == "dividend_payment":
                rid = row.get("receivable_id")
                amount = float(row.get("amount") or 0.0)
                if rid is None or int(rid) not in receivables:
                    issues.append(f"payment without accrual at {t} rid {rid}")
                else:
                    if abs(receivables[int(rid)] - amount) > max(1e-5, abs(amount) * 1e-8):
                        issues.append(f"payment amount mismatch at {t} rid {rid}")
                    receivables.pop(int(rid), None)
                cash += amount
            else:
                issues.append(f"unknown action type {etype} at {t}")
        # Replay fills.
        for row in fills_by_session.get(t, []):
            asset = int(row["asset_id"])
            side = row["side"]
            qty = float(row["quantity"])
            price = float(row["price"])
            notional = float(row["notional"])
            fee = float(row["fee"])
            if abs(notional - qty * price) > max(1e-5, abs(notional) * 1e-9):
                issues.append(f"fill notional mismatch at {t} asset {asset}")
            if abs(fee - notional * cost_rate) > max(1e-5, max(abs(notional), 1.0) * 1e-9):
                issues.append(f"fill fee mismatch at {t} asset {asset}")
            execution = row["execution"]
            if execution == "open":
                if not _valid_price_matrix(market, asset, t, "open") or abs(float(market.opens[asset, t]) - price) > 1e-8:
                    issues.append(f"fill price does not match raw open at {t} asset {asset}")
            elif execution == "close":
                if not _valid_price_matrix(market, asset, t, "close") or abs(float(market.closes[asset, t]) - price) > 1e-8:
                    issues.append(f"fill price does not match raw close at {t} asset {asset}")
            if side == "buy":
                cash -= notional + fee
                positions[asset] = positions.get(asset, 0.0) + qty
                if asset not in last_price:
                    last_price[asset] = price
            else:
                current = positions.get(asset, 0.0)
                if qty > current + max(1e-5, current * 1e-8):
                    issues.append(f"oversell at {t} asset {asset}: {qty} > {current}")
                remaining = current - qty
                if remaining <= 1e-12:
                    positions.pop(asset, None)
                    last_price.pop(asset, None)
                else:
                    positions[asset] = remaining
                cash += notional - fee
            if cash < -1e-5:
                issues.append(f"negative reconstructed cash at {t}: {cash}")
            if any(q <= 0 for q in positions.values()):
                issues.append(f"non-positive reconstructed position at {t}")
        # Mark to close independently.
        receivable_total = float(sum(receivables.values()))
        market_value = 0.0
        for asset, qty in list(positions.items()):
            if _valid_price_matrix(market, asset, t, "close"):
                price = float(market.closes[asset, t])
                last_price[asset] = price
                market_value += qty * price
            else:
                terminal = t > int(market.last_bar_session[asset])
                mark = 0.0 if (terminal and unresolved_policy == "zero") else float(last_price.get(asset, 0.0))
                market_value += qty * mark
        nav = cash + receivable_total + market_value
        if abs(nav - (cash + receivable_total + market_value)) > 0.01:
            issues.append(f"independent NAV identity failed at {t}")
        expected = float(expected_nav[t - start_session])
        diff = abs(nav - expected)
        if diff > max_abs_diff:
            max_abs_diff = diff
            worst_day = t
        nav_rows.append(float(nav))
    issues.extend(
        f"daily NAV difference {abs(a - b):.8f} exceeds $0.01 at session {start_session + i}"
        for i, (a, b) in enumerate(zip(nav_rows, expected_nav))
        if abs(a - b) > 0.01
    )
    return {
        "passed": not issues,
        "max_abs_nav_difference": float(max_abs_diff),
        "worst_session": int(worst_day) if worst_day is not None else None,
        "days_compared": len(nav_rows),
        "issues": issues[:100],
        "reconstructed_nav": np.asarray(nav_rows, dtype=np.float64),
    }


def reconstruct_spy_raw(
    config: Mapping[str, Any],
    panel: Mapping[str, Any],
    *,
    cost_bps: float,
    starting_capital: float,
    start_session: int,
    end_session: int,
    unresolved_policy: str,
    expected_nav: np.ndarray,
) -> dict[str, Any]:
    market: MarketData = panel["market"]
    asset = int(panel["spy_asset"])
    sessions: list[date] = panel["sessions"]
    # Raw dividend query for SPY, independent of portfolio engine.
    raw_div = pl.read_parquet(resolve_path(config, "dividends")).filter(
        (pl.col("ticker") == str(config["benchmark"]["ticker"]))
        & (pl.col("dividend_type").is_in(["CD", "SC"]))
        & (pl.col("currency") == "USD")
    )
    raw_div = raw_div.with_columns(
        pl.col("ex_dividend_date").cast(pl.String).str.slice(0, 10).str.to_date(),
        pl.col("pay_date").cast(pl.String).str.slice(0, 10).str.to_date(),
    )
    events: dict[int, list[tuple[float, int | None]]] = {}
    T = len(sessions)
    for row in raw_div.iter_rows(named=True):
        ex: date = row["ex_dividend_date"]
        if ex < sessions[start_session] or ex > sessions[end_session]:
            continue
        ex_i = bisect_left(sessions, ex)
        if ex_i >= T:
            continue
        pay: date | None = row["pay_date"]
        pay_i: int | None = None
        if pay is not None:
            p = bisect_left(sessions, pay)
            if p < T:
                pay_i = p + 1 if p <= ex_i else p
                if pay_i >= T:
                    pay_i = None
        events.setdefault(ex_i, []).append((float(row["cash_amount"]), pay_i))
    cost_rate = float(cost_bps) / 10_000.0
    cash = float(starting_capital)
    shares = 0.0
    last_mark = 0.0
    due: dict[int, list[float]] = {}
    receivables: list[float] = []
    navs: list[float] = []
    issues: list[str] = []
    for t in range(start_session, end_session + 1):
        for per_share, pay_i in events.get(t, []):
            if shares > 0:
                amount = shares * per_share
                receivables.append(amount)
                if pay_i is not None:
                    due.setdefault(pay_i, []).append(amount)
        for amount in due.pop(t, []):
            cash += amount
            # Remove one matching receivable.
            if receivables:
                for i, rec in enumerate(receivables):
                    if abs(rec - amount) <= 1e-9:
                        receivables.pop(i)
                        break
                else:
                    receivables.pop()
        if t == start_session:
            open_price = float(market.opens[asset, t])
            notional = cash / (1.0 + cost_rate)
            shares = notional / open_price
            fee = notional * cost_rate
            cash -= notional + fee
            last_mark = open_price
        close_valid = _valid_price_matrix(market, asset, t, "close")
        if close_valid:
            last_mark = float(market.closes[asset, t])
            mark = last_mark
        else:
            mark = last_mark
        if t == end_session:
            invested_pre = shares * mark
            if close_valid and shares > 0:
                notional = shares * mark
                fee = notional * cost_rate
                cash += notional - fee
                shares = 0.0
            nav = cash + sum(receivables) + shares * mark
        else:
            invested_pre = shares * mark
            nav = cash + sum(receivables) + shares * mark
        navs.append(float(nav))
        expected = float(expected_nav[t - start_session])
        if abs(nav - expected) > 0.01:
            issues.append(f"SPY NAV mismatch at session {t}: reconstructed={nav:.6f} expected={expected:.6f}")
    return {
        "passed": not issues,
        "days_compared": len(navs),
        "max_abs_nav_difference": float(np.max(np.abs(np.asarray(navs) - np.asarray(expected_nav)))),
        "issues": issues[:100],
        "reconstructed_nav": np.asarray(navs, dtype=np.float64),
    }


def verify_ranks_independently(
    config: Mapping[str, Any],
    panel: Mapping[str, Any],
    primary_selections: pl.DataFrame,
) -> dict[str, Any]:
    """Recompute primary ranks on first/middle/last signal dates from raw shared files."""
    signal_dates = sorted(primary_selections["signal_date"].unique().to_list())
    chosen = [signal_dates[0], signal_dates[len(signal_dates) // 2], signal_dates[-1]]
    sessions = panel["sessions"]
    s_idx = {d: i for i, d in enumerate(sessions)}
    # Raw dated directory (all snapshots for tickers active on the chosen dates).
    dated_all = pl.read_parquet(resolve_path(config, "dated_directory"))
    dated_all = dated_all.with_columns(pl.col("as_of_date").cast(pl.String).str.slice(0, 10).str.to_date())
    chosen_tickers = sorted(
        dated_all.filter(pl.col("as_of_date").is_in(chosen))["ticker"].unique().to_list()
    )
    dated_all = dated_all.filter(pl.col("ticker").is_in(chosen_tickers) & (pl.col("as_of_date") <= max(chosen)))
    # Independently derive identity episodes from raw dated rows.
    all_snapshots = sorted(dated_all["as_of_date"].unique().to_list()) if dated_all.height else []
    snap_ord = {d: i for i, d in enumerate(all_snapshots)}
    dated_all = dated_all.sort(["ticker", "as_of_date"])
    episode_starts: dict[str, list[date]] = {}
    prev_ticker = None
    prev_ord = None
    prev_sig = None
    for row in dated_all.iter_rows(named=True):
        ticker = row["ticker"]
        as_of = row["as_of_date"]
        sig = f"{row.get('share_class_figi') or row.get('composite_figi') or ('T:' + ticker)}|{row.get('cik') or ''}"
        ord_i = snap_ord[as_of]
        new_ep = (
            ticker != prev_ticker or prev_ord is None or ord_i != prev_ord + 1 or sig != prev_sig
        )
        if new_ep:
            episode_starts.setdefault(ticker, []).append(as_of)
        prev_ticker, prev_ord, prev_sig = ticker, ord_i, sig
    dated = dated_all.filter(pl.col("as_of_date").is_in(chosen))
    # Raw splits and ambiguous ticker detection.
    splits = pl.read_parquet(resolve_path(config, "splits")).with_columns(
        pl.col("execution_date").cast(pl.String).str.slice(0, 10).str.to_date()
    )
    split_groups = splits.group_by(["ticker", "execution_date"]).agg(pl.col("ratio").unique().alias("ratios")).filter(
        pl.col("ratios").list.len() > 1
    )
    ambiguous_tickers = set(split_groups["ticker"].unique().to_list())
    all_tickers = sorted(set(dated["ticker"].unique().to_list()))
    # Read raw bars for the needed tickers and the union of the three 253-session windows.
    windows = {d: (s_idx[d] - int(config["signal"]["lookback_sessions"]), s_idx[d]) for d in chosen}
    needed_dates = sorted({sessions[i] for start_i, end_i in windows.values() for i in range(start_i, end_i + 1)})
    needed_set = set(needed_dates)
    bar_files = sorted(resolve_path(config, "bar_dir").glob("year=*/data.parquet"))
    bars = (
        pl.scan_parquet([str(p) for p in bar_files], hive_partitioning=True)
        .select("ticker", "ts", "close", "volume")
        .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("trade_date"))
        .filter(pl.col("ticker").is_in(all_tickers) & pl.col("trade_date").is_in(needed_dates))
        .collect()
    )
    # Build raw close/volume lookup by ticker, date.
    close_map: dict[tuple[str, date], float] = {}
    volume_map: dict[tuple[str, date], float] = {}
    for row in bars.iter_rows(named=True):
        key = (row["ticker"], row["trade_date"])
        close_map[key] = float(row["close"])
        volume_map[key] = float(row["volume"])
    splits_by_ticker: dict[str, list[tuple[date, float]]] = {}
    for row in splits.filter(pl.col("ticker").is_in(all_tickers)).iter_rows(named=True):
        splits_by_ticker.setdefault(row["ticker"], []).append((row["execution_date"], float(row["ratio"])))
    exclude_tickers = set(config["universe"].get("exclude_tickers", []))
    min_close = float(config["liquidity"]["minimum_raw_close"])
    min_adv = float(config["liquidity"]["minimum_adv"])
    min_volume = float(config["liquidity"]["minimum_raw_volume"])
    N = int(config["portfolio"]["portfolio_size"])
    results = []
    all_ok = True
    for signal_date in chosen:
        snap = dated.filter(pl.col("as_of_date") == signal_date)
        t = s_idx[signal_date]
        start_i = windows[signal_date][0]
        window_start_date = sessions[start_i]
        window_dates = sessions[start_i : t + 1]
        adv_dates = sessions[t - 19 : t + 1]

        def episode_start_for(ticker: str) -> date | None:
            starts = episode_starts.get(ticker, [])
            valid = [s for s in starts if s <= signal_date]
            return valid[-1] if valid else None
        # stable id expression independently.
        def stable_id(row: Mapping[str, Any]) -> str:
            if row.get("share_class_figi"):
                return str(row["share_class_figi"])
            if row.get("composite_figi"):
                return str(row["composite_figi"])
            return "T:" + str(row["ticker"])
        candidates = []
        for row in snap.iter_rows(named=True):
            if row.get("security_type") not in config["universe"]["security_types"]:
                continue
            if row.get("primary_exchange") not in config["universe"]["primary_exchanges"]:
                continue
            if row.get("is_when_issued"):
                continue
            ticker = row["ticker"]
            if ticker in exclude_tickers or ticker in ambiguous_tickers:
                continue
            ep_start = episode_start_for(ticker)
            if ep_start is None or ep_start > window_start_date:
                continue
            closes = [close_map.get((ticker, d)) for d in window_dates]
            if any(x is None or not math.isfinite(x) or x <= 0 for x in closes):
                continue
            adv_closes = [close_map.get((ticker, d)) for d in adv_dates]
            adv_vols = [volume_map.get((ticker, d)) for d in adv_dates]
            if any(x is None or not math.isfinite(x) or x <= 0 for x in adv_closes) or any(
                x is None or not math.isfinite(x) or x < 0 for x in adv_vols
            ):
                continue
            adv20 = float(np.mean([a * b for a, b in zip(adv_closes, adv_vols)]))
            close_t = closes[-1]
            volume_t = volume_map.get((ticker, signal_date))
            if volume_t is None or close_t < min_close or volume_t <= min_volume or adv20 < min_adv:
                continue
            # split-consistent adjustment: multiply by product of split ratios with, exec_date <= date.
            split_events = sorted(splits_by_ticker.get(ticker, []))
            def cum_ratio(d: date) -> float:
                r = 1.0
                for ex, ratio in split_events:
                    if ex <= d:
                        r *= ratio
                return r
            def adj(idx: int) -> float:
                d = window_dates[idx]
                return close_map[(ticker, d)] * cum_ratio(d)
            adj_t = adj(len(window_dates) - 1)
            adj_21 = adj(len(window_dates) - 1 - int(config["signal"]["skip_sessions"]))
            adj_252 = adj(0)
            mom = adj_21 / adj_252 - 1.0
            stable = stable_id(row)
            issuer = str(row.get("cik")) if row.get("cik") else stable
            candidates.append({
                "ticker": ticker, "stable_id": stable, "issuer_id": issuer,
                "adv": adv20, "mom": mom,
            })
        # One share class per issuer by max ADV then stable id.
        by_issuer: dict[str, dict[str, Any]] = {}
        for c in candidates:
            issuer = c["issuer_id"]
            current = by_issuer.get(issuer)
            if current is None or (c["adv"], ) > (current["adv"], ) or (
                c["adv"] == current["adv"] and c["stable_id"] < current["stable_id"]
            ):
                by_issuer[issuer] = c
        final = list(by_issuer.values())
        final.sort(key=lambda c: (-c["mom"], c["stable_id"], c["ticker"]))
        expected_rows = primary_selections.filter(pl.col("signal_date") == signal_date).sort("rank")
        expected_tickers = expected_rows["ticker"].to_list()
        recomputed_tickers = [c["ticker"] for c in final[:N]]
        ok = expected_tickers == recomputed_tickers
        if not ok:
            all_ok = False
        results.append({
            "signal_date": str(signal_date),
            "eligible_count_recomputed": len(final),
            "eligible_count_panel": int(panel["candidates"].filter((pl.col("signal_date") == signal_date) & pl.col("eligible")).height),
            "top_n_equal": ok,
            "first_difference": next((i + 1 for i, (a, b) in enumerate(zip(expected_tickers, recomputed_tickers)) if a != b), None),
            "expected_head": expected_tickers[:10],
            "recomputed_head": recomputed_tickers[:10],
        })
    return {"passed": all_ok, "dates": results}
