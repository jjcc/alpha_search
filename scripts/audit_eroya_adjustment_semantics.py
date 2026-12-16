#!/usr/bin/env python3
"""Empirically identify Eroya flat-file split semantics at execution dates."""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import date
from pathlib import Path
import json

import polars as pl


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--daily-capture", required=True)
    parser.add_argument("--actions-capture", required=True)
    parser.add_argument("--prior-file", default="shared/history/us-stocks-daily-adjusted-2026-07.csv.gz")
    args = parser.parse_args()
    daily_capture = Path(args.daily_capture)
    action_capture = Path(args.actions_capture)
    output = daily_capture / "adjustment_audit_v1.json"
    if output.exists():
        raise FileExistsError(f"refusing to replace evidence: {output}")

    profile = json.loads((daily_capture / "normalized_v2" / "quality_profile.json").read_text())
    ambiguous = profile["ambiguous_tickers_excluded"]
    old = pl.read_csv(args.prior_file, try_parse_dates=True).select("ticker", "trade_date", "open", "close")
    new = pl.read_parquet(daily_capture / "normalized_v2" / "eligible_unique_daily_prices.parquet").select(
        "ticker", "trade_date", "open", "close"
    )
    prices = (
        pl.concat([old, new], how="vertical")
        .filter(~pl.col("ticker").is_in(ambiguous))
        .sort(["ticker", "trade_date"])
        .with_columns(pl.col("close").shift(1).over("ticker").alias("previous_close"))
    )
    action_rows = []
    for path in sorted((action_capture / "splits" / "pages").glob("*.json")):
        action_rows.extend(json.loads(path.read_text()).get("results", []))
    splits = pl.DataFrame(action_rows).with_columns(pl.col("execution_date").str.to_date()).filter(
        pl.col("execution_date").is_between(new["trade_date"].min(), new["trade_date"].max())
    )
    joined = (
        splits.join(
            prices, left_on=["ticker", "execution_date"], right_on=["ticker", "trade_date"], how="inner"
        )
        .filter(pl.col("previous_close").is_not_null() & (pl.col("previous_close") > 0))
        .with_columns(
            (pl.col("open") / pl.col("previous_close")).alias("observed_ratio"),
            (pl.col("split_from") / pl.col("split_to")).alias("unadjusted_expected"),
        )
        .with_columns(
            pl.col("observed_ratio").log().abs().alias("distance_adjusted"),
            (pl.col("observed_ratio").log() - pl.col("unadjusted_expected").log())
            .abs()
            .alias("distance_unadjusted"),
        )
        .with_columns(
            pl.when(pl.col("distance_adjusted") + 0.15 < pl.col("distance_unadjusted"))
            .then(pl.lit("adjusted_like"))
            .when(pl.col("distance_unadjusted") + 0.15 < pl.col("distance_adjusted"))
            .then(pl.lit("unadjusted_like"))
            .otherwise(pl.lit("ambiguous"))
            .alias("classification")
        )
    )
    counts = {row["classification"]: row["len"] for row in joined.group_by("classification").len().to_dicts()}
    decisive = counts.get("unadjusted_like", 0) + counts.get("adjusted_like", 0)
    pass_check = bool(
        decisive >= 30
        and counts.get("unadjusted_like", 0) / decisive >= 0.95
        and counts.get("adjusted_like", 0) == 0
    )
    result = {
        "scope": f"execution dates {new['trade_date'].min()} through {new['trade_date'].max()}",
        "source_split_events_in_period": splits.height,
        "events_joined_to_adjacent_prices": joined.height,
        "classification_counts": counts,
        "test_rule": "log price-ratio distance with 0.15 separation margin; minimum 30 decisive events and >=95% unadjusted-like",
        "passed": pass_check,
        "conclusion": "flat_file_ohlc_is_unadjusted" if pass_check else "adjustment_semantics_unresolved",
        "causal_return_formula": "return_t = close_t * (split_to/split_from)_t / close_t_minus_1 - 1",
        "holding_rule": "multiply shares by split_to/split_from before the execution-date mark",
        "cash_dividend_rule": "do not alter OHLC; append confirmed cash on pay_date using only an event observed before that date",
        "ambiguous_tickers_excluded": ambiguous,
    }
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(output), **result}, sort_keys=True))
    return 0 if pass_check else 3


if __name__ == "__main__":
    raise SystemExit(main())
