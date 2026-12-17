"""Load AS05 frozen and AS05R corrected market objects for attribution rows."""
from __future__ import annotations

from bisect import bisect_left
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

import json
import numpy as np
import polars as pl

from .common import load_config, resolve_path
from .data import (
    build_econ_segment_lookup,
    find_as05_cache,
    load_corrected_cache,
    map_old_asset_to_econ_on_date,
)
from .portfolio import (
    DividendEvent,
    MarketDataR,
    SettlementEvent,
    SpinChild,
    SpinEvent,
    SplitEvent,
)


def load_as05_frozen_data(config: Mapping[str, Any]) -> dict[str, Any]:
    run_dir = resolve_path(config, "as05_run_dir")
    cache_dir = find_as05_cache(run_dir)
    sessions = pl.read_parquet(cache_dir / "sessions.parquet").sort("session_no")["trade_date"].to_list()
    assets = pl.read_parquet(cache_dir / "assets.parquet").sort("asset_id")
    opens = np.load(cache_dir / "asset_opens.npy")
    closes = np.load(cache_dir / "asset_closes.npy")
    splits_df = pl.read_parquet(cache_dir / "splits_clean.parquet")
    div_df = pl.read_parquet(cache_dir / "dividends_clean.parquet")
    spins_df = pl.read_parquet(cache_dir / "spinoffs_clean.parquet")
    asset_count = assets.height
    splits_by_session: dict[int, list[SplitEvent]] = {}
    for r in splits_df.iter_rows(named=True):
        if r.get("session_index") is None:
            continue
        a = int(r["asset_id"])
        if a >= asset_count:
            continue
        splits_by_session.setdefault(int(r["session_index"]), []).append(
            SplitEvent(str(r["source_id"]), a, float(r["ratio"]))
        )
    div_by_session: dict[int, list[DividendEvent]] = {}
    for r in div_df.iter_rows(named=True):
        if r.get("ex_session") is None:
            continue
        a = int(r["asset_id"])
        if a >= asset_count:
            continue
        div_by_session.setdefault(int(r["ex_session"]), []).append(
            DividendEvent(str(r["source_id"]), a, float(r["cash_amount"]),
                          int(r["pay_session"]) if r.get("pay_session") is not None else None)
        )
    spins_by_session: dict[int, list[SpinEvent]] = {}
    for r in spins_df.iter_rows(named=True):
        if r.get("ex_session") is None:
            continue
        ch = []
        for c in (json.loads(r["children_json"]) if r.get("children_json") else []):
            if int(c["asset_id"]) >= asset_count:
                continue
            ch.append(SpinChild(int(c["asset_id"]), str(c["ticker"]), float(c["per_share"]), str(c.get("type") or "equity")))
        spins_by_session.setdefault(int(r["ex_session"]), []).append(
            SpinEvent(str(r["event_id"]), int(r["parent_asset"]), float(r["parent_multiplier"]), tuple(ch), str(r["kind"]))
        )
    # Cessation evidence for category classification only (never used for sizing/valuation decisions).
    cessation = np.full(asset_count, len(sessions), dtype=np.int64)
    delist_map = {
        int(r["asset_id"]): r["delist_date"]
        for r in assets.select("asset_id", "delist_date").iter_rows(named=True)
        if r.get("delist_date") is not None
    }
    for a, d in delist_map.items():
        cessation[int(a)] = min(bisect_left(sessions, d), len(sessions))
    tickers = assets["ticker"].to_list()
    market = MarketDataR(
        sessions=sessions, tickers=tickers, opens=opens, closes=closes,
        splits_by_session=splits_by_session, dividends_by_ex_session=div_by_session,
        spins_by_session=spins_by_session, settlement_events_by_session={},
        cessation_session=cessation,
    )
    spy_rows = assets.filter(pl.col("kind") == "benchmark")
    spy_asset = int(spy_rows["asset_id"][0])
    selections = pl.read_parquet(run_dir / "stage_a" / "primary_selections.parquet")
    schedule: dict[date, list[int]] = {}
    for sd in selections["signal_date"].unique().sort().to_list():
        schedule[sd] = [int(x) for x in selections.filter(pl.col("signal_date") == sd).sort("rank")["asset_id"].to_list()]
    return {
        "run_dir": run_dir, "cache_dir": cache_dir, "market": market, "spy_asset": spy_asset,
        "schedule": schedule, "selections": selections, "assets": assets, "sessions": sessions,
    }


