"""Profile AlphaSearch04 data prerequisites without changing readiness gates."""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
from typing import Any

import polars as pl


ROOT = Path(__file__).resolve().parents[1]
HISTORY = ROOT / "shared" / "history"
AGGREGATION_ML = Path("/home/jchen/workspaces/aggregation/data/ml")
OUTPUT = ROOT / "artifacts" / "alphasearch04" / "data_readiness_audit.json"


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_manifest(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "path": str(path),
        "resolved_path": str(path.resolve()),
        "bytes": stat.st_size,
        "sha256": file_hash(path),
        "filesystem_modified_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        "filesystem_time_is_arrival_evidence": False,
    }


def price_profile(paths: list[Path]) -> dict[str, Any]:
    required = {"ticker", "trade_date", "open", "high", "low", "close", "volume", "timestamp"}
    scans = [pl.scan_csv(path, try_parse_dates=True) for path in paths]
    schemas = [scan.collect_schema() for scan in scans]
    schema_columns = [set(schema.names()) for schema in schemas]
    combined = pl.concat(scans, how="vertical")
    counts = combined.select(
        pl.len().alias("rows"),
        pl.col("ticker").n_unique().alias("tickers"),
        pl.col("trade_date").n_unique().alias("sessions"),
        pl.col("trade_date").min().alias("start"),
        pl.col("trade_date").max().alias("end"),
        (
            pl.col("ticker").is_null()
            | pl.col("trade_date").is_null()
            | ~pl.col("open").is_finite()
            | ~pl.col("close").is_finite()
            | ~pl.col("volume").is_finite()
            | (pl.col("open") <= 0)
            | (pl.col("close") <= 0)
            | (pl.col("volume") < 0)
        ).sum().alias("invalid_rows"),
    ).collect().to_dicts()[0]
    duplicates = combined.group_by("ticker", "trade_date").len().filter(pl.col("len") > 1).select(
        pl.len().alias("duplicate_keys"), (pl.col("len") - 1).sum().alias("extra_rows")
    ).collect().to_dicts()[0]
    sessions = combined.select("trade_date").unique().collect()
    spy_sessions = combined.filter(pl.col("ticker") == "SPY").select("trade_date").unique().collect()
    union_not_spy = sessions.join(spy_sessions, on="trade_date", how="anti").height
    spy_not_union = spy_sessions.join(sessions, on="trade_date", how="anti").height
    per_file: list[dict[str, Any]] = []
    for path, scan in zip(paths, scans):
        row = scan.select(
            pl.len().alias("rows"),
            pl.col("trade_date").min().alias("start"),
            pl.col("trade_date").max().alias("end"),
            (
                pl.col("ticker").is_null()
                | pl.col("trade_date").is_null()
                | ~pl.col("open").is_finite()
                | ~pl.col("close").is_finite()
                | ~pl.col("volume").is_finite()
                | (pl.col("open") <= 0)
                | (pl.col("close") <= 0)
                | (pl.col("volume") < 0)
            ).sum().alias("invalid_rows"),
        ).collect().to_dicts()[0]
        per_file.append({
            "file": path.name,
            **{key: str(value) if key in {"start", "end"} else value for key, value in row.items()},
        })
    return {
        **{key: str(value) if key in {"start", "end"} else value for key, value in counts.items()},
        **duplicates,
        "file_count": len(paths),
        "schema_consistent": all(schema == schemas[0] for schema in schemas[1:]),
        "required_market_columns_present": all(required <= columns for columns in schema_columns),
        "security_master_columns_present": False,
        "security_master_missing_columns": [
            "security_type", "primary_exchange", "listed_from", "listed_to", "symbol_effective_from"
        ],
        "delisting_cashflow_columns_present": False,
        "delisting_cashflow_missing_columns": [
            "delisting_return", "cash_merger_consideration", "liquidation_distribution"
        ],
        "source_arrival_column_present": False,
        "timestamp_semantics": "market-event timestamp aligned to trade_date; not an ingestion/arrival timestamp",
        "union_sessions_absent_from_spy": union_not_spy,
        "spy_sessions_absent_from_union": spy_not_union,
        "spy_matches_global_calendar": union_not_spy == 0 and spy_not_union == 0,
        "per_file": per_file,
    }


