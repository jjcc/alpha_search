"""Audit reusable reference-data evidence in the sibling aggregation project.

This script never promotes inferred ticker episodes or current classifications
to authoritative point-in-time reference data.  It writes explicitly labelled
staging tables so the useful evidence can be reused without weakening the
AlphaSearch04 readiness gate.
"""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import polars as pl


ROOT = Path(__file__).resolve().parents[1]
AGGREGATION = Path("/home/jchen/workspaces/aggregation")
AGG_DATA = AGGREGATION / "data" / "ml"
AGG_OUTPUT = AGGREGATION / "output"
SHARED = AGGREGATION / "shared"
OUT_DIR = ROOT / "artifacts" / "alphasearch04" / "aggregation_reference_audit"
AUDIT_PATH = OUT_DIR / "audit.json"
EPISODE_STAGE = OUT_DIR / "observed_security_episodes.parquet"
CIK_STAGE = OUT_DIR / "ticker_cik_observations.parquet"
TV_DATE_RE = re.compile(r"(20\d{2})-?(\d{2})-?(\d{2})")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def profile_episodes(path: Path) -> tuple[dict[str, Any], pl.DataFrame]:
    frame = pl.read_parquet(path).sort(["ticker", "episode_start_date"])
    overlap_count = (
        frame.with_columns(
            pl.col("episode_end_date").shift(1).over("ticker").alias("previous_end")
        )
        .filter(
            pl.col("previous_end").is_not_null()
            & (pl.col("episode_start_date") <= pl.col("previous_end"))
        )
        .height
    )
    by_ticker = frame.group_by("ticker").len()
    terminal_date = frame["episode_end_date"].max()
    ended_before_terminal = frame.filter(pl.col("episode_end_date") < terminal_date).height
    staged = frame.select(
        pl.col("security_episode_id").alias("observed_episode_id"),
        "ticker",
        pl.col("episode_start_date").alias("observed_first_trade_date"),
        pl.col("episode_end_date").alias("observed_last_trade_date"),
        "episode_sequence",
    ).with_columns(
        pl.lit(45).alias("gap_threshold_calendar_days"),
        pl.lit("ticker_price_gap_episode").alias("inference_method"),
        pl.lit(False).alias("is_permanent_security_id"),
        pl.lit(False).alias("is_authoritative_listing_interval"),
        pl.lit(False).alias("eligible_for_alphasearch04_security_gate"),
        pl.lit(str(path)).alias("source_path"),
        pl.lit(sha256_file(path)).alias("source_sha256"),
    )
    profile = {
        "path": str(path),
        "sha256": sha256_file(path),
        "rows": frame.height,
        "tickers": frame["ticker"].n_unique(),
        "unique_episode_ids": frame["security_episode_id"].n_unique(),
        "duplicate_episode_ids": frame["security_episode_id"].is_duplicated().sum(),
        "multi_episode_tickers": by_ticker.filter(pl.col("len") > 1).height,
        "maximum_episodes_per_ticker": by_ticker["len"].max(),
        "overlapping_episode_intervals": overlap_count,
        "observed_start": str(frame["episode_start_date"].min()),
        "observed_end": str(terminal_date),
        "episodes_ending_before_dataset_terminal_date": ended_before_terminal,
        "construction": "ticker plus sequence split whenever observed-price gap exceeds 45 calendar days",
        "valid_use": "isolate rolling price calculations across long observed data gaps",
        "invalid_uses": [
            "permanent security identity",
            "official listing or delisting interval",
            "ticker-change linkage",
            "security-type or exchange eligibility",
            "terminal cash-flow valuation",
        ],
        "classification": "useful_non_authoritative_staging_evidence",
    }
    return profile, staged