def load_corrected_data(config: Mapping[str, Any], cache_dir: Path | None = None) -> dict[str, Any]:
    from .data import build_corrected_dataset
    as05_run_dir = resolve_path(config, "as05_run_dir")
    as05_cache_dir = find_as05_cache(as05_run_dir)
    if cache_dir is not None and (cache_dir / "meta.json").exists():
        loaded = load_corrected_cache(cache_dir)
        return loaded
    loaded = build_corrected_dataset(config, as05_run_dir, as05_cache_dir, cache_dir=cache_dir)
    return loaded


def build_corrected_market(data: Mapping[str, Any]) -> MarketDataR:
    sessions = data["sessions"]
    T = len(sessions)
    splits_by_session: dict[int, list[SplitEvent]] = {}
    for r in data["actions"]["splits_clean"].iter_rows(named=True):
        s = r.get("session_index")
        if s is None:
            continue
        splits_by_session.setdefault(int(s), []).append(
            SplitEvent(str(r["source_id"]), int(r["asset_id"]), float(r["ratio"]))
        )
    div_by_session: dict[int, list[DividendEvent]] = {}
    for r in data["actions"]["dividends_clean"].iter_rows(named=True):
        s = r.get("ex_session")
        if s is None:
            continue
        div_by_session.setdefault(int(s), []).append(
            DividendEvent(str(r["source_id"]), int(r["asset_id"]), float(r["cash_amount"]),
                          int(r["pay_session"]) if r.get("pay_session") is not None else None)
        )
    spins_by_session: dict[int, list[SpinEvent]] = {}
    for r in data["actions"]["spinoffs_clean"].iter_rows(named=True):
        s = r.get("ex_session")
        if s is None:
            continue
        ch = []
        for c in (json.loads(r["children_json"]) if r.get("children_json") else []):
            ch.append(SpinChild(int(c["asset_id"]), str(c["ticker"]), float(c["per_share"]), str(c.get("type") or "equity")))
        spins_by_session.setdefault(int(s), []).append(
            SpinEvent(str(r["event_id"]), int(r["parent_asset"]), float(r["parent_multiplier"]),
                      tuple(ch), str(r["kind"]))
        )
    market = MarketDataR(
        sessions=sessions, tickers=data["tickers"],
        opens=data["opens"], closes=data["closes"],
        splits_by_session=splits_by_session, dividends_by_ex_session=div_by_session,
        spins_by_session=spins_by_session, settlement_events_by_session={},
        cessation_session=data["cessation_session"],
    )
    return market


def mapped_original_schedule(config: Mapping[str, Any], corrected_data: Mapping[str, Any]) -> tuple[dict[date, list[int]], dict[str, Any]]:
    frozen = load_as05_frozen_data(config)
    old_to_econ = corrected_data["old_to_econ"]
    lookup = build_econ_segment_lookup(corrected_data)
    mapped: dict[date, list[int]] = {}
    duplicates = []
    unmapped = []
    date_aware_remaps = []
    for sd, assets in frozen["schedule"].items():
        out = []
        seen = set()
        for a in assets:
            ticker = frozen["market"].tickers[int(a)]
            e = map_old_asset_to_econ_on_date(lookup, old_to_econ, int(a), ticker, sd)
            static_e = old_to_econ.get(int(a))
            if e is None:
                unmapped.append({"signal_date": str(sd), "old_asset_id": int(a), "ticker": ticker})
                continue
            if static_e != e:
                date_aware_remaps.append({
                    "signal_date": str(sd), "old_asset_id": int(a), "ticker": ticker,
                    "static_new_asset_id": int(static_e) if static_e is not None else None,
                    "mapped_new_asset_id": int(e),
                })
            if int(e) in seen:
                duplicates.append({"signal_date": str(sd), "old_asset_id": int(a), "new_asset_id": int(e)})
                continue
            seen.add(int(e))
            out.append(int(e))
        mapped[sd] = out
    return mapped, {
        "duplicate_mappings": duplicates,
        "unmapped_orders": unmapped,
        "date_aware_remaps": date_aware_remaps,
        "date_aware_remap_count": len(date_aware_remaps),
    }
