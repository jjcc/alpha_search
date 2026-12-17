"""Input validation, identity episodes, monthly panel construction and action cleaning.

The AS05 data layer is deliberately explicit: every excluded identity, ambiguous action
and unresolved source gap is reported in the cached panel manifest.  The cache key is
the canonical hash of the public config and the exact input source digests.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, UTC
import hashlib
import json
from pathlib import Path
import shutil
from typing import Any, Mapping

import numpy as np
import polars as pl

from .config import (
    canonical_json,
    dependency_versions,
    file_hash,
    git_state,
    implementation_hash,
    object_hash,
    public_config,
    resolve_path,
    source_manifest,
    write_json,
)


PANEL_VERSION = "as05-panel-v1"


def _stable_expr(ticker: str = "ticker", share: str = "share_class_figi", composite: str = "composite_figi") -> pl.Expr:
    share_nonempty = pl.col(share).is_not_null() & (pl.col(share).cast(pl.String) != "")
    composite_nonempty = pl.col(composite).is_not_null() & (pl.col(composite).cast(pl.String) != "")
    return (
        pl.when(share_nonempty).then(pl.col(share).cast(pl.String))
        .when(composite_nonempty).then(pl.col(composite).cast(pl.String))
        .otherwise(pl.concat_str([pl.lit("T:"), pl.col(ticker).cast(pl.String)]))
        .alias("stable_id")
    )


def _issuer_expr() -> pl.Expr:
    cik_ok = pl.col("cik").is_not_null() & (pl.col("cik").cast(pl.String).str.strip_chars() != "")
    return pl.when(cik_ok).then(pl.col("cik").cast(pl.String)).otherwise(pl.col("stable_id")).alias("issuer_id")


def _date_expr(column: str) -> pl.Expr:
    return pl.col(column).cast(pl.String).str.slice(0, 10).str.to_date(strict=False)


def signal_dates_from_sessions(sessions: list[date], target_start: date, end: date) -> list[date]:
    """Last global session of each completed calendar month in the target window.

    The first signal is the month-end before the first target open (2020-12-31);
    the final partial month containing ``end`` is not a signal date unless
    ``end`` itself is the calendar month-end.
    """
    by_month: dict[str, date] = {}
    for d in sessions:
        if d <= end and d.strftime("%Y-%m") >= "2020-12":
            by_month[d.strftime("%Y-%m")] = d
    end_month = end.strftime("%Y-%m")
    result: list[date] = []
    for month, d in sorted(by_month.items()):
        if month == end_month and not _is_month_end_calendar(end):
            continue
        result.append(d)
    return result


def _is_month_end_calendar(d: date) -> bool:
    from calendar import monthrange

    return d.day == monthrange(d.year, d.month)[1]


def _session_index(sessions: list[date]) -> dict[date, int]:
    return {d: i for i, d in enumerate(sessions)}


def prepare_panel(
    config: Mapping[str, Any],
    run_dir: Path,
    *,
    force_rebuild: bool = False,
) -> tuple[dict[str, Any], Path]:
    """Validate inputs, build the immutable monthly panel cache and return its manifest."""
    manifest = source_manifest(config)
    if any(item.get("missing") for item in manifest["files"]):
        missing = [item for item in manifest["files"] if item.get("missing")]
        raise FileNotFoundError(f"missing AS05 inputs: {missing}")
    manifest_hash = object_hash(manifest["files"])
    config_hash = object_hash(public_config(config))
    fingerprint = object_hash({
        "panel_version": PANEL_VERSION,
        "config_hash": config_hash,
        "manifest_hash": manifest_hash,
    })
    cache_root = run_dir / "cache"
    cache_dir = cache_root / f"panel_{fingerprint[:20]}"
    complete_path = cache_dir / "panel_manifest.json"
    if cache_dir.exists() and complete_path.exists():
        cached = json.loads(complete_path.read_text())
        if cached.get("fingerprint") == fingerprint and cached.get("complete"):
            return cached, cache_dir
        raise RuntimeError(f"immutable panel cache exists with different fingerprint: {cache_dir}")
    if cache_dir.exists() and not complete_path.exists():
        raise RuntimeError(f"incomplete immutable panel cache exists; refusing to overwrite: {cache_dir}")

    cache_root.mkdir(parents=True, exist_ok=True)
    work_dir = cache_root / f".panel_{fingerprint[:20]}_building_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    if work_dir.exists():
        raise FileExistsError(work_dir)
    work_dir.mkdir(parents=True)
    try:
        manifest_out = _build_panel_files(config, work_dir, manifest, manifest_hash, config_hash, fingerprint)
        # Atomic rename makes the cache immutable for future runs.
        work_dir.rename(cache_dir)
        return manifest_out, cache_dir
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise


def _build_panel_files(
    config: Mapping[str, Any],
    cache_dir: Path,
    source: dict[str, Any],
    manifest_hash: str,
    config_hash: str,
    fingerprint: str,
) -> dict[str, Any]:
    repo = Path(config.get("_repo_root", Path.cwd()))
    dates_cfg = config["dates"]
    warmup_start = date.fromisoformat(dates_cfg["warmup_start"])
    target_start = date.fromisoformat(dates_cfg["target_start"])
    first_entry_open = date.fromisoformat(dates_cfg["first_entry_open"])
    end = date.fromisoformat(dates_cfg["end"])

    bar_dir = resolve_path(config, "bar_dir")
    bar_files = sorted(bar_dir.glob("year=*/data.parquet"))
    if not bar_files:
        raise FileNotFoundError(f"no Eroya daily bar files below {bar_dir}")

    dated_raw = pl.read_parquet(resolve_path(config, "dated_directory"))
    dated_raw = dated_raw.with_columns(
        _date_expr("as_of_date").alias("as_of_date")
    )
    security_master = pl.read_parquet(resolve_path(config, "security_master"))
    splits_raw = pl.read_parquet(resolve_path(config, "splits"))
    dividends_raw = pl.read_parquet(resolve_path(config, "dividends"))
    corporate_actions_raw = pl.read_parquet(resolve_path(config, "corporate_actions"))
    coverage_json = json.loads(resolve_path(config, "coverage").read_text())

    # ------------------------------------------------------------------ bars & calendar
    raw = (
        pl.scan_parquet([str(p) for p in bar_files], hive_partitioning=True)
        .select("ticker", "ts", "open", "high", "low", "close", "volume", "year")
        .with_columns(_date_expr("ts").alias("trade_date"))
    )
    # Use the New York trading date derived from the UTC timestamp.
    raw = raw.with_columns(
        pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("trade_date")
    )
    raw = raw.with_columns(
        pl.col("ts").dt.convert_time_zone("America/New_York").dt.hour().alias("_ny_hour"),
        pl.col("ts").dt.convert_time_zone("America/New_York").dt.minute().alias("_ny_minute"),
    )
    window_raw = raw.filter(pl.col("trade_date").is_between(warmup_start, end))
    bar_summary = window_raw.select(
        pl.len().alias("rows"),
        pl.col("ticker").n_unique().alias("tickers"),
        pl.col("trade_date").n_unique().alias("sessions"),
        pl.col("trade_date").min().alias("start"),
        pl.col("trade_date").max().alias("end"),
        (
            pl.col("ticker").is_null()
            | (pl.col("ticker") == "")
            | pl.col("trade_date").is_null()
            | ~pl.col("open").is_finite()
            | ~pl.col("high").is_finite()
            | ~pl.col("low").is_finite()
            | ~pl.col("close").is_finite()
            | ~pl.col("volume").is_finite()
            | (pl.col("open") <= 0)
            | (pl.col("high") <= 0)
            | (pl.col("low") <= 0)
            | (pl.col("close") <= 0)
            | (pl.col("volume") < 0)
        ).sum().alias("invalid_rows"),
        ((pl.col("_ny_hour") != 0) | (pl.col("_ny_minute") != 0)).sum().alias("non_midnight_ny_timestamps"),
    ).collect().to_dicts()[0]
    duplicate_bar_keys = int(
        window_raw.group_by("ticker", "trade_date").len().filter(pl.col("len") > 1).select(pl.len()).collect().item()
    )
    sessions = (
        window_raw.select("trade_date").unique().sort("trade_date").collect()["trade_date"].to_list()
    )
    spy_sessions = (
        window_raw.filter(pl.col("ticker") == "SPY").select("trade_date").unique().sort("trade_date").collect()["trade_date"].to_list()
    )
    sessions_set = set(sessions)
    spy_set = set(spy_sessions)
    if not sessions:
        raise RuntimeError("no sessions in requested date window")
    if sessions[-1] != end:
        raise RuntimeError(f"last available session {sessions[-1]} != configured end {end}")
    s_idx = _session_index(sessions)

    # ------------------------------------------------------------------ episodes from dated directory
    # Only tickers that ever qualify as primary NYSE/Nasdaq common shares are needed
    # for the study; retain all snapshots of those tickers so later symbol reuse is
    # still separated into distinct identity episodes.
    dated_all = dated_raw.filter(pl.col("ticker").is_not_null())
    candidate_tickers_all = sorted(
        dated_all.filter(
            pl.col("security_type").is_in(config["universe"]["security_types"])
            & pl.col("primary_exchange").is_in(config["universe"]["primary_exchanges"])
            & (~pl.col("is_when_issued").fill_null(False))
        )["ticker"].unique().to_list()
    )
    dated = dated_all.filter(pl.col("ticker").is_in(candidate_tickers_all)).sort(["ticker", "as_of_date"])
    # Ticker rows with a duplicated snapshot are ambiguous and flagged.
    dated_dup = dated.group_by(["ticker", "as_of_date"]).len().filter(pl.col("len") > 1)
    dated_duplicate_rows = int(dated_dup.height)
    if dated_duplicate_rows:
        dated = dated.unique(subset=["ticker", "as_of_date"], keep="first", maintain_order=True)

    dated = dated.with_columns(_stable_expr()).with_columns(_issuer_expr())
    snapshot_dates = sorted(dated["as_of_date"].unique().to_list())
    snapshot_ord_map = {d: i for i, d in enumerate(snapshot_dates)}
    dated = dated.with_columns(
        pl.col("as_of_date").replace_strict(snapshot_ord_map, return_dtype=pl.Int32).alias("_snap_ord")
    )
    dated = dated.with_columns(
        (pl.col("stable_id") + pl.lit("|") + pl.col("cik").fill_null("")).alias("_identity_sig")
    ).sort(["ticker", "as_of_date"])
    dated = dated.with_columns(
        pl.col("_snap_ord").shift(1).over("ticker").alias("_prev_ord"),
        pl.col("_identity_sig").shift(1).over("ticker").alias("_prev_sig"),
    )
    dated = dated.with_columns(
        (
            pl.col("_prev_ord").is_null()
            | (pl.col("_snap_ord") != pl.col("_prev_ord") + 1)
            | (pl.col("_identity_sig") != pl.col("_prev_sig"))
        ).cast(pl.Int32).cum_sum().over("ticker").alias("_episode_seq")
    )
    episode_meta = (
        dated.group_by(["ticker", "_episode_seq"])
        .agg(
            pl.col("stable_id").first(),
            pl.col("issuer_id").first(),
            pl.col("name").first().alias("name"),
            pl.col("as_of_date").min().alias("start_date"),
            pl.col("as_of_date").max().alias("last_snapshot_date"),
            pl.col("cik").first(),
            pl.col("share_class_figi").first(),
            pl.col("composite_figi").first(),
            pl.len().alias("snapshot_rows"),
        )
        .sort(["ticker", "start_date"])
        .with_row_index("asset_id")
        .with_columns(pl.col("asset_id").cast(pl.Int32))
    )
    dated = dated.join(
        episode_meta.select("ticker", "_episode_seq", "asset_id"),
        on=["ticker", "_episode_seq"],
        how="left",
        maintain_order="left",
    )
    episode_count = episode_meta.height

    # ------------------------------------------------------------------ extras: SPY + spinoff children
    corporate_actions = corporate_actions_raw.with_columns(_date_expr("ex_date").alias("ex_date"))
    ca_period = corporate_actions.filter(
        pl.col("status").cast(pl.String).str.to_lowercase() == "confirmed"
    ).filter(pl.col("ex_date").is_between(warmup_start, end))
    child_tickers: set[str] = set()
    for row in ca_period.iter_rows(named=True):
        children = json.loads(row["children"]) if row.get("children") else []
        for child in children:
            if child.get("ticker"):
                child_tickers.add(str(child["ticker"]))
    extra_tickers = ["SPY"] + sorted(child_tickers)
    extra_rows = []
    for i, ticker in enumerate(extra_tickers):
        kind = "benchmark" if ticker == "SPY" else "child"
        extra_rows.append({
            "asset_id": episode_count + i,
            "ticker": ticker,
            "kind": kind,
            "stable_id": f"EXTRA:{ticker}",
            "issuer_id": f"EXTRA:{ticker}",
            "cik": None,
            "name": ticker,
            "start_date": warmup_start,
            "last_snapshot_date": None,
            "snapshot_rows": 0,
            "share_class_figi": None,
            "composite_figi": None,
            "delist_date": None,
        })
    assets_meta = episode_meta.with_columns(pl.lit("episode").alias("kind")).select(
        "asset_id", "ticker", "kind", "stable_id", "issuer_id", "cik", "name",
        "start_date", "last_snapshot_date", "snapshot_rows",
    )
    if extra_rows:
        extra_df = pl.DataFrame(extra_rows).select(assets_meta.columns)
        extra_df = extra_df.select([
            pl.col(col).cast(assets_meta.schema[col]) for col in assets_meta.columns
        ])
        assets_meta = pl.concat([assets_meta, extra_df], how="vertical")
    asset_count = assets_meta.height

    # Delisting date from the current/last security master only when the stable identity matches.
    sm = security_master.with_columns(
        _stable_expr(share="share_class_figi", composite="composite_figi")
    ).select(
        "ticker", "stable_id", "type", "active", "delisted_utc", "primary_exchange"
    )
    sm = sm.with_columns(_date_expr("delisted_utc").alias("delist_date"))
    ep_delist = episode_meta.join(sm, on=["ticker", "stable_id"], how="left")
    # If stable_id is a ticker fallback, allow CIK match against master.
    ep_delist = ep_delist.with_columns(
        pl.when(pl.col("stable_id").str.starts_with("T:"))
        .then(pl.lit(None).cast(pl.Date))
        .otherwise(pl.col("delist_date"))
        .alias("delist_date")
    )
    delist_map = {
        int(r["asset_id"]): r["delist_date"]
        for r in ep_delist.select("asset_id", "delist_date").iter_rows(named=True)
    }
    assets_meta = assets_meta.join(
        ep_delist.select("asset_id", "delist_date"), on="asset_id", how="left"
    ).with_columns(
        pl.when(pl.col("kind") == "episode").then(pl.col("delist_date")).otherwise(pl.lit(None).cast(pl.Date)).alias("delist_date")
    )

    # ------------------------------------------------------------------ map bars to episodes and extras
    candidate_tickers = candidate_tickers_all
    episode_tickers = sorted(set(episode_meta["ticker"].unique().to_list()))
    all_bar_tickers = sorted(set(episode_tickers) | set(extra_tickers))
    bars = (
        window_raw.filter(pl.col("ticker").is_in(all_bar_tickers))
        .filter(
            pl.col("ticker").is_not_null()
            & pl.col("trade_date").is_not_null()
            & pl.col("open").is_finite()
            & pl.col("high").is_finite()
            & pl.col("low").is_finite()
            & pl.col("close").is_finite()
            & pl.col("volume").is_finite()
            & (pl.col("open") > 0)
            & (pl.col("high") > 0)
            & (pl.col("low") > 0)
            & (pl.col("close") > 0)
            & (pl.col("volume") >= 0)
        )
        .select("ticker", "trade_date", "open", "high", "low", "close", "volume")
        .collect()
    )
    bars = bars.with_columns(pl.col("trade_date").replace_strict(s_idx, return_dtype=pl.Int32).alias("session_no"))
    bars = bars.sort(["ticker", "trade_date"])
    ep_asof = episode_meta.select("ticker", pl.col("start_date").alias("_ep_start"), "asset_id").sort(["ticker", "_ep_start"])
    bars_ep = bars.join_asof(
        ep_asof,
        left_on="trade_date",
        right_on="_ep_start",
        by="ticker",
        strategy="backward",
        suffix="_ep",
    ).filter(pl.col("asset_id").is_not_null())
    # Apply delist dates: bars on/after the first non-trading date are not part of the listing.
    if assets_meta.height:
        delists = assets_meta.select("asset_id", "delist_date")
        bars_ep = bars_ep.join(delists, on="asset_id", how="left").filter(
            pl.col("delist_date").is_null() | (pl.col("trade_date") < pl.col("delist_date"))
        ).drop("delist_date")
    # Extra assets use raw ticker bars directly.
    bars_extra = bars.filter(pl.col("ticker").is_in(extra_tickers)).join(
        assets_meta.filter(pl.col("kind") != "episode").select("asset_id", "ticker"),
        on="ticker",
        how="left",
    ).filter(pl.col("asset_id").is_not_null())
    bars_all = pl.concat([
        bars_ep.select(["asset_id", "ticker", "trade_date", "session_no", "open", "high", "low", "close", "volume"]),
        bars_extra.select(["asset_id", "ticker", "trade_date", "session_no", "open", "high", "low", "close", "volume"]),
    ], how="vertical")

    both_dup = (
        bars_all.group_by(["asset_id", "session_no"]).len().filter(pl.col("len") > 1)
    )
    if both_dup.height:
        raise RuntimeError(f"duplicate asset-session bars after episode mapping: {both_dup.height}")

    T = len(sessions)
    A = asset_count
    opens = np.full((A, T), np.nan, dtype=np.float64)
    closes = np.full((A, T), np.nan, dtype=np.float64)
    volumes = np.full((A, T), np.nan, dtype=np.float64)
    a_idx = bars_all["asset_id"].to_numpy().astype(np.int64)
    t_idx = bars_all["session_no"].to_numpy().astype(np.int64)
    opens[a_idx, t_idx] = bars_all["open"].to_numpy().astype(np.float64)
    closes[a_idx, t_idx] = bars_all["close"].to_numpy().astype(np.float64)
    volumes[a_idx, t_idx] = bars_all["volume"].to_numpy().astype(np.float64)
    last_bar_session = np.full(A, -1, dtype=np.int32)
    finite_closes = np.isfinite(closes)
    for a in range(A):
        valid = np.flatnonzero(finite_closes[a])
        if len(valid):
            last_bar_session[a] = int(valid[-1])

    # ------------------------------------------------------------------ split cleaning
    splits = splits_raw.with_columns(_date_expr("execution_date").alias("execution_date")).filter(
        pl.col("execution_date").is_between(warmup_start, end)
    )
    splits = splits.with_columns(_date_expr("execution_date").alias("execution_date"))
    ep_asof_map = episode_meta.select("ticker", pl.col("start_date").alias("_ep_start"), "asset_id").sort(["ticker", "_ep_start"])
    splits_ep = splits.join_asof(
        ep_asof_map, left_on="execution_date", right_on="_ep_start", by="ticker", strategy="backward"
    ).filter(pl.col("asset_id").is_not_null())
    # Split rows for extra tickers (unlikely) map to their extra asset.
    extra_map = assets_meta.filter(pl.col("kind") != "episode").select("ticker", "asset_id")
    splits_extra = splits.join(extra_map, on="ticker", how="inner")
    splits_all = pl.concat([
        splits_ep.select(["asset_id", "ticker", "execution_date", "ratio", "id"]),
        splits_extra.select(["asset_id", "ticker", "execution_date", "ratio", "id"]),
    ], how="vertical")
    split_groups = splits_all.group_by(["ticker", "execution_date"]).agg(
        pl.col("ratio").drop_nulls().unique().alias("ratios"),
        pl.col("id").n_unique().alias("ids"),
        pl.len().alias("rows"),
    )
    ambiguous_split_tickers = sorted(
        split_groups.filter(pl.col("ratios").list.len() > 1)["ticker"].unique().to_list()
    )
    # Non-reciprocal/extra duplicate rows are also excluded when ratios disagree.
    splits_clean = splits_all.filter(~pl.col("ticker").is_in(ambiguous_split_tickers))
    splits_clean = splits_clean.sort(["asset_id", "execution_date", "id"]).unique(
        subset=["asset_id", "execution_date"], keep="first", maintain_order=True
    )
    splits_clean = splits_clean.with_columns(
        pl.col("execution_date").replace_strict(s_idx, return_dtype=pl.Int32, default=None).alias("session_index")
    ).with_columns(
        pl.col("session_index").fill_null(
            pl.col("execution_date").map_elements(lambda d: next((i for i, sd in enumerate(sessions) if sd >= d), None), return_dtype=pl.Int32)
        )
    )
    splits_clean = splits_clean.rename({"id": "source_id"}).select(
        "asset_id", "ticker", "execution_date", "session_index", "ratio", "source_id"
    )

    # cumulative split factor per asset/session (product of ratios with execution date <= session)
    cum_split = np.ones((episode_count, T), dtype=np.float64)
    for row in splits_clean.filter(pl.col("asset_id") < episode_count).iter_rows(named=True):
        s = int(row["session_index"]) if row["session_index"] is not None else None
        if s is not None and 0 <= s < T:
            cum_split[int(row["asset_id"]), s:] *= float(row["ratio"])

    # ------------------------------------------------------------------ candidate monthly panel
    signal_dates = signal_dates_from_sessions(sessions, target_start, end)
    signal_set = set(signal_dates)
    dated_signals = dated.filter(pl.col("as_of_date").is_in(signal_set)).sort(
        ["as_of_date", "ticker"]
    )
    universe_cfg = config["universe"]
    liquidity_cfg = config["liquidity"]
    signal_cfg = config["signal"]
    min_close = float(liquidity_cfg["minimum_raw_close"])
    min_adv = float(liquidity_cfg["minimum_adv"])
    min_volume = float(liquidity_cfg["minimum_raw_volume"])
    exclude_tickers = set(universe_cfg.get("exclude_tickers", []))
    signal_frame_parts: list[pl.DataFrame] = []
    exclusion_counts: list[dict[str, Any]] = []
    for signal_date in signal_dates:
        rows = dated_signals.filter(pl.col("as_of_date") == signal_date)
        if rows.is_empty():
            continue
        t = s_idx[signal_date]
        if t < int(signal_cfg["lookback_sessions"]):
            continue
        assets = rows["asset_id"].to_numpy().astype(np.int64)
        n = len(assets)
        window_start = t - int(signal_cfg["lookback_sessions"])
        hist = closes[assets, window_start : t + 1]
        has_253 = np.isfinite(hist).all(axis=1) & (hist > 0).all(axis=1)
        w20 = closes[assets, t - int(liquidity_cfg["adv_sessions"]) + 1 : t + 1]
        v20 = volumes[assets, t - int(liquidity_cfg["adv_sessions"]) + 1 : t + 1]
        adv_ok = np.isfinite(w20).all(axis=1) & np.isfinite(v20).all(axis=1) & (w20 > 0).all(axis=1) & (v20 >= 0).all(axis=1)
        adv20 = np.full(n, np.nan, dtype=np.float64)
        if adv_ok.any():
            adv20[adv_ok] = np.mean(w20[adv_ok] * v20[adv_ok], axis=1)
        close_t = closes[assets, t]
        vol_t = volumes[assets, t]

        def adj_price(offset: int) -> np.ndarray:
            j = t - offset
            return closes[assets, j] * cum_split[assets, j]

        adj_t = adj_price(0)
        adj_21 = adj_price(int(signal_cfg["skip_sessions"]))
        adj_252 = adj_price(int(signal_cfg["lookback_sessions"]))
        adj_63 = adj_price(63)
        adj_126 = adj_price(126)
        with np.errstate(divide="ignore", invalid="ignore"):
            mom_12_1 = adj_21 / adj_252 - 1.0
            mom_6_1 = adj_21 / adj_126 - 1.0
            return_21 = adj_t / adj_21 - 1.0
            return_63 = adj_t / adj_63 - 1.0
            return_126 = adj_t / adj_126 - 1.0
        features_ok = np.isfinite(mom_12_1) & np.isfinite(mom_6_1) & np.isfinite(return_21) & np.isfinite(return_63) & np.isfinite(return_126)

        base = rows.select(
            "ticker", "asset_id", "stable_id", "issuer_id", "security_type", "primary_exchange",
            "is_when_issued", "cik", "name", "as_of_date",
        ).with_columns(
            pl.lit(signal_date).alias("signal_date"),
            pl.Series("close_raw", close_t),
            pl.Series("volume_raw", vol_t),
            pl.Series("avg_dollar_volume_20d", adv20),
            pl.Series("mom_12_1", mom_12_1),
            pl.Series("mom_6_1", mom_6_1),
            pl.Series("return_21", return_21),
            pl.Series("return_63", return_63),
            pl.Series("return_126", return_126),
            pl.Series("has_253_history", has_253),
            pl.Series("adv_20_available", adv_ok),
            pl.Series("features_ok", features_ok),
        )
        base = base.with_columns(
            pl.col("security_type").is_in(universe_cfg["security_types"]).fill_null(False).alias("is_common"),
            pl.col("primary_exchange").is_in(universe_cfg["primary_exchanges"]).fill_null(False).alias("is_primary_exchange"),
            (~pl.col("is_when_issued").fill_null(False)).alias("is_not_when_issued"),
            (~pl.col("ticker").is_in(list(exclude_tickers))).alias("not_excluded_ticker"),
            (~pl.col("ticker").is_in(ambiguous_split_tickers)).alias("not_ambiguous_action"),
        )
        base = base.with_columns(
            (
                pl.col("is_common") & pl.col("is_primary_exchange")
                & pl.col("is_not_when_issued") & pl.col("not_excluded_ticker")
                & pl.col("not_ambiguous_action")
            ).alias("universe_ok")
        )
        # One eligible share class per issuer: highest trailing dollar volume, then stable ID.
        pool = base.filter(pl.col("universe_ok") & pl.col("adv_20_available")).sort(
            ["issuer_id", "avg_dollar_volume_20d", "stable_id", "asset_id"],
            descending=[False, True, False, False],
        ).unique(subset=["issuer_id"], keep="first", maintain_order=True)
        selected_ids = set(int(x) for x in pool["asset_id"].to_list())
        base = base.with_columns(
            pl.col("asset_id").is_in(list(selected_ids)).alias("share_class_selected")
        )
        base = base.with_columns(
            (
                pl.col("universe_ok") & pl.col("share_class_selected")
                & pl.col("has_253_history") & pl.col("features_ok")
                & pl.col("adv_20_available")
                & (pl.col("close_raw").is_finite() & (pl.col("close_raw") >= min_close))
                & (pl.col("volume_raw").is_finite() & (pl.col("volume_raw") > min_volume))
                & (pl.col("avg_dollar_volume_20d").is_finite() & (pl.col("avg_dollar_volume_20d") >= min_adv))
            ).alias("eligible")
        )
        signal_frame_parts.append(base)
        exclusion_counts.append({
            "signal_date": str(signal_date),
            "snapshot_rows": rows.height,
            "unknown_or_other_type": int(base.filter(~pl.col("is_common")).height),
            "non_primary_exchange": int(base.filter(pl.col("is_common") & ~pl.col("is_primary_exchange")).height),
            "when_issued": int(base.filter(pl.col("is_common") & pl.col("is_primary_exchange") & ~pl.col("is_not_when_issued")).height),
            "ambiguous_action_ticker": int(base.filter(~pl.col("not_ambiguous_action")).height),
            "missing_20_session_adv": int(base.filter(pl.col("universe_ok") & ~pl.col("adv_20_available")).height),
            "duplicate_issuer_share_class": int(base.filter(pl.col("universe_ok") & ~pl.col("share_class_selected")).height),
            "missing_253_history": int(base.filter(pl.col("share_class_selected") & ~pl.col("has_253_history")).height),
            "missing_features": int(base.filter(pl.col("share_class_selected") & pl.col("has_253_history") & ~pl.col("features_ok")).height),
            "liquidity_fail": int(base.filter(pl.col("share_class_selected") & pl.col("has_253_history") & pl.col("features_ok") & ~pl.col("eligible")).height),
            "eligible": int(base.filter(pl.col("eligible")).height),
        })
    if not signal_frame_parts:
        raise RuntimeError("no signal dates constructed")
    candidates = pl.concat(signal_frame_parts, how="vertical")
    # Cross-sectional percentile rank of the multi-horizon features among eligible names.
    eligible_count = pl.col("eligible").sum().over("signal_date").cast(pl.Float64)
    candidates = candidates.with_columns([
        (
            pl.when(pl.col("eligible")).then(pl.col(name)).otherwise(None)
            .rank(method="average").over("signal_date").cast(pl.Float64) / eligible_count
        ).alias(f"_pct_{name}")
        for name in ("return_21", "return_63", "return_126", "mom_12_1")
    ]).with_columns(
        pl.when(pl.col("eligible")).then(
            pl.mean_horizontal("_pct_return_21", "_pct_return_63", "_pct_return_126", "_pct_mom_12_1")
        ).otherwise(None).alias("multi_horizon")
    ).drop(["_pct_return_21", "_pct_return_63", "_pct_return_126", "_pct_mom_12_1"])

    # ------------------------------------------------------------------ validate splits on raw bars
    split_validation_rows = []
    for row in splits_clean.filter(pl.col("asset_id") < episode_count).iter_rows(named=True):
        a = int(row["asset_id"])
        ex_s = row["session_index"]
        if ex_s is None or ex_s <= 0 or ex_s >= T:
            continue
        ex_s = int(ex_s)
        prev_close = closes[a, ex_s - 1]
        ex_open = opens[a, ex_s]
        ex_close = closes[a, ex_s]
        ratio = float(row["ratio"])
        if np.isfinite(prev_close) and np.isfinite(ex_open) and ex_open > 0:
            obs_open = prev_close / ex_open
        else:
            obs_open = np.nan
        if np.isfinite(prev_close) and np.isfinite(ex_close) and ex_close > 0:
            obs_close = prev_close / ex_close
        else:
            obs_close = np.nan
        tol = float(config["validation"].get("split_validation_tolerance", 0.35))
        match_open = bool(np.isfinite(obs_open) and abs(obs_open / ratio - 1.0) <= tol)
        match_close = bool(np.isfinite(obs_close) and abs(obs_close / ratio - 1.0) <= tol)
        split_validation_rows.append({
            "event_id": row["source_id"],
            "asset_id": a,
            "ticker": row["ticker"],
            "execution_date": row["execution_date"],
            "ratio": ratio,
            "previous_close": float(prev_close) if np.isfinite(prev_close) else None,
            "ex_open": float(ex_open) if np.isfinite(ex_open) else None,
            "ex_close": float(ex_close) if np.isfinite(ex_close) else None,
            "observed_open_ratio": float(obs_open) if np.isfinite(obs_open) else None,
            "observed_close_ratio": float(obs_close) if np.isfinite(obs_close) else None,
            "match_open": match_open,
            "match_close": match_close,
        })
    split_validation = pl.DataFrame(split_validation_rows) if split_validation_rows else pl.DataFrame()
    if split_validation.height:
        split_match_open = float(split_validation["match_open"].mean())
        split_match_close = float(split_validation["match_close"].mean())
        split_match_either = float((split_validation["match_open"] | split_validation["match_close"]).mean())
    else:
        split_match_open = split_match_close = split_match_either = 0.0

    # ------------------------------------------------------------------ dividends cleaning
    dividends = dividends_raw.with_columns(
        _date_expr("ex_dividend_date").alias("ex_dividend_date"),
        _date_expr("pay_date").alias("pay_date"),
    ).filter(
        pl.col("ex_dividend_date").is_between(warmup_start, end)
        & pl.col("dividend_type").is_in(["CD", "SC"])
        & (pl.col("currency").cast(pl.String) == "USD")
        & pl.col("cash_amount").is_finite() & (pl.col("cash_amount") > 0)
    )
    # Join ticker/date to an episode asset; fall back to extra assets (SPY + children).
    div_ep = dividends.join_asof(
        ep_asof_map, left_on="ex_dividend_date", right_on="_ep_start", by="ticker", strategy="backward"
    ).filter(pl.col("asset_id").is_not_null()).select(
        "id", "ticker", "ex_dividend_date", "pay_date", "cash_amount", "dividend_type", "asset_id"
    )
    extra_div = dividends.join(
        extra_map if extra_map.height else pl.DataFrame(schema={"ticker": pl.String, "asset_id": pl.Int32}),
        on="ticker",
        how="inner",
    ).select("id", "ticker", "ex_dividend_date", "pay_date", "cash_amount", "dividend_type", "asset_id")
    div_all = pl.concat([div_ep, extra_div], how="vertical")
    div_exact_dedup = div_all.group_by(
        ["asset_id", "ticker", "ex_dividend_date", "dividend_type", "cash_amount", "pay_date"]
    ).agg(pl.col("id").first().alias("source_id"), pl.len().alias("exact_duplicate_rows"))
    raw_div_count = div_all.height
    exact_duplicates = int(div_exact_dedup.filter(pl.col("exact_duplicate_rows") > 1).height)
    # Same economics with conflicting pay dates: use the latest pay date (conservative spendable timing).
    div_clean = div_exact_dedup.group_by(
        ["asset_id", "ticker", "ex_dividend_date", "dividend_type", "cash_amount"]
    ).agg(
        pl.col("source_id").first(),
        pl.col("pay_date").max().alias("pay_date"),
        pl.len().alias("pay_date_variants"),
    )
    conflicting_pay_dates = int(div_clean.filter(pl.col("pay_date_variants") > 1).height)
    div_clean = div_clean.with_columns(
        pl.col("ex_dividend_date").replace_strict(s_idx, return_dtype=pl.Int32, default=None).alias("ex_session")
    ).with_columns(
        pl.col("ex_session").fill_null(
            pl.col("ex_dividend_date").map_elements(lambda d: next((i for i, sd in enumerate(sessions) if sd >= d), None), return_dtype=pl.Int32)
        )
    )
    # Effective pay session: first session on/after pay date; missing pay date stays an unpaid receivable.
    from bisect import bisect_left

    def pay_session_for(ex_date: date, pay_date: date | None) -> int | None:
        if pay_date is None:
            return None
        ex_i = bisect_left(sessions, ex_date)
        if ex_i >= T:
            return None
        pay_i = bisect_left(sessions, pay_date)
        if pay_i >= T:
            return None
        if pay_i <= ex_i:
            pay_i = ex_i + 1
        return pay_i if pay_i < T else None

    pay_sessions = [
        pay_session_for(r["ex_dividend_date"], r["pay_date"])
        for r in div_clean.select("ex_dividend_date", "pay_date").iter_rows(named=True)
    ]
    div_clean = div_clean.with_columns(
        pl.Series("pay_session", pay_sessions, dtype=pl.Int32)
    ).with_columns(
        (pl.col("pay_date").is_null()).alias("missing_pay_date"),
        (pl.col("pay_date").is_not_null() & (pl.col("pay_date") <= pl.col("ex_dividend_date"))).alias("invalid_pay_before_ex"),
    )
    div_clean = div_clean.select(
        "asset_id", "ticker", "source_id", "ex_dividend_date", "pay_date", "cash_amount",
        "dividend_type", "ex_session", "pay_session", "missing_pay_date", "invalid_pay_before_ex",
        "pay_date_variants",
    ).sort(["ex_session", "asset_id"])

    # ------------------------------------------------------------------ confirmed spinoffs / distributions
    spin_rows: list[dict[str, Any]] = []
    # Include confirmed actions even if the parent ticker belongs to an episode.
    for row in ca_period.sort("ex_date").iter_rows(named=True):
        parent_ticker = row["ticker"]
        parent_match = episode_meta.filter(pl.col("ticker") == parent_ticker).filter(
            pl.col("start_date") <= row["ex_date"]
        ).sort("start_date")
        if parent_match.is_empty():
            continue
        parent_asset = int(parent_match["asset_id"][-1])
        children = json.loads(row["children"]) if row.get("children") else []
        child_list = []
        for child in children:
            child_ticker = child.get("ticker")
            if not child_ticker:
                continue
            match = assets_meta.filter(pl.col("ticker") == child_ticker).filter(pl.col("kind") != "episode")
            if match.is_empty():
                continue
            child_list.append({
                "ticker": child_ticker,
                "asset_id": int(match["asset_id"][0]),
                "per_share": float(child.get("per_share", 0.0)),
                "type": child.get("type"),
            })
        spin_rows.append({
            "event_id": row["event_id"],
            "parent_asset": parent_asset,
            "parent_ticker": parent_ticker,
            "ex_date": row["ex_date"],
            "ex_session": s_idx.get(row["ex_date"]),
            "kind": row["kind"],
            "parent_multiplier": float(row["shares_per_share"]) if row["kind"] == "reverse_split_spinoff" else 1.0,
            "children_json": json.dumps(child_list, sort_keys=True),
            "valuation_status": row.get("valuation_status"),
            "value_ratio": row.get("value_ratio"),
        })
    spinoffs_clean = pl.DataFrame(spin_rows) if spin_rows else pl.DataFrame(
        schema={
            "event_id": pl.String, "parent_asset": pl.Int32, "parent_ticker": pl.String,
            "ex_date": pl.Date, "ex_session": pl.Int32, "kind": pl.String,
            "parent_multiplier": pl.Float64, "children_json": pl.String,
            "valuation_status": pl.String, "value_ratio": pl.Float64,
        }
    )
    if spinoffs_clean.height:
        spinoffs_clean = spinoffs_clean.with_columns(
            pl.col("ex_session").fill_null(
                pl.col("ex_date").map_elements(lambda d: next((i for i, sd in enumerate(sessions) if sd >= d), None), return_dtype=pl.Int32)
            )
        )

    # ------------------------------------------------------------------ validations / coverage
    dated_dates = set(dated["as_of_date"].unique().to_list())
    missing_signal_snapshots = [d for d in signal_dates if d not in dated_dates]
    eligible_counts = candidates.group_by("signal_date").agg(pl.col("eligible").sum().alias("eligible")).sort("signal_date")
    mean_eligible = float(eligible_counts["eligible"].mean()) if eligible_counts.height else 0.0
    min_eligible = int(eligible_counts["eligible"].min()) if eligible_counts.height else 0
    max_eligible = int(eligible_counts["eligible"].max()) if eligible_counts.height else 0
    unknown_type_rows = int(
        dated.filter(
            pl.col("as_of_date").is_in(signal_set)
            & (pl.col("security_type").is_null() | ~pl.col("security_type").is_in(["CS", "ETF", "ADRC", "PFD", "WARRANT", "UNIT", "RIGHT", "ETS", "ETV", "ETN", "INDEX", "ADRP", "ADRR"]))
            & pl.col("primary_exchange").is_in(["XNYS", "XNAS"])
        ).height
    )
    missing_stable_id_rows = int(dated.filter(pl.col("share_class_figi").is_null()).height)
    signal_missing_stable_id = int(
        dated_signals.filter(pl.col("share_class_figi").is_null()).height
    )
    retrieval_dates = sorted(dated.select("retrieved_at_utc").unique()["retrieved_at_utc"].drop_nulls().to_list())
    availability_available_at_utc_nonnull = int(dated["available_at_utc"].is_not_null().sum()) if "available_at_utc" in dated.columns else 0
    bars_ok = bool(
        bar_summary["invalid_rows"] == 0
        and duplicate_bar_keys == 0
        and bar_summary["non_midnight_ny_timestamps"] == 0
        and bar_summary["start"] == date.fromisoformat(config["validation"]["expected_bar_start"])
        and bar_summary["end"] == date.fromisoformat(config["validation"]["expected_bar_end"])
        and sessions_set == spy_set
    )
    snapshot_ok = bool(
        not missing_signal_snapshots
        and len(signal_dates) >= int(config["validation"]["minimum_signal_dates"])
        and mean_eligible >= float(config["validation"]["minimum_eligible_names"])
        and dated_duplicate_rows == 0
    )
    validation = {
        "config_hash": config_hash,
        "manifest_hash": manifest_hash,
        "implementation_hash": implementation_hash(),
        "panel_version": PANEL_VERSION,
        "git": git_state(repo),
        "dependencies": dependency_versions(),
        "source_manifest": source,
        "dates": {
            "warmup_start": str(warmup_start),
            "target_start": str(target_start),
            "first_entry_open": str(first_entry_open),
            "end": str(end),
            "first_session": str(sessions[0]),
            "last_session": str(sessions[-1]),
            "signal_dates": [str(d) for d in signal_dates],
            "signal_date_count": len(signal_dates),
        },
        "bars": {
            **{k: (str(v) if isinstance(v, date) else v) for k, v in bar_summary.items()},
            "duplicate_ticker_dates": duplicate_bar_keys,
            "spy_sessions": len(spy_sessions),
            "union_sessions_match_spy": sessions_set == spy_set,
            "union_sessions_not_spy": len(sessions_set - spy_set),
            "spy_sessions_not_union": len(spy_set - sessions_set),
            "bar_files": [str(p) for p in bar_files],
            "raw_price_semantics": "unadjusted OHLCV day bars; New York session date from UTC ts",
        },
        "identity": {
            "dated_rows": dated_raw.height,
            "dated_unique_tickers": dated_raw["ticker"].n_unique(),
            "snapshots": len(snapshot_dates),
            "snapshot_start": str(snapshot_dates[0]),
            "snapshot_end": str(snapshot_dates[-1]),
            "episodes": episode_count,
            "assets_total": asset_count,
            "extra_assets": extra_tickers,
            "duplicate_snapshot_ticker_rows": dated_duplicate_rows,
            "ambiguous_split_tickers": ambiguous_split_tickers,
            "missing_share_class_figi_rows": missing_stable_id_rows,
            "signal_rows_missing_share_class_figi": signal_missing_stable_id,
            "retrieval_dates": retrieval_dates,
            "available_at_utc_nonnull_rows": availability_available_at_utc_nonnull,
            "historical_availability_caveat": (
                "dated_directory rows carry as_of_date from the vendor directory query but were retrieved on "
                "2026-12-07; available_at_utc is null. This is a dated vendor backfill, not a contemporaneous snapshot."
            ),
            "unknown_classification_rows_primary_exchange": unknown_type_rows,
            "ticker_reuse_episodes": int(
                episode_meta.group_by("ticker").len().filter(pl.col("len") > 1).height
            ),
        },
        "universe": {
            "signal_dates": len(signal_dates),
            "missing_signal_snapshots": [str(d) for d in missing_signal_snapshots],
            "mean_eligible": mean_eligible,
            "min_eligible": min_eligible,
            "max_eligible": max_eligible,
            "signal_counts": [
                {"signal_date": str(r["signal_date"]), "eligible": int(r["eligible"]), **{k: v for k, v in r.items() if k not in {"signal_date", "eligible"}}}
                for r in exclusion_counts
            ],
        },
        "splits": {
            "raw_rows_in_window": splits.height,
            "clean_events": splits_clean.height,
            "ambiguous_tickers_excluded": ambiguous_split_tickers,
            "ambiguous_event_count": int(split_groups.filter(pl.col("ratios").list.len() > 1).height),
            "validation_sample": split_validation.height,
            "match_open_fraction": split_match_open,
            "match_close_fraction": split_match_close,
            "match_either_fraction": split_match_either,
            "known_examples": {
                t: [
                    {
                        "execution_date": str(r["execution_date"]),
                        "ratio": float(r["ratio"]),
                    }
                    for r in splits_clean.filter(pl.col("ticker") == t).sort("execution_date").iter_rows(named=True)
                ]
                for t in ("AAPL", "NVDA")
            },
        },
        "dividends": {
            "raw_rows_in_window_usd_cash": raw_div_count,
            "clean_events": div_clean.height,
            "exact_duplicate_rows_deduped": exact_duplicates,
            "conflicting_pay_date_groups": conflicting_pay_dates,
            "missing_pay_date_events": int(div_clean["missing_pay_date"].sum()),
            "invalid_pay_before_ex_events": int(div_clean["invalid_pay_before_ex"].sum()),
            "treatment": "exact economic duplicates deduplicated; conflicting pay dates use latest date; missing pay dates remain unpaid receivables; pay<=ex shifted to next session",
        },
        "corporate_actions": {
            "confirmed_events_used": spinoffs_clean.height,
            "tickers_scanned_in_source": coverage_json.get("corporate_actions", {}).get("universe", []),
            "source_complete_for_all_tickers": False,
            "source_note": "corporate_actions is option-contract evidence for a bounded ticker universe; unknown distribution gaps are carried as price moves and terminal events as unresolved",
            "known_gaps": coverage_json.get("known_gaps", []),
        },
        "gates": {
            "bars_ok": bars_ok,
            "snapshots_ok": snapshot_ok,
            "split_semantics_ok": split_match_either >= float(config["validation"].get("split_validation_min_match_fraction", 0.0)),
            "spy_full_calendar": sessions_set == spy_set,
            "unique_keys": duplicate_bar_keys == 0 and dated_duplicate_rows == 0,
            "passed": bool(
                bars_ok
                and snapshot_ok
                and (split_match_either >= float(config["validation"].get("split_validation_min_match_fraction", 0.0)))
                and sessions_set == spy_set
                and duplicate_bar_keys == 0
                and dated_duplicate_rows == 0
            ),
        },
    }
    # ------------------------------------------------------------------ write cache files
    sessions_df = pl.DataFrame({
        "session_no": np.arange(T, dtype=np.int32),
        "trade_date": sessions,
    })
    sessions_df.write_parquet(cache_dir / "sessions.parquet", compression="zstd")
    assets_meta.write_parquet(cache_dir / "assets.parquet", compression="zstd")
    candidates.write_parquet(cache_dir / "monthly_candidates.parquet", compression="zstd")
    splits_clean.write_parquet(cache_dir / "splits_clean.parquet", compression="zstd")
    div_clean.write_parquet(cache_dir / "dividends_clean.parquet", compression="zstd")
    spinoffs_clean.write_parquet(cache_dir / "spinoffs_clean.parquet", compression="zstd")
    if split_validation.height:
        split_validation.write_parquet(cache_dir / "split_validation.parquet", compression="zstd")
    np.save(cache_dir / "asset_opens.npy", opens)
    np.save(cache_dir / "asset_closes.npy", closes)
    np.save(cache_dir / "last_bar_session.npy", last_bar_session)
    write_json(cache_dir / "validation.json", validation)
    file_digests = {}
    for name in (
        "sessions.parquet", "assets.parquet", "monthly_candidates.parquet", "splits_clean.parquet",
        "dividends_clean.parquet", "spinoffs_clean.parquet", "split_validation.parquet",
        "asset_opens.npy", "asset_closes.npy", "last_bar_session.npy", "validation.json",
    ):
        p = cache_dir / name
        if p.exists():
            file_digests[name] = {"bytes": p.stat().st_size, "sha256": file_hash(p)}
    manifest_out = {
        "fingerprint": fingerprint,
        "panel_version": PANEL_VERSION,
        "complete": True,
        "built_at": datetime.now(UTC).isoformat(),
        "config_hash": config_hash,
        "manifest_hash": manifest_hash,
        "implementation_hash": implementation_hash(),
        "sessions": T,
        "assets": A,
        "episodes": episode_count,
        "signal_dates": [str(d) for d in signal_dates],
        "files": file_digests,
        "validation_gates": validation["gates"],
        "source_manifest": source,
        "validation_summary": {
            "bars": validation["bars"],
            "identity": validation["identity"],
            "universe": {k: v for k, v in validation["universe"].items() if k != "signal_counts"},
            "splits": validation["splits"],
            "dividends": validation["dividends"],
            "corporate_actions": validation["corporate_actions"],
        },
    }
    write_json(cache_dir / "panel_manifest.json", manifest_out)
    validation["panel_manifest_hash"] = object_hash(manifest_out["files"])
    write_json(cache_dir / "validation.json", validation)
    return manifest_out