def statement_ticker_observations(path: Path) -> tuple[dict[str, Any], pl.DataFrame]:
    raw = pl.read_parquet(path, columns=["cik", "tickers", "filing_date"])
    exploded = (
        raw.select("cik", "tickers", "filing_date")
        .explode("tickers", empty_as_null=True)
        .rename({"tickers": "ticker"})
        .with_columns(
            pl.col("ticker").cast(pl.String).str.strip_chars().str.to_uppercase(),
            pl.col("filing_date").cast(pl.Date, strict=False),
        )
        .filter(
            pl.col("ticker").is_not_null()
            & (pl.col("ticker") != "")
            & pl.col("cik").is_not_null()
        )
    )
    pairs = exploded.group_by("ticker", "cik").agg(
        pl.col("filing_date").min().alias("first_observed_filing_date"),
        pl.col("filing_date").max().alias("last_observed_filing_date"),
        pl.len().alias("filing_observations"),
    )
    ticker_cik_count = pairs.group_by("ticker").agg(pl.col("cik").n_unique().alias("ciks_per_ticker"))
    cik_ticker_count = pairs.group_by("cik").agg(pl.col("ticker").n_unique().alias("tickers_per_cik"))
    staged = (
        pairs.join(ticker_cik_count, on="ticker")
        .join(cik_ticker_count, on="cik")
        .with_columns(
            pl.lit("ticker_array_reported_in_financial_statement_snapshot").alias("evidence_kind"),
            pl.lit(False).alias("is_ticker_effective_interval"),
            pl.lit(False).alias("is_permanent_security_id"),
            pl.lit(False).alias("eligible_for_alphasearch04_security_gate"),
            pl.lit(str(path)).alias("source_path"),
            pl.lit(sha256_file(path)).alias("source_sha256"),
        )
        .sort(["ticker", "cik"])
    )
    profile = {
        "path": str(path),
        "sha256": sha256_file(path),
        "statement_rows": raw.height,
        "exploded_observations": exploded.height,
        "ticker_cik_pairs": pairs.height,
        "tickers": pairs["ticker"].n_unique(),
        "ciks": pairs["cik"].n_unique(),
        "tickers_linked_to_multiple_ciks": ticker_cik_count.filter(pl.col("ciks_per_ticker") > 1).height,
        "ciks_linked_to_multiple_tickers": cik_ticker_count.filter(pl.col("tickers_per_cik") > 1).height,
        "minimum_observed_filing_date": str(exploded["filing_date"].min()),
        "maximum_observed_filing_date": str(exploded["filing_date"].max()),
        "classification": "issuer_ticker_observation_bridge_not_effective_history",
        "caveat": "CIK identifies an SEC registrant/issuer, not necessarily one listed security; statement ticker arrays are not effective-dated symbol records",
    }
    return profile, staged


def profile_sector(path: Path) -> dict[str, Any]:
    frame = pl.read_parquet(path)
    by_source = {
        str(row["source"]): row["len"]
        for row in frame.group_by("source").len().sort("source", nulls_last=True).to_dicts()
    }
    ticker_ciks = frame.drop_nulls(["ticker", "cik"]).select("ticker", "cik").unique()
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "rows": frame.height,
        "tickers": frame["ticker"].n_unique(),
        "ciks": frame["cik"].drop_nulls().n_unique(),
        "duplicate_tickers": frame.select("ticker").is_duplicated().sum(),
        "ticker_cik_pairs": ticker_ciks.height,
        "source_counts": by_source,
        "columns": frame.columns,
        "has_effective_dates": bool(
            {"effective_from", "effective_to", "as_of_date"} & set(frame.columns)
        ),
        "classification": "current_classification_bridge_not_security_master",
    }


def _snapshot_date(path: Path) -> str | None:
    match = TV_DATE_RE.search(path.name)
    return "-".join(match.groups()) if match else None