def statement_profile(path: Path) -> dict[str, Any]:
    scan = pl.scan_parquet(path)
    schema = scan.collect_schema()
    columns = set(schema.names())
    counts = scan.select(
        pl.len().alias("rows"),
        pl.col("cik").n_unique().alias("ciks"),
        pl.col("period_end").min().alias("minimum_period_end"),
        pl.col("period_end").max().alias("maximum_period_end"),
        pl.col("filing_date").min().alias("minimum_filing_date"),
        pl.col("filing_date").max().alias("maximum_filing_date"),
        pl.col("filing_date").is_null().sum().alias("missing_filing_dates"),
        pl.col("tickers").is_null().sum().alias("missing_ticker_lists"),
    ).collect().to_dicts()[0]
    return {
        **counts,
        "columns": schema.names(),
        "has_filing_date": "filing_date" in columns,
        "has_cik": "cik" in columns,
        "has_accession_or_revision_id": bool({"accession_number", "amendment", "revision_id"} & columns),
        "has_source_arrival_timestamp": bool({"arrived_at", "ingested_at", "available_at"} & columns),
        "point_in_time_use": "conditional_feature_source_only",
        "point_in_time_caveat": (
            "filing_date supports an as-of join, but the snapshot has no arrival/version field and "
            "does not document whether ticker lists are historically effective"
        ),
    }


def sector_profile(path: Path) -> dict[str, Any]:
    frame = pl.read_parquet(path)
    return {
        "path": str(path),
        "rows": frame.height,
        "tickers": frame["ticker"].n_unique(),
        "duplicate_tickers": frame.group_by("ticker").len().filter(pl.col("len") > 1).height,
        "source_counts": frame.group_by("source").len().sort("source").to_dicts(),
        "columns": frame.columns,
        "has_effective_dates": bool({"effective_from", "effective_to", "as_of_date"} & set(frame.columns)),
        "eligible_use": "descriptive_or_research_feature_only",
        "eligibility_caveat": "mixed current yfinance GICS and SEC SIC snapshot; not a point-in-time listing/security master",
    }


def main() -> None:
    price_paths = sorted(HISTORY.glob("us-stocks-daily-adjusted-*.csv.gz"))
    statement_paths = sorted(HISTORY.glob("*-full-history.parquet"))
    if not price_paths:
        raise FileNotFoundError(f"no adjusted daily price files below {HISTORY}")
    sector_path = AGGREGATION_ML / "sector_lut.parquet"
    report = {
        "study_id": "AlphaSearch04",
        "audited_at": datetime.now(UTC).isoformat(),
        "scope": "local linked price/fundamental history plus aggregation sector lookup; options excluded",
        "price_data": price_profile(price_paths),
        "fundamental_statements": {path.name: statement_profile(path) for path in statement_paths},
        "aggregation_sector_lookup": sector_profile(sector_path),
        "source_manifest": [source_manifest(path) for path in price_paths + statement_paths + [sector_path]],
        "readiness_assessment": {
            "point_in_time_security_type": False,
            "listing_and_exchange_eligibility": False,
            "delisting_and_cash_merger_returns": False,
            "adjustment_semantics_documented": False,
            "global_session_calendar": False,
            "source_arrival_timestamps": False,
        },
    }
    report["readiness_assessment"]["global_session_calendar"] = bool(
        report["price_data"]["spy_matches_global_calendar"]
    )
    report["decision"] = (
        "ready" if all(report["readiness_assessment"].values()) else "blocked_data_prerequisites"
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps({
        "output": str(OUTPUT),
        "decision": report["decision"],
        "price_data": report["price_data"],
        "readiness_assessment": report["readiness_assessment"],
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
