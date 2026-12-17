"""AS05R verified security continuity, economic identities and corrected panel.

The AS05 modules are preserved untouched.  This module rebuilds dated identity
segments from Eroya's dated directory with strict continuity rules: the same
non-null share-class FIGI is the primary continuity key; missing metadata is
inherited only when compatible; skipped snapshots do not break an identity;
ticker reuse and common-CIK-only changes remain separate; and same-share-class
ticker changes are linked only when dated intervals do not overlap, scheduled
sessions are adjacent, and CIK does not conflict.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict, Counter
from dataclasses import dataclass, field
from datetime import date, datetime, UTC, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

import numpy as np
import polars as pl

from .common import (
    canonical_json,
    dependency_versions,
    file_hash,
    git_state,
    implementation_hash,
    load_config,
    object_hash,
    public_config,
    resolve_path,
    source_manifest,
    write_json,
)


def _norm_name(name: str | None) -> str:
    if not name:
        return ""
    s = re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()
    return re.sub(r"\s+", " ", s)


def _date_expr(column: str) -> pl.Expr:
    return pl.col(column).cast(pl.String).str.slice(0, 10).str.to_date(strict=False)


def _session_index(sessions: list[date]) -> dict[date, int]:
    return {d: i for i, d in enumerate(sessions)}


def _next_session_idx(sessions: list[date], d: date) -> int:
    return bisect_left(sessions, d)


def find_as05_cache(as05_run_dir: Path) -> Path:
    candidates = sorted((as05_run_dir / "cache").glob("panel_*"))
    valid = [p for p in candidates if (p / "panel_manifest.json").exists()]
    if len(valid) != 1:
        raise RuntimeError(f"expected one AS05 panel cache below {as05_run_dir}, found {valid}")
    return valid[0]


@dataclass
class Segment:
    segment_id: int
    ticker: str
    first_asof: date
    last_asof: date
    figi: str | None
    composite_figi: str | None
    ciks: list[str]
    names: list[str]
    security_types: set[str]
    exchanges: set[str]
    when_issued: bool
    snapshot_dates: list[date] = field(default_factory=list)
    first_bar: date | None = None
    last_bar: date | None = None
    bar_count: int = 0
    econ_id: int | None = None

    @property
    def cik_primary(self) -> str | None:
        return self.ciks[0] if self.ciks else None

    @property
    def name_primary(self) -> str | None:
        return self.names[0] if self.names else None

    @property
    def identity_stable_id(self) -> str:
        return self.figi or self.composite_figi or f"T:{self.ticker}"


class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self.parent[rb] = ra
            else:
                self.parent[ra] = rb


def build_segments(dated: pl.DataFrame) -> tuple[list[Segment], pl.DataFrame]:
    """Create raw ticker/date identity segments and attach segment_id to dated rows."""
    dated = dated.sort(["ticker", "as_of_date"])
    dated = dated.with_row_index("_row_idx")
    segment_ids = np.full(dated.height, -1, dtype=np.int32)
    segments: list[Segment] = []
    rows = dated.select(
        "_row_idx", "ticker", "as_of_date", "share_class_figi", "composite_figi", "cik",
        "name", "security_type", "primary_exchange", "is_when_issued",
    ).iter_rows(named=True)
    current: Segment | None = None
    last_ticker: str | None = None

    def start_segment(row: Mapping[str, Any], sid: int) -> Segment:
        figi = row["share_class_figi"] or None
        comp = row["composite_figi"] or None
        cik = row["cik"] or None
        name = row["name"]
        return Segment(
            segment_id=sid, ticker=row["ticker"], first_asof=row["as_of_date"],
            last_asof=row["as_of_date"], figi=figi, composite_figi=comp,
            ciks=[cik] if cik else [], names=[name] if name else [],
            security_types={row["security_type"]} if row.get("security_type") else set(),
            exchanges={row["primary_exchange"]} if row.get("primary_exchange") else set(),
            when_issued=bool(row.get("is_when_issued")),
            snapshot_dates=[row["as_of_date"]],
        )

    def add_row(seg: Segment, row: Mapping[str, Any]) -> None:
        seg.last_asof = row["as_of_date"]
        seg.snapshot_dates.append(row["as_of_date"])
        if row["share_class_figi"] and not seg.figi:
            seg.figi = row["share_class_figi"]
        if row["composite_figi"] and not seg.composite_figi:
            seg.composite_figi = row["composite_figi"]
        if row["cik"] and row["cik"] not in seg.ciks:
            seg.ciks.append(row["cik"])
        if row["name"] and row["name"] not in seg.names:
            seg.names.append(row["name"])
        if row.get("security_type"):
            seg.security_types.add(row["security_type"])
        if row.get("primary_exchange"):
            seg.exchanges.add(row["primary_exchange"])
        seg.when_issued = seg.when_issued or bool(row.get("is_when_issued"))

    for row in rows:
        ticker = row["ticker"]
        if current is None or ticker != last_ticker:
            current = start_segment(row, len(segments))
            segments.append(current)
            last_ticker = ticker
        else:
            figi = row["share_class_figi"] or None
            comp = row["composite_figi"] or None
            cik = row["cik"] or None
            name_norm = _norm_name(row["name"])
            seg_name_norm = _norm_name(current.name_primary)
            # Determine whether this snapshot belongs to the current identity segment.
            new_segment = False
            if figi:
                if current.figi:
                    if figi != current.figi:
                        new_segment = True
                else:
                    # A FIGI appears after a null-FIGI prefix: accept only compatible evidence.
                    if current.cik_primary and cik and current.cik_primary != cik:
                        new_segment = True
                    elif seg_name_norm and name_norm and seg_name_norm != name_norm:
                        new_segment = True
            else:
                if current.figi:
                    # Missing metadata snapshot: inherit unless contradictory identity evidence.
                    if current.cik_primary and cik and current.cik_primary != cik and seg_name_norm and name_norm and seg_name_norm != name_norm:
                        new_segment = True
                else:
                    # No share-class FIGI on either side: require same issuer/name evidence.
                    if current.composite_figi and comp and current.composite_figi != comp:
                        new_segment = True
                    elif current.cik_primary and cik and current.cik_primary != cik:
                        # A CIK flip with an unchanged name is metadata flapping; otherwise new identity.
                        new_segment = not (seg_name_norm and name_norm and seg_name_norm == name_norm)
                    elif seg_name_norm and name_norm and seg_name_norm != name_norm:
                        new_segment = True
            if new_segment:
                current = start_segment(row, len(segments))
                segments.append(current)
            else:
                add_row(current, row)
        segment_ids[int(row["_row_idx"])] = current.segment_id

    dated = dated.with_columns(pl.Series("segment_id", segment_ids)).drop("_row_idx")
    return segments, dated


def _raw_bar_runs(bars_ticker_dates: pl.DataFrame, sessions: list[date]) -> pl.DataFrame:
    """Return contiguous bar runs per ticker; a gap of >=20 scheduled sessions starts a run."""
    if bars_ticker_dates.is_empty():
        return bars_ticker_dates
    s_idx = _session_index(sessions)
    x = bars_ticker_dates.select("ticker", "trade_date").unique().sort(["ticker", "trade_date"])
    x = x.with_columns(
        pl.col("trade_date").replace_strict(s_idx, return_dtype=pl.Int32).alias("_sidx")
    ).with_columns(
        pl.col("_sidx").shift(1).over("ticker").alias("_prev")
    ).with_columns(
        (
            pl.col("_prev").is_null()
            | ((pl.col("_sidx") - pl.col("_prev")) >= 20)
        ).cast(pl.Int32).cum_sum().over("ticker").alias("_run_id")
    )
    return x.group_by(["ticker", "_run_id"]).agg(
        pl.col("trade_date").min().alias("run_start"),
        pl.col("trade_date").max().alias("run_end"),
    ).sort(["ticker", "run_start"])


def _segment_bar_ranges(segments: list[Segment], runs: pl.DataFrame, sessions: list[date]) -> list[dict[str, Any]]:
    """Assign raw bar runs to dated identity segments and return date intervals for bar mapping."""
    by_ticker_segments: dict[str, list[Segment]] = defaultdict(list)
    for seg in segments:
        by_ticker_segments[seg.ticker].append(seg)
    for ticker in by_ticker_segments:
        by_ticker_segments[ticker].sort(key=lambda s: s.first_asof)
    runs_by_ticker: dict[str, list[tuple[date, date]]] = defaultdict(list)
    for r in runs.iter_rows(named=True):
        runs_by_ticker[r["ticker"]].append((r["run_start"], r["run_end"]))
    ranges: list[dict[str, Any]] = []
    for ticker, segs in by_ticker_segments.items():
        for run_start, run_end in runs_by_ticker.get(ticker, []):
            overlapping = [
                seg for seg in segs
                if not (run_end < seg.first_asof or run_start > seg.last_asof)
            ]
            if not overlapping:
                # Allow short pre-first-snapshot IPO bars or post-last-snapshot bars within 45 days;
                # more distant reused-ticker bars are intentionally ignored here.
                if run_end < segs[0].first_asof and (segs[0].first_asof - run_end).days <= 45:
                    overlapping = [segs[0]]
                elif run_start > segs[-1].last_asof and (run_start - segs[-1].last_asof).days <= 45:
                    overlapping = [segs[-1]]
                else:
                    continue
            if len(overlapping) == 1:
                seg = overlapping[0]
                ranges.append({
                    "ticker": ticker, "seg_start": run_start, "seg_end": run_end,
                    "segment_id": seg.segment_id,
                })
            else:
                # A continuous ticker bar run crosses one or more dated identity changes:
                # split at the first snapshot date of each later segment.
                overlapping.sort(key=lambda s: s.first_asof)
                boundaries = [overlapping[0].first_asof] + [s.first_asof for s in overlapping[1:]]
                for i, seg in enumerate(overlapping):
                    lo = run_start if i == 0 else boundaries[i]
                    hi = run_end if i == len(overlapping) - 1 else boundaries[i + 1] - timedelta(days=1)
                    if lo <= hi:
                        ranges.append({
                            "ticker": ticker, "seg_start": lo, "seg_end": hi,
                            "segment_id": seg.segment_id,
                        })
    return ranges


def _assign_bars_to_segments(bars: pl.DataFrame, segments: list[Segment], sessions: list[date]) -> tuple[pl.DataFrame, list[dict[str, Any]]]:
    runs = _raw_bar_runs(bars.select("ticker", "trade_date"), sessions)
    ranges = _segment_bar_ranges(segments, runs, sessions)
    if not ranges:
        raise RuntimeError("no segment bar ranges constructed")
    ranges_df = pl.DataFrame(ranges).sort(["ticker", "seg_start"])
    bars_sorted = bars.sort(["ticker", "trade_date"])
    assigned = bars_sorted.join_asof(
        ranges_df,
        left_on="trade_date", right_on="seg_start", by="ticker", strategy="backward",
        suffix="_range",
    ).filter(
        pl.col("segment_id").is_not_null()
        & (pl.col("trade_date") <= pl.col("seg_end"))
    )
    return assigned, ranges


def _match_splits_dividends_actions(
    config: Mapping[str, Any],
    dated: pl.DataFrame,
    segments: list[Segment],
    segment_to_econ: Mapping[int, int],
    extra_map: Mapping[str, int],
    sessions: list[date],
) -> dict[str, Any]:
    T = len(sessions)
    s_idx = _session_index(sessions)
    warmup_start = date.fromisoformat(config["dates"]["warmup_start"])
    end = date.fromisoformat(config["dates"]["end"])
    # Map ticker/date to segment_id via latest segment whose first_asof <= date.
    seg_by_ticker: dict[str, list[Segment]] = defaultdict(list)
    for seg in segments:
        seg_by_ticker[seg.ticker].append(seg)
    for t in seg_by_ticker:
        seg_by_ticker[t].sort(key=lambda s: s.first_asof)

    def econ_for_ticker_date(ticker: str, d: date) -> int | None:
        if ticker in extra_map:
            return int(extra_map[ticker])
        segs = seg_by_ticker.get(ticker)
        if not segs:
            return None
        # A date materially before the first snapshot is not evidence for this listing
        # (it may be a stale split/dividend record for a reused ticker or an earlier issuer).
        if d < segs[0].first_asof - timedelta(days=45):
            return None
        chosen = segs[0]
        for seg in segs:
            if seg.first_asof <= d:
                chosen = seg
            else:
                break
        return segment_to_econ.get(chosen.segment_id)

    # ---------------- splits
    splits = pl.read_parquet(resolve_path(config, "splits")).with_columns(
        _date_expr("execution_date").alias("execution_date")
    ).filter(pl.col("execution_date").is_between(warmup_start, end))
    split_rows_pre = []
    for row in splits.iter_rows(named=True):
        econ = econ_for_ticker_date(row["ticker"], row["execution_date"])
        if econ is None:
            continue
        exec_date = row["execution_date"]
        s = s_idx.get(exec_date)
        if s is None:
            s = _next_session_idx(sessions, exec_date)
        if s >= T:
            continue
        split_rows_pre.append({
            "asset_id": int(econ), "ticker": row["ticker"], "execution_date": exec_date,
            "session_index": int(s), "ratio": float(row["ratio"]), "source_id": str(row["id"]),
        })
    pre_df = pl.DataFrame(split_rows_pre) if split_rows_pre else pl.DataFrame(
        schema={"asset_id": pl.Int32, "ticker": pl.String, "execution_date": pl.Date,
                "session_index": pl.Int32, "ratio": pl.Float64, "source_id": pl.String}
    )
    grp = pre_df.group_by(["ticker", "execution_date"]).agg(pl.col("ratio").unique().alias("ratios"))
    ambiguous_source = sorted(grp.filter(pl.col("ratios").list.len() > 1)["ticker"].unique().to_list())
    ambiguous = set(config["universe"].get("excluded_ambiguous_split_tickers", [])) | set(ambiguous_source)
    split_rows = [r for r in split_rows_pre if r["ticker"] not in ambiguous]
    splits_clean = pl.DataFrame(split_rows) if split_rows else pl.DataFrame(
        schema={"asset_id": pl.Int32, "ticker": pl.String, "execution_date": pl.Date,
                "session_index": pl.Int32, "ratio": pl.Float64, "source_id": pl.String}
    )
    splits_clean = splits_clean.sort(["asset_id", "execution_date", "source_id"]).unique(
        subset=["asset_id", "execution_date"], keep="first", maintain_order=True
    )

    # ---------------- dividends
    divs = pl.read_parquet(resolve_path(config, "dividends")).with_columns(
        _date_expr("ex_dividend_date").alias("ex_dividend_date"),
        _date_expr("pay_date").alias("pay_date"),
    ).filter(
        pl.col("ex_dividend_date").is_between(warmup_start, end)
        & pl.col("dividend_type").is_in(["CD", "SC"])
        & (pl.col("currency").cast(pl.String) == "USD")
        & pl.col("cash_amount").is_finite() & (pl.col("cash_amount") > 0)
    )
    div_rows = []
    for row in divs.iter_rows(named=True):
        econ = econ_for_ticker_date(row["ticker"], row["ex_dividend_date"])
        if econ is None:
            continue
        div_rows.append({
            "asset_id": int(econ), "ticker": row["ticker"], "source_id": str(row["id"]),
            "ex_dividend_date": row["ex_dividend_date"], "pay_date": row["pay_date"],
            "cash_amount": float(row["cash_amount"]), "dividend_type": row["dividend_type"],
        })
    div_all = pl.DataFrame(div_rows) if div_rows else pl.DataFrame(
        schema={"asset_id": pl.Int32, "ticker": pl.String, "source_id": pl.String,
                "ex_dividend_date": pl.Date, "pay_date": pl.Date, "cash_amount": pl.Float64,
                "dividend_type": pl.String}
    )
    div_exact = div_all.group_by(
        ["asset_id", "ticker", "ex_dividend_date", "dividend_type", "cash_amount", "pay_date"]
    ).agg(pl.col("source_id").first().alias("source_id"), pl.len().alias("exact_duplicate_rows"))
    exact_dups = int(div_exact.filter(pl.col("exact_duplicate_rows") > 1).height)
    div_clean = div_exact.group_by(["asset_id", "ticker", "ex_dividend_date", "dividend_type", "cash_amount"]).agg(
        pl.col("source_id").first(), pl.col("pay_date").max().alias("pay_date"), pl.len().alias("pay_date_variants")
    )
    div_clean = div_clean.with_columns(
        pl.col("ex_dividend_date").replace_strict(s_idx, return_dtype=pl.Int32, default=None).alias("ex_session")
    ).with_columns(
        pl.col("ex_session").fill_null(
            pl.col("ex_dividend_date").map_elements(
                lambda d: _next_session_idx(sessions, d) if _next_session_idx(sessions, d) < T else None,
                return_dtype=pl.Int32,
            )
        )
    )

    def pay_session_for(ex_date: date, pay_date: date | None) -> int | None:
        if pay_date is None:
            return None
        ex_i = _next_session_idx(sessions, ex_date)
        if ex_i >= T:
            return None
        pay_i = _next_session_idx(sessions, pay_date)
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
        pl.col("pay_date").is_null().alias("missing_pay_date"),
        (pl.col("pay_date").is_not_null() & (pl.col("pay_date") <= pl.col("ex_dividend_date"))).alias("invalid_pay_before_ex"),
    ).select(
        "asset_id", "ticker", "source_id", "ex_dividend_date", "pay_date", "cash_amount",
        "dividend_type", "ex_session", "pay_session", "missing_pay_date", "invalid_pay_before_ex",
        "pay_date_variants",
    ).sort(["ex_session", "asset_id"])

    # ---------------- confirmed corporate actions (spinoffs / warrant distributions)
    ca = pl.read_parquet(resolve_path(config, "corporate_actions")).with_columns(
        _date_expr("ex_date").alias("ex_date")
    ).filter(
        (pl.col("status").cast(pl.String).str.to_lowercase() == "confirmed")
        & pl.col("ex_date").is_between(warmup_start, end)
    )
    spin_rows = []
    for row in ca.sort("ex_date").iter_rows(named=True):
        econ = econ_for_ticker_date(row["ticker"], row["ex_date"])
        if econ is None:
            continue
        children = json.loads(row["children"]) if row.get("children") else []
        child_list = []
        for child in children:
            ct = child.get("ticker")
            if not ct or ct not in extra_map:
                continue
            child_list.append({
                "ticker": ct, "asset_id": int(extra_map[ct]),
                "per_share": float(child.get("per_share", 0.0)), "type": child.get("type"),
            })
        if not child_list:
            continue
        ex_s = s_idx.get(row["ex_date"])
        if ex_s is None:
            ex_s = _next_session_idx(sessions, row["ex_date"])
        if ex_s >= T:
            continue
        spin_rows.append({
            "event_id": str(row["event_id"]), "parent_asset": int(econ),
            "parent_ticker": row["ticker"], "ex_date": row["ex_date"], "ex_session": int(ex_s),
            "kind": str(row["kind"]),
            "parent_multiplier": float(row["shares_per_share"]) if row["kind"] == "reverse_split_spinoff" else 1.0,
            "children_json": json.dumps(child_list, sort_keys=True),
            "valuation_status": row.get("valuation_status"), "value_ratio": row.get("value_ratio"),
        })
    spinoffs_clean = pl.DataFrame(spin_rows) if spin_rows else pl.DataFrame(
        schema={"event_id": pl.String, "parent_asset": pl.Int32, "parent_ticker": pl.String,
                "ex_date": pl.Date, "ex_session": pl.Int32, "kind": pl.String,
                "parent_multiplier": pl.Float64, "children_json": pl.String,
                "valuation_status": pl.String, "value_ratio": pl.Float64}
    )
    return {
        "splits_clean": splits_clean,
        "dividends_clean": div_clean,
        "spinoffs_clean": spinoffs_clean,
        "split_ambiguous_tickers": sorted(ambiguous),
        "split_ambiguous_source_tickers": ambiguous_source,
        "dividend_exact_duplicates": exact_dups,
    }


def compute_signal_features(
    closes: np.ndarray, volumes: np.ndarray, split_factor: np.ndarray,
    assets: np.ndarray, t: int, *,
    lookback: int = 252, skip: int = 21, mom6_lookback: int = 126, adv_sessions: int = 20,
) -> dict[str, np.ndarray]:
    """Causal close/volume features for one signal session using only columns <= t."""
    assets = np.asarray(assets, dtype=np.int64)
    n = len(assets)
    hist = closes[assets, t - lookback : t + 1]
    has_history = np.isfinite(hist).all(axis=1) & (hist > 0).all(axis=1)
    w20 = closes[assets, t - adv_sessions + 1 : t + 1]
    v20 = volumes[assets, t - adv_sessions + 1 : t + 1]
    adv_ok = np.isfinite(w20).all(axis=1) & np.isfinite(v20).all(axis=1) & (w20 > 0).all(axis=1) & (v20 >= 0).all(axis=1)
    adv20 = np.full(n, np.nan, dtype=np.float64)
    if adv_ok.any():
        adv20[adv_ok] = np.mean(w20[adv_ok] * v20[adv_ok], axis=1)
    close_t = closes[assets, t]
    vol_t = volumes[assets, t]
    def adj(offset: int) -> np.ndarray:
        j = t - offset
        return closes[assets, j] * split_factor[assets, j]
    adj_t, adj_21, adj_252 = adj(0), adj(skip), adj(lookback)
    adj_126 = adj(int(mom6_lookback))
    adj_63 = adj(63)
    with np.errstate(divide="ignore", invalid="ignore"):
        mom_12_1 = adj_21 / adj_252 - 1.0
        mom_6_1 = adj_21 / adj_126 - 1.0
        return_21 = adj_t / adj_21 - 1.0
        return_63 = adj_t / adj_63 - 1.0
        return_126 = adj_t / adj_126 - 1.0
    features_ok = np.isfinite(mom_12_1) & np.isfinite(mom_6_1) & np.isfinite(return_21) & np.isfinite(return_63) & np.isfinite(return_126)
    return {
        "has_253_history": has_history, "avg_dollar_volume_20d": adv20,
        "adv_20_available": adv_ok, "close_raw": close_t, "volume_raw": vol_t,
        "mom_12_1": mom_12_1, "mom_6_1": mom_6_1, "return_21": return_21,
        "return_63": return_63, "return_126": return_126, "features_ok": features_ok,
    }


def verified_continuity_links(segments: list[Segment], sessions: list[date]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], UnionFind]:
    """Union segments only under the frozen verified same-share-class rules."""
    T = len(sessions)
    s_idx = _session_index(sessions)
    uf = UnionFind(max((s.segment_id for s in segments), default=-1) + 1)
    links: list[dict[str, Any]] = []
    rejected_links: list[dict[str, Any]] = []
    figi_groups: dict[str, list[Segment]] = defaultdict(list)
    for seg in segments:
        if seg.figi and seg.figi.startswith("BBG") and seg.bar_count > 0 and ("CS" in seg.security_types):
            figi_groups[seg.figi].append(seg)
    for figi, group in figi_groups.items():
        if len(group) < 2:
            continue
        group_sorted = sorted(group, key=lambda s: (s.first_bar or s.first_asof, s.segment_id))
        for a, b in zip(group_sorted, group_sorted[1:]):
            if a.segment_id == b.segment_id:
                continue
            reason = None
            if a.ticker == b.ticker:
                if not (a.last_bar < b.first_bar):
                    reason = "overlapping_bars"
            else:
                if a.last_bar is None or b.first_bar is None:
                    reason = "missing_bars"
                elif a.last_bar >= b.first_bar:
                    reason = "overlapping_bars"
                elif s_idx[a.last_bar] + 1 >= T or b.first_bar != sessions[s_idx[a.last_bar] + 1]:
                    reason = "non_adjacent_sessions"
                elif not (a.last_asof <= b.first_asof):
                    reason = "overlapping_dated_intervals"
                elif a.cik_primary and b.cik_primary and a.cik_primary != b.cik_primary:
                    reason = "conflicting_cik"
            if reason:
                rejected_links.append({
                    "figi": figi, "old_ticker": a.ticker, "old_segment": a.segment_id,
                    "new_ticker": b.ticker, "new_segment": b.segment_id, "reason": reason,
                    "old_last_bar": str(a.last_bar), "new_first_bar": str(b.first_bar),
                })
                continue
            uf.union(a.segment_id, b.segment_id)
            links.append({
                "event_id": f"continuity:{figi}:{a.ticker}->{b.ticker}:{b.first_bar}",
                "event_class": "verified_same_share_class_ticker_change",
                "old_segment": a.segment_id, "new_segment": b.segment_id,
                "old_ticker": a.ticker, "new_ticker": b.ticker,
                "share_class_figi": figi,
                "cik": a.cik_primary if a.cik_primary == b.cik_primary else (a.cik_primary or b.cik_primary),
                "effective_date": str(b.first_bar), "last_old_trade": str(a.last_bar),
                "terms": "1 share old = 1 share new successor ticker (same share-class FIGI; no overlap, adjacent sessions)",
                "source_reference": "dated_directory.parquet; us-stocks-day-aggs raw bars; security_master.parquet",
                "confidence": "verified_share_class_continuity",
            })
    return links, rejected_links, uf


def build_corrected_dataset(
    config: Mapping[str, Any],
    as05_run_dir: Path,
    as05_cache_dir: Path,
    *,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    dates_cfg = config["dates"]
    warmup_start = date.fromisoformat(dates_cfg["warmup_start"])
    end = date.fromisoformat(dates_cfg["end"])
    sessions_df = pl.read_parquet(as05_cache_dir / "sessions.parquet").sort("session_no")
    sessions = sessions_df["trade_date"].to_list()
    T = len(sessions)
    s_idx = _session_index(sessions)

    dated_raw = pl.read_parquet(resolve_path(config, "dated_directory")).with_columns(
        _date_expr("as_of_date").alias("as_of_date")
    ).filter(pl.col("ticker").is_not_null())
    candidate_tickers = sorted(
        dated_raw.filter(
            pl.col("security_type").is_in(config["universe"]["security_types"])
            & pl.col("primary_exchange").is_in(config["universe"]["primary_exchanges"])
            & (~pl.col("is_when_issued").fill_null(False))
        )["ticker"].unique().to_list()
    )
    dated = dated_raw.filter(pl.col("ticker").is_in(candidate_tickers))
    segments, dated_seg = build_segments(dated)
    print(f"AS05R segments built: {len(segments)}", flush=True)

    # Extra assets: SPY and confirmed spin-off children.
    ca_raw = pl.read_parquet(resolve_path(config, "corporate_actions")).with_columns(
        _date_expr("ex_date").alias("ex_date")
    )
    ca_period = ca_raw.filter(
        (pl.col("status").cast(pl.String).str.to_lowercase() == "confirmed")
        & pl.col("ex_date").is_between(warmup_start, end)
    )
    child_tickers = set()
    for row in ca_period.iter_rows(named=True):
        for child in (json.loads(row["children"]) if row.get("children") else []):
            if child.get("ticker"):
                child_tickers.add(str(child["ticker"]))
    extra_tickers = ["SPY"] + sorted(child_tickers)
    all_load_tickers = sorted(set(candidate_tickers) | set(extra_tickers))

    bar_files = sorted(resolve_path(config, "bar_dir").glob("year=*/data.parquet"))
    bars = (
        pl.scan_parquet([str(p) for p in bar_files], hive_partitioning=True)
        .select("ticker", "ts", "open", "close", "volume")
        .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("trade_date"))
        .filter(
            pl.col("ticker").is_in(all_load_tickers)
            & pl.col("trade_date").is_between(warmup_start, end)
            & pl.col("open").is_finite() & (pl.col("open") > 0)
            & pl.col("close").is_finite() & (pl.col("close") > 0)
            & pl.col("volume").is_finite() & (pl.col("volume") >= 0)
        )
        .collect()
    )
    bars = bars.with_columns(pl.col("trade_date").replace_strict(s_idx, return_dtype=pl.Int32).alias("session_no"))
    cand_bars = bars.filter(pl.col("ticker").is_in(candidate_tickers))
    assigned_bars, bar_ranges = _assign_bars_to_segments(cand_bars, segments, sessions)
    # Segment bar summaries.
    seg_stats = assigned_bars.group_by("segment_id").agg(
        pl.col("trade_date").min().alias("first_bar"),
        pl.col("trade_date").max().alias("last_bar"),
        pl.col("session_no").min().alias("first_session"),
        pl.col("session_no").max().alias("last_session"),
        pl.len().alias("bar_count"),
    )
    stats_map = {int(r["segment_id"]): r for r in seg_stats.iter_rows(named=True)}
    for seg in segments:
        r = stats_map.get(seg.segment_id)
        if r:
            seg.first_bar = r["first_bar"]
            seg.last_bar = r["last_bar"]
            seg.bar_count = int(r["bar_count"])
    print(f"AS05R bars assigned to segments: {assigned_bars.height}", flush=True)

    # ---------------- continuity union-find across segments
    links, rejected_links, uf = verified_continuity_links(segments, sessions)
    seg_by_id = {s.segment_id: s for s in segments}
    figi_groups: dict[str, list[Segment]] = defaultdict(list)
    for seg in segments:
        if seg.figi and seg.figi.startswith("BBG") and seg.bar_count > 0 and ("CS" in seg.security_types):
            figi_groups[seg.figi].append(seg)
    # Build economic IDs.
    roots: dict[int, list[int]] = defaultdict(list)
    for seg in segments:
        roots[uf.find(seg.segment_id)].append(seg.segment_id)
    root_to_econ: dict[int, int] = {}
    ordered_roots = sorted(
        roots, key=lambda r: (min(seg_by_id[s].first_bar or seg_by_id[s].first_asof for s in roots[r]),
                              min(seg_by_id[s].ticker for s in roots[r]), r)
    )
    for i, r in enumerate(ordered_roots):
        root_to_econ[r] = i
    segment_to_econ = {seg.segment_id: root_to_econ[uf.find(seg.segment_id)] for seg in segments}
    for seg in segments:
        seg.econ_id = segment_to_econ[seg.segment_id]
    econ_count = len(ordered_roots)
    econ_members: dict[int, list[Segment]] = defaultdict(list)
    for seg in segments:
        econ_members[seg.econ_id].append(seg)
    for e in econ_members:
        econ_members[e].sort(key=lambda s: (s.first_bar or s.first_asof, s.segment_id))

    # Extra assets after economic assets.
    extra_map = {ticker: econ_count + i for i, ticker in enumerate(extra_tickers)}
    asset_count = econ_count + len(extra_tickers)

    # Attach econ_id to assigned bars.
    assigned_bars = assigned_bars.with_columns(
        pl.col("segment_id").replace_strict(segment_to_econ, return_dtype=pl.Int32).alias("asset_id")
    )
    # Extra asset bars.
    extra_bars = bars.filter(pl.col("ticker").is_in(extra_tickers)).with_columns(
        pl.col("ticker").replace_strict(extra_map, return_dtype=pl.Int32).alias("asset_id")
    )
    # Duplicate asset-session check (economic assets should not have overlapping segments/tickers).
    both_bars = pl.concat([
        assigned_bars.select("asset_id", "session_no", "open", "close", "volume", "ticker", "trade_date"),
        extra_bars.select("asset_id", "session_no", "open", "close", "volume", "ticker", "trade_date"),
    ], how="vertical")
    dup = both_bars.group_by(["asset_id", "session_no"]).len().filter(pl.col("len") > 1)
    if dup.height:
        raise RuntimeError(f"duplicate economic-asset bars after continuity merge: {dup.height}")
    A = asset_count
    opens = np.full((A, T), np.nan, dtype=np.float64)
    closes = np.full((A, T), np.nan, dtype=np.float64)
    volumes = np.full((A, T), np.nan, dtype=np.float64)
    ai = both_bars["asset_id"].to_numpy().astype(np.int64)
    ti = both_bars["session_no"].to_numpy().astype(np.int64)
    opens[ai, ti] = both_bars["open"].to_numpy().astype(np.float64)
    closes[ai, ti] = both_bars["close"].to_numpy().astype(np.float64)
    volumes[ai, ti] = both_bars["volume"].to_numpy().astype(np.float64)
    # Tickers: representative latest/active ticker per economic ID; use first ticker for stable ordering.
    tickers: list[str] = []
    for e in range(econ_count):
        members = econ_members[e]
        tickers.append(members[-1].ticker if members else f"ECON{e}")
    tickers.extend(extra_tickers)

    # Actions mapped to economic IDs.
    actions = _match_splits_dividends_actions(
        config, dated_seg, segments, segment_to_econ, extra_map, sessions
    )

    # Economic asset metadata.
    econ_rows = []
    for e in range(econ_count):
        members = econ_members[e]
        econ_rows.append({
            "asset_id": e, "kind": "economic",
            "ticker": tickers[e],
            "tickers": ",".join(dict.fromkeys(m.ticker for m in members)),
            "segment_ids": ",".join(str(m.segment_id) for m in members),
            "share_class_figi": next((m.figi for m in reversed(members) if m.figi), None),
            "cik": next((m.cik_primary for m in reversed(members) if m.cik_primary), None),
            "name": members[-1].name_primary,
            "first_bar": min((m.first_bar for m in members if m.first_bar), default=None),
            "last_bar": max((m.last_bar for m in members if m.last_bar), default=None),
        })
    for t, e in extra_map.items():
        econ_rows.append({
            "asset_id": e, "kind": "child" if t != "SPY" else "benchmark",
            "ticker": t, "tickers": t, "segment_ids": "", "share_class_figi": None, "cik": None,
            "name": t, "first_bar": None, "last_bar": None,
        })
    econ_assets = pl.DataFrame(econ_rows).sort("asset_id")

    # Cessation evidence sessions for daily category classification (never used for orders/sizing).
    sm = pl.read_parquet(resolve_path(config, "security_master")).with_columns(
        _date_expr("delisted_utc").alias("delist_date")
    )
    sm_rows = {r["ticker"]: r for r in sm.iter_rows(named=True)}
    cessation_session = np.full(A, T, dtype=np.int64)
    for e in range(econ_count):
        members = econ_members[e]
        # If the economic asset still has an active latest ticker in the final dated snapshot, no cessation.
        latest_seg = members[-1]
        latest_master = sm_rows.get(latest_seg.ticker)
        latest_active_in_dir = latest_seg.last_asof >= date(2026, 11, 1)
        if latest_active_in_dir and latest_master and latest_master.get("active"):
            continue
        if latest_master and latest_master.get("delist_date") is not None:
            idx = bisect_left(sessions, latest_master["delist_date"])
            cessation_session[e] = min(idx, T)
            continue
        # Find any member/master with delisted date matching the member's figi/cik.
        for seg in reversed(members):
            m = sm_rows.get(seg.ticker)
            if not m or m.get("delist_date") is None:
                continue
            if seg.figi and m.get("share_class_figi") and seg.figi != m.get("share_class_figi"):
                continue
            if seg.cik_primary and m.get("cik") and seg.cik_primary != m.get("cik"):
                continue
            idx = bisect_left(sessions, m["delist_date"])
            cessation_session[e] = min(idx, T)
            break

    # Continuity link events with economic IDs.
    for link in links:
        link["old_asset_id"] = segment_to_econ[link["old_segment"]]
        link["new_asset_id"] = segment_to_econ[link["new_segment"]]

    # Dated rows with econ IDs.
    dated_econ = dated_seg.with_columns(
        pl.col("segment_id").replace_strict(segment_to_econ, return_dtype=pl.Int32).alias("asset_id")
    )

    # ---------------- splits cumulative factors and monthly corrected candidates
    split_factor = np.ones((econ_count, T), dtype=np.float64)
    for row in actions["splits_clean"].filter(pl.col("asset_id") < econ_count).iter_rows(named=True):
        s = row["session_index"]
        if s is not None and 0 <= int(s) < T:
            split_factor[int(row["asset_id"]), int(s):] *= float(row["ratio"])

    # Signal dates exactly as AS05: monthly last sessions 2020-12-31 through 2026-11-30.
    from calendar import monthrange
    by_month: dict[str, date] = {}
    for d in sessions:
        if d <= end:
            by_month[d.strftime("%Y-%m")] = d
    signal_dates = []
    for month, d in sorted(by_month.items()):
        if month == end.strftime("%Y-%m") and not (end.day == monthrange(end.year, end.month)[1]):
            continue
        if month >= "2020-12":
            signal_dates.append(d)
    signal_set = set(signal_dates)
    dated_signals = dated_econ.filter(pl.col("as_of_date").is_in(signal_set)).sort(["as_of_date", "ticker"])
    exclude_tickers = set(config["universe"].get("exclude_tickers", []))
    min_close = float(config["liquidity"]["minimum_raw_close"])
    min_adv = float(config["liquidity"]["minimum_adv"])
    min_volume = float(config["liquidity"]["minimum_raw_volume"])
    lookback = int(config["signal"]["lookback_sessions"])
    skip = int(config["signal"]["skip_sessions"])
    adv_n = int(config["liquidity"]["adv_sessions"])
    parts = []
    exclusion_counts = []
    for signal_date in signal_dates:
        snap = dated_signals.filter(pl.col("as_of_date") == signal_date)
        if snap.is_empty():
            continue
        # If a ticker/asset appears more than once on one snapshot due ambiguous FIGI collision, keep its row flagged later.
        t = s_idx[signal_date]
        if t < lookback:
            continue
        rows = snap.unique(subset=["asset_id"], keep="first", maintain_order=True)
        assets = rows["asset_id"].to_numpy().astype(np.int64)
        feats = compute_signal_features(
            closes, volumes, split_factor, assets, t,
            lookback=lookback, skip=skip,
            mom6_lookback=int(config["signal"]["mom6_lookback_sessions"]),
            adv_sessions=adv_n,
        )
        base = rows.select(
            "ticker", "asset_id", "segment_id", "share_class_figi", "cik", "name",
            "security_type", "primary_exchange", "is_when_issued", "as_of_date",
        ).with_columns(
            pl.lit(signal_date).alias("signal_date"),
            *[pl.Series(k, v) for k, v in feats.items()],
        )
        base = base.with_columns(
            pl.col("share_class_figi").fill_null(pl.concat_str([pl.lit("T:"), pl.col("ticker")])).alias("stable_id"),
        ).with_columns(
            pl.when(pl.col("cik").is_not_null() & (pl.col("cik") != "")).then(pl.col("cik")).otherwise(pl.col("stable_id")).alias("issuer_id"),
            pl.col("security_type").is_in(config["universe"]["security_types"]).fill_null(False).alias("is_common"),
            pl.col("primary_exchange").is_in(config["universe"]["primary_exchanges"]).fill_null(False).alias("is_primary_exchange"),
            (~pl.col("is_when_issued").fill_null(False)).alias("is_not_when_issued"),
            (~pl.col("ticker").is_in(list(exclude_tickers))).alias("not_excluded_ticker"),
            (~pl.col("ticker").is_in(actions["split_ambiguous_tickers"])).alias("not_ambiguous_action"),
        )
        base = base.with_columns(
            (
                pl.col("is_common") & pl.col("is_primary_exchange")
                & pl.col("is_not_when_issued") & pl.col("not_excluded_ticker")
                & pl.col("not_ambiguous_action")
            ).alias("universe_ok")
        )
        pool = base.filter(pl.col("universe_ok") & pl.col("adv_20_available")).sort(
            ["issuer_id", "avg_dollar_volume_20d", "stable_id", "asset_id"],
            descending=[False, True, False, False],
        ).unique(subset=["issuer_id"], keep="first", maintain_order=True)
        selected_ids = set(int(x) for x in pool["asset_id"].to_list())
        base = base.with_columns(
            pl.col("asset_id").is_in(list(selected_ids)).alias("share_class_selected")
        ).with_columns(
            (
                pl.col("universe_ok") & pl.col("share_class_selected")
                & pl.col("has_253_history") & pl.col("features_ok")
                & pl.col("adv_20_available")
                & pl.col("close_raw").is_finite() & (pl.col("close_raw") >= min_close)
                & pl.col("volume_raw").is_finite() & (pl.col("volume_raw") > min_volume)
                & pl.col("avg_dollar_volume_20d").is_finite() & (pl.col("avg_dollar_volume_20d") >= min_adv)
            ).alias("eligible")
        )
        parts.append(base)
        exclusion_counts.append({
            "signal_date": str(signal_date), "snapshot_rows": snap.height,
            "deduplicated_asset_rows": int(snap.height - rows.height),
            "eligible": int(base.filter(pl.col("eligible")).height),
        })
    candidates = pl.concat(parts, how="vertical")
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

    # ---------------- map original AS05 asset episodes to corrected economic IDs
    as05_assets = pl.read_parquet(as05_cache_dir / "assets.parquet").sort("asset_id")
    as05_opens = np.load(as05_cache_dir / "asset_opens.npy")
    as05_closes = np.load(as05_cache_dir / "asset_closes.npy")
    as05_sessions = pl.read_parquet(as05_cache_dir / "sessions.parquet")["trade_date"].to_list()
    extra_by_kind_ticker = {
        (str(r["kind"]), str(r["ticker"])): int(r["asset_id"])
        for r in econ_assets.iter_rows(named=True)
        if str(r["kind"]) != "economic"
    }
    orig_map_rows = []
    for row in as05_assets.iter_rows(named=True):
        a = int(row["asset_id"])
        if row.get("kind") != "episode":
            old_kind = str(row.get("kind"))
            mapped_extra = extra_by_kind_ticker.get((old_kind, str(row["ticker"])))
            orig_map_rows.append({
                "old_asset_id": a, "old_ticker": row["ticker"],
                "new_asset_id": mapped_extra,
                "new_ticker": tickers[mapped_extra] if mapped_extra is not None else None,
                "mapping_reason": f"extra_{old_kind}" if mapped_extra is None else f"extra_same_ticker_kind:{mapped_extra}",
            })
            continue
        ticker = row["ticker"]
        valid = np.flatnonzero(np.isfinite(as05_closes[a]))
        old_first = as05_sessions[int(valid[0])] if len(valid) else row.get("start_date")
        old_last = as05_sessions[int(valid[-1])] if len(valid) else row.get("last_snapshot_date")
        old_snap_start = row.get("start_date")
        old_snap_end = row.get("last_snapshot_date")
        best = None
        for e, members in econ_members.items():
            for seg in members:
                if seg.ticker != ticker:
                    continue
                # overlap of snapshot ranges and bar ranges
                ss = max(old_snap_start, seg.first_asof)
                se = min(old_snap_end, seg.last_asof)
                snap_overlap = (se - ss).days if se >= ss else -1
                bf = seg.first_bar or seg.first_asof
                bl = seg.last_bar or seg.last_asof
                if old_first and old_last:
                    bs = max(old_first, bf)
                    be = min(old_last, bl)
                    bar_overlap = (be - bs).days if be >= bs else -1
                else:
                    bar_overlap = -1
                score = (bar_overlap >= 0, bar_overlap, snap_overlap, -abs((seg.first_asof - old_snap_start).days) if old_snap_start else 0)
                if best is None or score > best[0]:
                    best = (score, seg, e)
        if best is None:
            orig_map_rows.append({"old_asset_id": a, "old_ticker": ticker, "new_asset_id": None,
                                  "new_ticker": None, "mapping_reason": "unmapped"})
        else:
            _, seg, e = best
            orig_map_rows.append({
                "old_asset_id": a, "old_ticker": ticker, "new_asset_id": int(e),
                "new_ticker": tickers[int(e)], "mapping_reason": f"segment_overlap:{seg.segment_id}",
            })
    original_map = pl.DataFrame(orig_map_rows)
    old_to_econ = {
        int(r["old_asset_id"]): (int(r["new_asset_id"]) if r["new_asset_id"] is not None else None)
        for r in orig_map_rows
    }

    # Corrected primary schedule.
    eligible = candidates.filter(pl.col("eligible")).sort(
        ["signal_date", "mom_12_1", "stable_id", "asset_id"],
        descending=[False, True, False, False],
    )
    N = int(config["portfolio"]["portfolio_size"])
    selections = eligible.with_columns(
        pl.col("signal_date").cum_count().over("signal_date").cast(pl.Int32).alias("rank")
    ).filter(pl.col("rank") <= N).with_columns(pl.col("mom_12_1").alias("score"))
    corrected_schedule: dict[date, list[int]] = {}
    for sd in selections["signal_date"].unique().sort().to_list():
        corrected_schedule[sd] = [int(x) for x in selections.filter(pl.col("signal_date") == sd).sort("rank")["asset_id"].to_list()]

    result = {
        "sessions": sessions,
        "sessions_df": sessions_df,
        "asset_count": asset_count,
        "econ_count": econ_count,
        "extra_map": extra_map,
        "extra_tickers": extra_tickers,
        "tickers": tickers,
        "opens": opens,
        "closes": closes,
        "volumes": volumes,
        "segments": segments,
        "econ_members": econ_members,
        "econ_assets": econ_assets,
        "dated_seg": dated_seg,
        "dated_econ": dated_econ,
        "assigned_bars": assigned_bars,
        "bar_ranges": bar_ranges,
        "continuity_links": links,
        "rejected_links": rejected_links,
        "actions": actions,
        "candidates": candidates,
        "exclusion_counts": exclusion_counts,
        "signal_dates": signal_dates,
        "original_asset_map": original_map,
        "old_to_econ": old_to_econ,
        "corrected_schedule": corrected_schedule,
        "corrected_selections": selections,
        "cessation_session": cessation_session,
        "figi_groups_multi": {k: len(v) for k, v in figi_groups.items() if len(v) > 1},
    }
    if cache_dir is not None:
        _save_corrected_cache(result, config, cache_dir)
    return result


def build_econ_segment_lookup(corrected_data: Mapping[str, Any]) -> dict[str, list[tuple[int, date, date]]]:
    """Map a ticker to all corrected economic segments with their bar ranges."""
    out: dict[str, list[tuple[int, date, date]]] = defaultdict(list)
    sdf = corrected_data.get("segments_df")
    if sdf is not None and hasattr(sdf, "height") and sdf.height:
        for r in sdf.iter_rows(named=True):
            fb, lb = r.get("first_bar"), r.get("last_bar")
            if fb is None or lb is None:
                continue
            out[str(r["ticker"])].append((int(r["econ_id"]), fb, lb))
    else:
        for seg in corrected_data.get("segments", []) or []:
            fb, lb = seg.first_bar, seg.last_bar
            if fb is None or lb is None:
                continue
            out[str(seg.ticker)].append((int(seg.econ_id), fb, lb))
    for ticker, rows in out.items():
        rows.sort(key=lambda x: (x[1], x[2], x[0]))
    return dict(out)


def map_old_asset_to_econ_on_date(
    lookup: Mapping[str, list[tuple[int, date, date]]],
    old_to_econ: Mapping[int, int | None],
    old_asset_id: int,
    ticker: str,
    at_date: date,
) -> int | None:
    """Resolve an original AS05 ticker asset to the corrected economic ID active on a date."""
    static = old_to_econ.get(int(old_asset_id))
    segs = lookup.get(str(ticker), [])
    if not segs:
        return int(static) if static is not None else None
    econ_ids = {int(x[0]) for x in segs}
    if len(econ_ids) == 1:
        return int(segs[0][0])
    active = [s for s in segs if s[1] <= at_date <= s[2]]
    if active:
        active.sort(key=lambda s: (s[1], s[2], s[0]))
        return int(active[-1][0])
    # If the ticker has multiple identities and none is active on this date,
    # keep the static overlap mapping rather than jumping into a future identity.
    if static is not None:
        return int(static)
    return None


def _save_corrected_cache(data: Mapping[str, Any], config: Mapping[str, Any], cache_dir: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=False)
    pl.DataFrame(data["sessions_df"]).write_parquet(cache_dir / "sessions.parquet", compression="zstd")
    data["econ_assets"].write_parquet(cache_dir / "econ_assets.parquet", compression="zstd")
    data["original_asset_map"].write_parquet(cache_dir / "original_asset_map.parquet", compression="zstd")
    data["candidates"].write_parquet(cache_dir / "monthly_candidates.parquet", compression="zstd")
    data["corrected_selections"].write_parquet(cache_dir / "primary_selections.parquet", compression="zstd")
    data["actions"]["splits_clean"].write_parquet(cache_dir / "splits_clean.parquet", compression="zstd")
    data["actions"]["dividends_clean"].write_parquet(cache_dir / "dividends_clean.parquet", compression="zstd")
    data["actions"]["spinoffs_clean"].write_parquet(cache_dir / "spinoffs_clean.parquet", compression="zstd")
    np.save(cache_dir / "asset_opens.npy", data["opens"])
    np.save(cache_dir / "asset_closes.npy", data["closes"])
    np.save(cache_dir / "asset_volumes.npy", data["volumes"])
    np.save(cache_dir / "cessation_session.npy", data["cessation_session"])
    # Compact evidence tables.
    pl.DataFrame(data["continuity_links"]).write_parquet(cache_dir / "continuity_events.parquet", compression="zstd") if data["continuity_links"] else None
    pl.DataFrame(data["rejected_links"]).write_parquet(cache_dir / "rejected_continuity.json".replace(".json", ".parquet"), compression="zstd") if data["rejected_links"] else None
    pl.DataFrame(data["econ_assets"]).write_parquet(cache_dir / "econ_assets_copy.parquet", compression="zstd")
    segments_rows = []
    for seg in data["segments"]:
        segments_rows.append({
            "segment_id": seg.segment_id, "econ_id": seg.econ_id, "ticker": seg.ticker,
            "first_asof": seg.first_asof, "last_asof": seg.last_asof, "figi": seg.figi,
            "composite_figi": seg.composite_figi, "cik_primary": seg.cik_primary,
            "name_primary": seg.name_primary, "first_bar": seg.first_bar, "last_bar": seg.last_bar,
            "bar_count": seg.bar_count, "snapshot_rows": len(seg.snapshot_dates),
            "security_types": ",".join(sorted(seg.security_types)),
            "exchanges": ",".join(sorted(seg.exchanges)),
        })
    pl.DataFrame(segments_rows).write_parquet(cache_dir / "segments.parquet", compression="zstd")
    # Sidecar metadata without numpys/segments objects.
    meta = {
        "asset_count": data["asset_count"], "econ_count": data["econ_count"],
        "extra_map": data["extra_map"], "extra_tickers": data["extra_tickers"],
        "tickers": data["tickers"],
        "signal_dates": [str(d) for d in data["signal_dates"]],
        "continuity_links": data["continuity_links"],
        "rejected_links": data["rejected_links"],
        "rejected_links_count": len(data["rejected_links"]),
        "split_ambiguous_tickers": data["actions"]["split_ambiguous_tickers"],
        "split_ambiguous_source_tickers": data["actions"]["split_ambiguous_source_tickers"],
        "dividend_exact_duplicates": data["actions"]["dividend_exact_duplicates"],
        "exclusion_counts": data["exclusion_counts"],
        "corrected_schedule": {str(k): v for k, v in data["corrected_schedule"].items()},
        "old_to_econ": {str(k): v for k, v in data["old_to_econ"].items()},
        "config_hash": object_hash(public_config(config)),
    }
    write_json(cache_dir / "meta.json", meta)


def load_corrected_cache(cache_dir: Path) -> dict[str, Any]:
    meta = json.loads((cache_dir / "meta.json").read_text())
    sessions = pl.read_parquet(cache_dir / "sessions.parquet")["trade_date"].to_list()
    econ_assets = pl.read_parquet(cache_dir / "econ_assets.parquet")
    original_asset_map = pl.read_parquet(cache_dir / "original_asset_map.parquet")
    candidates = pl.read_parquet(cache_dir / "monthly_candidates.parquet")
    selections = pl.read_parquet(cache_dir / "primary_selections.parquet")
    splits_clean = pl.read_parquet(cache_dir / "splits_clean.parquet")
    dividends_clean = pl.read_parquet(cache_dir / "dividends_clean.parquet")
    spinoffs_clean = pl.read_parquet(cache_dir / "spinoffs_clean.parquet")
    opens = np.load(cache_dir / "asset_opens.npy")
    closes = np.load(cache_dir / "asset_closes.npy")
    volumes = np.load(cache_dir / "asset_volumes.npy")
    cessation = np.load(cache_dir / "cessation_session.npy")
    oldest_to_econ = {int(k): v for k, v in meta["old_to_econ"].items()}
    segments_df = pl.read_parquet(cache_dir / "segments.parquet") if (cache_dir / "segments.parquet").exists() else pl.DataFrame()
    corrected_schedule = {
        date.fromisoformat(k) if isinstance(k, str) else k: [int(x) for x in v]
        for k, v in meta["corrected_schedule"].items()
    }
    return {
        "sessions": sessions,
        "asset_count": int(meta["asset_count"]),
        "econ_count": int(meta["econ_count"]),
        "extra_map": {k: int(v) for k, v in meta["extra_map"].items()},
        "extra_tickers": meta["extra_tickers"],
        "tickers": meta["tickers"],
        "opens": opens, "closes": closes, "volumes": volumes,
        "actions": {"splits_clean": splits_clean, "dividends_clean": dividends_clean,
                    "spinoffs_clean": spinoffs_clean,
                    "split_ambiguous_tickers": meta["split_ambiguous_tickers"],
                    "split_ambiguous_source_tickers": meta["split_ambiguous_source_tickers"],
                    "dividend_exact_duplicates": meta["dividend_exact_duplicates"]},
        "econ_assets": econ_assets,
        "original_asset_map": original_asset_map,
        "old_to_econ": oldest_to_econ,
        "candidates": candidates,
        "corrected_selections": selections,
        "corrected_schedule": corrected_schedule,
        "cessation_session": cessation,
        "continuity_links": meta["continuity_links"],
        "rejected_links": meta.get("rejected_links", []),
        "rejected_links_count": meta["rejected_links_count"],
        "segments_df": segments_df,
        "meta": meta,
    }