def profile_tv_snapshots(root: Path) -> dict[str, Any]:
    paths = sorted(root.glob("tv_prefilter_*.csv"))
    frames: list[pl.DataFrame] = []
    all_columns: set[str] = set()
    files_with_identity_fields = 0
    for path in paths:
        frame = pl.read_csv(path, infer_schema_length=1000, ignore_errors=True)
        all_columns.update(frame.columns)
        if {"exchange", "type"} <= set(frame.columns):
            files_with_identity_fields += 1
        ticker_column = "name" if "name" in frame.columns else "ticker" if "ticker" in frame.columns else None
        if ticker_column:
            select = [pl.col(ticker_column).cast(pl.String).alias("ticker")]
            for column in ("exchange", "type", "market"):
                select.append(
                    pl.col(column).cast(pl.String)
                    if column in frame.columns
                    else pl.lit(None, dtype=pl.String).alias(column)
                )
            frames.append(
                frame.select(*select).with_columns(
                    pl.lit(_snapshot_date(path)).str.to_date().alias("snapshot_date"),
                    pl.lit(path.name).alias("source_file"),
                )
            )
    combined = pl.concat(frames, how="vertical_relaxed") if frames else pl.DataFrame()
    return {
        "root": str(root),
        "files": len(paths),
        "files_with_exchange_and_type": files_with_identity_fields,
        "rows": combined.height,
        "tickers": combined["ticker"].n_unique() if combined.height else 0,
        "first_snapshot_date": str(combined["snapshot_date"].min()) if combined.height else None,
        "last_snapshot_date": str(combined["snapshot_date"].max()) if combined.height else None,
        "exchange_values": sorted(combined["exchange"].drop_nulls().unique().to_list()) if combined.height else [],
        "type_values": sorted(combined["type"].drop_nulls().unique().to_list()) if combined.height else [],
        "market_values": sorted(combined["market"].drop_nulls().unique().to_list()) if combined.height else [],
        "union_columns": sorted(all_columns),
        "population_semantics": "filtered scanner candidates only; is_primary and active_symbol were query predicates but were not saved as columns",
        "classification": "dated_candidate_observation_not_full_universe_master",
    }


def profile_earnings(root: Path) -> dict[str, Any]:
    paths = sorted(root.glob("earnings_*.json"))
    observations = 0
    fields: set[str] = set()
    for path in paths:
        raw = json.loads(path.read_text(encoding="utf-8"))
        records = raw.values() if isinstance(raw, dict) else raw if isinstance(raw, list) else []
        for record in records:
            if isinstance(record, dict):
                observations += 1
                fields.update(record)
    dates = [date for path in paths if (date := _snapshot_date(path))]
    return {
        "root": str(root),
        "files": len(paths),
        "observations": observations,
        "first_snapshot_date": min(dates) if dates else None,
        "last_snapshot_date": max(dates) if dates else None,
        "fields": sorted(fields),
        "valid_use": "prospective point-in-time earnings context with snapshot-date freshness rules",
        "corporate_action_coverage": False,
        "classification": "valuable_event_snapshot_but_not_corporate_actions",
    }


def profile_manual_events(path: Path) -> dict[str, Any]:
    frame = pl.read_csv(path)
    return {
        "path": str(path),
        "rows": frame.height,
        "columns": frame.columns,
        "has_permanent_security_id": "permanent_security_id" in frame.columns,
        "has_terminal_valuation": bool(
            {"delisting_return", "cash_per_share", "stock_ratio", "liquidation_distribution"}
            & set(frame.columns)
        ),
        "classification": "empty_manual_prospective_warning_template",
    }


def profile_normalization_manifest(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "data_source": raw.get("data_source"),
        "source_adjustment": raw.get("source_adjustment"),
        "years": sorted(raw.get("years", {})),
        "semantic_strength": "internal pipeline assertion; no inspected provider transformation specification",
        "classification": "partial_adjustment_evidence_not_full_semantic_documentation",
    }


def profile_event_flags(path: Path) -> dict[str, Any]:
    frame = pl.read_parquet(path)
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "rows": frame.height,
        "tickers": frame["ticker"].n_unique(),
        "split_suspect_rows": int(frame["split_suspect"].sum()),
        "is_fund_rows": int(frame["is_fund"].sum()),
        "classification": "heuristic_diagnostics_not_authoritative_reference_or_actions",
    }


