"""Normalize and audit Eroya session-partitioned daily aggregate files."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any
import json

import polars as pl


NORMALIZED_COLUMNS = (
    "ticker",
    "trade_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "transactions",
    "timestamp",
)


def normalize_capture(capture: Path) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, Any]]:
    files = sorted((capture / "files").glob("*.csv.gz"))
    if not files:
        raise FileNotFoundError(f"no daily files in {capture / 'files'}")
    frames: list[pl.LazyFrame] = []
    manifests: list[dict[str, Any]] = []
    for path in files:
        session_date = date.fromisoformat(path.name[:10])
        receipt_path = capture / "receipts" / f"{session_date}.json"
        receipt = json.loads(receipt_path.read_text())
        manifests.append(receipt)
        frames.append(
            pl.scan_csv(path).select(
                pl.col("ticker").str.strip_chars().str.to_uppercase(),
                pl.lit(session_date).alias("trade_date"),
                pl.col("open").cast(pl.Float64),
                pl.col("high").cast(pl.Float64),
                pl.col("low").cast(pl.Float64),
                pl.col("close").cast(pl.Float64),
                pl.col("volume").cast(pl.Float64),
                pl.col("transactions").cast(pl.Int64),
                (pl.col("window_start").cast(pl.Int64) // 1_000_000).alias("timestamp"),
            )
        )
    frame = pl.concat(frames, how="vertical").collect()
    manifest = pl.DataFrame(manifests).select(
        pl.col("session_date").str.to_date(),
        "source_key",
        "source_last_modified",
        "expected_bytes",
        "downloaded_bytes",
        "sha256",
        "download_completed_at",
    )
    duplicate_keys = frame.group_by("ticker", "trade_date").len().filter(pl.col("len") > 1)
    ambiguous_tickers = sorted(duplicate_keys["ticker"].unique().to_list())
    invalid = frame.filter(
        pl.col("ticker").is_null()
        | (pl.col("ticker") == "")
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
    )
    timestamp_dates = frame.select(
        pl.from_epoch("timestamp", time_unit="ms").dt.date().alias("timestamp_date"),
        "trade_date",
    )
    profile = {
        "grain": "one ticker per source session date",
        "rows": frame.height,
        "columns": list(NORMALIZED_COLUMNS),
        "tickers": frame["ticker"].n_unique(),
        "sessions": frame["trade_date"].n_unique(),
        "start": str(frame["trade_date"].min()),
        "end": str(frame["trade_date"].max()),
        "duplicate_keys": duplicate_keys.height,
        "duplicate_extra_rows": int((duplicate_keys["len"] - 1).sum()) if duplicate_keys.height else 0,
        "ambiguous_tickers_excluded": ambiguous_tickers,
        "ambiguous_ticker_count": len(ambiguous_tickers),
        "invalid_rows": invalid.height,
        "timestamp_partition_date_mismatches": timestamp_dates.filter(
            pl.col("timestamp_date") != pl.col("trade_date")
        ).height,
        "manifest_sessions": manifest["session_date"].n_unique(),
        "manifest_arrival_timestamps_present": manifest["source_last_modified"].null_count() == 0,
        "adjustment_semantics_verified": False,
    }
    profile["decision"] = (
        "schema_and_arrival_ready_adjustment_unverified"
        if profile["invalid_rows"] == 0
        and profile["timestamp_partition_date_mismatches"] == 0
        and profile["sessions"] == profile["manifest_sessions"]
        and profile["manifest_arrival_timestamps_present"]
        else "blocked_daily_quality"
    )
    return frame, manifest, profile


def write_normalized(capture: Path) -> dict[str, Any]:
    normalized_dir = capture / "normalized_v2"
    if normalized_dir.exists():
        raise FileExistsError(f"refusing to replace normalized evidence: {normalized_dir}")
    frame, manifest, profile = normalize_capture(capture)
    normalized_dir.mkdir()
    frame.write_parquet(normalized_dir / "daily_prices.parquet", compression="zstd")
    frame.filter(
        ~pl.col("ticker").is_in(profile["ambiguous_tickers_excluded"])
    ).write_parquet(normalized_dir / "eligible_unique_daily_prices.parquet", compression="zstd")
    manifest.write_parquet(normalized_dir / "source_manifest.parquet", compression="zstd")
    (normalized_dir / "quality_profile.json").write_text(
        json.dumps(profile, indent=2, sort_keys=True) + "\n"
    )
    return profile
