#!/usr/bin/env python3
"""Normalize completed Eroya split/dividend pages without overstating identity."""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import json

import polars as pl


def load_pages(root: Path, name: str) -> pl.DataFrame:
    frames = []
    for page_path in sorted((root / name / "pages").glob("*.json")):
        receipt = json.loads((root / name / "receipts" / page_path.name).read_text())
        rows = json.loads(page_path.read_text()).get("results", [])
        if rows:
            frames.append(pl.DataFrame(rows).with_columns(pl.lit(receipt["received_at"]).alias("available_at")))
    return pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame()


def identity_map(active_path: Path, inactive_path: Path) -> pl.DataFrame:
    frames = [pl.read_parquet(path / "ticker_snapshot.parquet") for path in (active_path, inactive_path)]
    # Reference captures can infer an all-null optional field as Null in one
    # snapshot and String in another.  The identity columns are compatible, so
    # reconcile nullable schema drift instead of requiring byte-identical dtypes.
    refs = pl.concat(frames, how="diagonal_relaxed").filter(
        pl.col("permanent_security_id").is_not_null()
    )
    return refs.group_by("ticker").agg(
        pl.col("permanent_security_id").unique().sort().alias("candidate_security_ids"),
        pl.col("permanent_security_id").n_unique().alias("security_id_count"),
    )


def attach_identity(frame: pl.DataFrame, mapping: pl.DataFrame) -> pl.DataFrame:
    return (
        frame.with_columns(pl.col("ticker").str.strip_chars().str.to_uppercase())
        .join(mapping, on="ticker", how="left")
        .with_columns(
            pl.when(pl.col("security_id_count") == 1)
            .then(pl.col("candidate_security_ids").list.first())
            .otherwise(None)
            .alias("permanent_security_id"),
            pl.when(pl.col("security_id_count") == 1)
            .then(pl.lit("unique_directory_link"))
            .when(pl.col("security_id_count").is_null())
            .then(pl.lit("missing_directory_link"))
            .otherwise(pl.lit("ambiguous_directory_link"))
            .alias("identity_link_status"),
        )
    )


def quality(frame: pl.DataFrame, date_field: str) -> dict:
    return {
        "rows": frame.height,
        "unique_event_ids": frame["id"].n_unique(),
        "duplicate_event_rows": frame.height - frame["id"].n_unique(),
        "missing_event_ids": frame["id"].null_count(),
        "unique_tickers": frame["ticker"].n_unique(),
        "minimum_event_date": str(frame[date_field].min()),
        "maximum_event_date": str(frame[date_field].max()),
        "unique_identity_links": frame.filter(pl.col("identity_link_status") == "unique_directory_link").height,
        "ambiguous_identity_links": frame.filter(pl.col("identity_link_status") == "ambiguous_directory_link").height,
        "missing_identity_links": frame.filter(pl.col("identity_link_status") == "missing_directory_link").height,
    }


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--actions-capture", required=True)
    parser.add_argument("--active-capture", required=True)
    parser.add_argument("--inactive-capture", required=True)
    args = parser.parse_args()
    root = Path(args.actions_capture)
    if not (root / "splits" / "complete.json").exists() or not (
        root / "dividends" / "complete.json"
    ).exists():
        print(json.dumps({"decision": "blocked_incomplete_action_capture", "capture": str(root)}))
        return 2
    output = root / "normalized_v1"
    if output.exists():
        raise FileExistsError(f"refusing to replace normalized action evidence: {output}")
    output.mkdir()
    mapping = identity_map(Path(args.active_capture), Path(args.inactive_capture))
    splits = attach_identity(load_pages(root, "splits"), mapping).with_columns(
        pl.col("execution_date").str.to_date()
    )
    dividends = attach_identity(load_pages(root, "dividends"), mapping).with_columns(
        pl.col("declaration_date").str.to_date(),
        pl.col("ex_dividend_date").str.to_date(),
        pl.col("record_date").str.to_date(),
        pl.col("pay_date").str.to_date(),
    )
    splits.write_parquet(output / "split_events.parquet", compression="zstd")
    dividends.write_parquet(output / "dividend_events.parquet", compression="zstd")
    profile = {
        "grain": "one Eroya corporate-action event; historical ticker links are staging only",
        "splits": quality(splits, "execution_date"),
        "dividends": quality(dividends, "ex_dividend_date"),
        "complete_terminal_consideration": False,
        "historical_identity_links_authoritative": False,
        "prospective_use": "link against the directory captured at or before the decision/event time",
        "decision": "usable_split_dividend_history_not_terminal_action_master",
    }
    (output / "quality_profile.json").write_text(json.dumps(profile, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(output), **profile}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