def main() -> None:
    episode_path = AGG_DATA / "replay" / "manifests" / "security_episodes_v1.parquet"
    statement_path = SHARED / "history" / "income-statements-full-history.parquet"
    sector_path = AGG_DATA / "sector_lut.parquet"
    manual_path = AGG_DATA / "event_calendar" / "manual_events.csv"
    manifest_path = AGG_DATA / "replay" / "manifests" / "eroya_normalization_v1.json"
    event_flags_path = AGG_DATA / "sub11b" / "event_flags_v1.parquet"
    episode_profile, episode_stage = profile_episodes(episode_path)
    statement_profile, cik_stage = statement_ticker_observations(statement_path)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    episode_stage.write_parquet(EPISODE_STAGE, compression="zstd")
    cik_stage.write_parquet(CIK_STAGE, compression="zstd")
    report = {
        "study_id": "AlphaSearch04",
        "audited_at": datetime.now(UTC).isoformat(),
        "scope": "read-only lineage and data-quality audit of aggregation main, ml, new_approach, and third_approach reference-data candidates",
        "branch_lineage": {
            "main_and_ml": "scanner snapshots plus Eroya adjusted ticker OHLCV; replay adds filing-date-as-of shares and ticker-local gap episodes",
            "new_approach": "reuses ml replay price data; adds current yfinance GICS/SEC SIC ticker lookup and filing-date earnings proxies",
            "third_approach": "reuses new_approach candidate frame and the same normalized ticker OHLCV for exact-session path labels",
        },
        "sources": {
            "observed_security_episodes": episode_profile,
            "statement_ticker_cik_observations": statement_profile,
            "sector_lookup": profile_sector(sector_path),
            "tradingview_candidate_snapshots": profile_tv_snapshots(AGG_OUTPUT / "tv_screener"),
            "earnings_snapshots": profile_earnings(SHARED / "earnings"),
            "manual_event_template": profile_manual_events(manual_path),
            "normalization_manifest": profile_normalization_manifest(manifest_path),
            "heuristic_event_flags": profile_event_flags(event_flags_path),
        },
        "staging_outputs": {
            "observed_security_episodes": str(EPISODE_STAGE),
            "ticker_cik_observations": str(CIK_STAGE),
            "gate_eligible": False,
        },
        "security_master_gap": {
            "available_partial_evidence": [
                "ticker-local observed trading episodes",
                "statement-observed ticker to SEC CIK pairs",
                "current sector classifications",
                "dated exchange/type fields for filtered 2026 TradingView candidates",
            ],
            "still_missing": [
                "authoritative permanent security identifier",
                "historically effective ticker intervals and ticker-change links",
                "official listing and delisting intervals",
                "historical security type and primary exchange for the full universe",
                "source availability timestamp and revision history",
                "authoritative inclusion/exclusion flags",
            ],
            "gate_satisfied": False,
        },
        "corporate_actions_gap": {
            "available_partial_evidence": [
                "split-adjusted label in the Eroya normalization manifest",
                "heuristic split-suspect diagnostic",
                "dated earnings snapshots",
                "empty prospective manual-event template",
            ],
            "still_missing": [
                "authoritative action identifier linked to permanent security ID",
                "delisting return",
                "cash, stock, and mixed merger consideration",
                "liquidation distributions",
                "symbol-change and successor-security links",
                "announcement, effective, payment, and availability timestamps",
            ],
            "gate_satisfied": False,
        },
        "decision": "reuse_staging_evidence_but_acquire_authoritative_reference_and_action_data",
    }
    AUDIT_PATH.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({
        "audit": str(AUDIT_PATH),
        "episode_stage": str(EPISODE_STAGE),
        "ticker_cik_stage": str(CIK_STAGE),
        "decision": report["decision"],
    }, indent=2))


if __name__ == "__main__":
    main()
