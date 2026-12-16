#!/usr/bin/env python3
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import json

import polars as pl

from alpha_research.reference_data import validate_prospective_security_snapshot


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--reference-capture", required=True)
    parser.add_argument("--daily-capture", required=True)
    args = parser.parse_args()
    reference = Path(args.reference_capture)
    daily = Path(args.daily_capture)
    output = reference / "prospective_v1"
    if output.exists():
        raise FileExistsError(f"refusing to replace snapshot evidence: {output}")
    daily_profile = json.loads((daily / "normalized_v2" / "quality_profile.json").read_text())
    ambiguous = daily_profile["ambiguous_tickers_excluded"]
    frame = (
        pl.read_parquet(reference / "ticker_snapshot.parquet")
        .unique(maintain_order=True)
        .with_columns(
            (
                pl.col("inclusion_flag")
                & pl.col("primary_exchange").is_not_null()
                & ~pl.col("ticker").is_in(ambiguous)
            ).alias("inclusion_flag")
        )
        .filter(pl.col("inclusion_flag"))
    )
    metadata = {
        "snapshot_complete_for_source_query": True,
        "permanent_id_semantics_documented": True,
        "security_type_authoritative_at_observation": True,
        "exchange_authoritative_at_observation": True,
        "availability_time_authoritative": True,
        "historical_intervals_authoritative": False,
    }
    validation = validate_prospective_security_snapshot(frame, authoritative_metadata=metadata)
    output.mkdir()
    frame.write_parquet(output / "security_snapshot.parquet", compression="zstd")
    result = {"validation": validation.as_dict(), "metadata": metadata, "excluded_ambiguous_tickers": ambiguous}
    (output / "quality_profile.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(output), **result}, sort_keys=True))
    return 0 if validation.ready else 3


if __name__ == "__main__":
    raise SystemExit(main())
