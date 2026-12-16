#!/usr/bin/env python3
"""Build the decision-grade AlphaSearch04 Eroya readiness audit."""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import date, datetime, timezone
from pathlib import Path
import json

import polars as pl


def main() -> None:
    parser = ArgumentParser()
    parser.add_argument("--active-capture", required=True)
    parser.add_argument("--inactive-capture", required=True)
    parser.add_argument("--daily-capture", required=True)
    parser.add_argument("--actions-capture", required=True)
    parser.add_argument("--capabilities-capture", required=True)
    parser.add_argument("--output", default="artifacts/alphasearch04/eroya_existing_source_readiness.json")
    args = parser.parse_args()
    active_path = Path(args.active_capture)
    inactive_path = Path(args.inactive_capture)
    daily_path = Path(args.daily_capture)
    actions_path = Path(args.actions_capture)
    capabilities_path = Path(args.capabilities_capture)

    active = pl.read_parquet(active_path / "ticker_snapshot.parquet")
    inactive = pl.read_parquet(inactive_path / "ticker_snapshot.parquet")
    active_common = active.filter(pl.col("active") & pl.col("is_us_common_stock"))
    prospective_profile_path = active_path / "prospective_v1" / "quality_profile.json"
    prospective_profile = (
        json.loads(prospective_profile_path.read_text()) if prospective_profile_path.exists() else None
    )
    inactive_ids = inactive.filter(pl.col("permanent_security_id").is_not_null())
    inactive_lineage = inactive_ids.group_by("permanent_security_id").agg(
        pl.col("ticker").n_unique().alias("ticker_count")
    )
    daily_profile = json.loads((daily_path / "normalized_v2" / "quality_profile.json").read_text())
    adjustment = json.loads((daily_path / "adjustment_audit_v1.json").read_text())
    capabilities = json.loads((capabilities_path / "quality_profile.json").read_text())

    old_paths = [Path("shared/history/us-stocks-daily-adjusted-2025.csv.gz")] + sorted(
        Path("shared/history").glob("us-stocks-daily-adjusted-2026-*.csv.gz")
    )
    old = pl.concat(
        [
            pl.scan_csv(path, try_parse_dates=True).select(
                "ticker", "trade_date", "open", "high", "low", "close", pl.col("volume").cast(pl.Float64)
            )
            for path in old_paths
        ],
        how="vertical",
    )
    new = pl.scan_parquet(daily_path / "normalized_v2" / "eligible_unique_daily_prices.parquet").select(
        "ticker", "trade_date", "open", "high", "low", "close", "volume"
    )
    raw = pl.concat([old, new], how="vertical").filter(
        pl.col("ticker").is_not_null()
        & pl.col("close").is_finite()
        & (pl.col("close") > 0)
        & pl.col("volume").is_finite()
        & (pl.col("volume") >= 0)
    )
    sessions = raw.select("trade_date").unique().sort("trade_date").with_row_index("session_no").collect()
    signal_date = date(2026, 8, 31)
    candidates = (
        raw.join(sessions.lazy(), on="trade_date")
        .sort(["ticker", "trade_date"])
        .with_columns(
            pl.col("session_no").shift(252).over("ticker").alias("prior_session"),
            (pl.col("close") * pl.col("volume"))
            .rolling_mean(20, min_samples=20)
            .over("ticker")
            .alias("adv20"),
        )
        .filter(
            (pl.col("trade_date") == signal_date)
            & (pl.col("session_no") - pl.col("prior_session") == 252)
            & (pl.col("close") >= 5)
            & (pl.col("adv20") >= 10_000_000)
            & (pl.col("volume") > 300_000)
            & ~pl.col("ticker").is_in(["SPY", "QQQ", "IWM"])
        )
        .select("ticker")
        .collect()
    )
    reference = active.unique("ticker", keep="first")
    joined = candidates.join(
        reference.select("ticker", "security_type", "is_us_common_stock", "permanent_security_id"),
        on="ticker",
        how="left",
    )
    common = joined.filter(pl.col("is_us_common_stock").fill_null(False))
    split_complete = json.loads((actions_path / "splits" / "complete.json").read_text())
    dividend_pages = sorted((actions_path / "dividends" / "pages").glob("*.json"))
    dividend_complete_path = actions_path / "dividends" / "complete.json"
    normalized_actions_path = actions_path / "normalized_v1" / "quality_profile.json"
    normalized_actions = (
        json.loads(normalized_actions_path.read_text()) if normalized_actions_path.exists() else None
    )

    report = {
        "study_id": "AlphaSearch04",
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "decision_scope": "prospective infrastructure only; no alpha outcome",
        "security_directory": {
            "active_rows": active.height,
            "active_unique_tickers": active["ticker"].n_unique(),
            "active_us_common_stock_rows": active_common.height,
            "active_us_common_with_share_class_figi": active_common.filter(
                pl.col("permanent_security_id").is_not_null()
            ).height,
            "active_us_common_share_class_figi_rate": active_common["permanent_security_id"].is_not_null().mean(),
            "inactive_rows": inactive.height,
            "inactive_unique_tickers": inactive["ticker"].n_unique(),
            "inactive_rows_with_share_class_figi": inactive_ids.height,
            "inactive_figis_with_multiple_tickers": inactive_lineage.filter(pl.col("ticker_count") > 1).height,
            "policy": "admit active US common stock only when share_class_figi is present",
            "prospective_snapshot_validation": prospective_profile,
        },
        "august_31_diagnostic_only": {
            "point_in_time_warning": "September 4 reference data cannot retroactively prove August 31 eligibility",
            "price_liquidity_history_candidates": candidates.height,
            "reference_matches": joined["security_type"].is_not_null().sum(),
            "verified_common_stocks": common.height,
            "common_stocks_with_share_class_figi": common.filter(
                pl.col("permanent_security_id").is_not_null()
            ).height,
            "common_stock_figi_coverage": common["permanent_security_id"].is_not_null().mean(),
            "minimum_population_gate": 500,
        },
        "new_daily_files": daily_profile,
        "adjustment_audit": adjustment,
        "corporate_actions": {
            "split_pages": split_complete["pages"],
            "split_rows_since_2021": split_complete["rows"],
            "dividend_pages_checkpointed": len(dividend_pages),
            "dividend_capture_complete": dividend_complete_path.exists(),
            "normalized_action_quality": normalized_actions,
            "capabilities": capabilities["capabilities"],
            "complete_terminal_consideration_available": False,
            "fallback": "zero provisional value until confirmed settlement; promotion blocked while unresolved",
        },
        "readiness": json.loads(Path("artifacts/alphasearch04/readiness.json").read_text()),
        "sources": {
            "active_capture": str(active_path),
            "inactive_capture": str(inactive_path),
            "daily_capture": str(daily_path),
            "actions_capture": str(actions_path),
            "capabilities_capture": str(capabilities_path),
        },
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(output), "readiness": report["readiness"]["decision"], "dividend_pages_checkpointed": len(dividend_pages)}, sort_keys=True))


if __name__ == "__main__":
    main()
