"""Contracts and validation for point-in-time security reference data.

The validators are deliberately stricter than a column-name check.  A source
must also declare authoritative permanent identifiers, effective intervals,
and availability-time semantics before it can satisfy an AlphaSearch04 gate.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import polars as pl


SECURITY_MASTER_REQUIRED_COLUMNS = (
    "permanent_security_id",
    "issuer_id",
    "ticker",
    "ticker_effective_from",
    "ticker_effective_to",
    "listing_start_date",
    "listing_end_date",
    "security_type",
    "primary_exchange",
    "is_primary_listing",
    "is_us_common_stock",
    "inclusion_flag",
    "inclusion_reason",
    "effective_at",
    "available_at",
    "source_id",
    "source_record_id",
)

CORPORATE_ACTION_REQUIRED_COLUMNS = (
    "action_id",
    "permanent_security_id",
    "action_type",
    "announcement_at",
    "effective_at",
    "available_at",
    "old_ticker",
    "new_ticker",
    "successor_security_id",
    "cash_per_share",
    "stock_ratio",
    "delisting_return",
    "liquidation_distribution",
    "currency",
    "source_id",
    "source_record_id",
)

PROSPECTIVE_SECURITY_SNAPSHOT_REQUIRED_COLUMNS = (
    "permanent_security_id",
    "ticker",
    "security_type",
    "primary_exchange",
    "active",
    "observed_at",
    "is_us_common_stock",
    "inclusion_flag",
    "source_id",
    "source_record_id",
)

ALLOWED_ACTION_TYPES = {
    "delisting",
    "cash_merger",
    "stock_merger",
    "mixed_merger",
    "liquidation",
    "symbol_change",
    "split",
    "cash_dividend",
    "stock_dividend",
    "spinoff",
}


@dataclass(frozen=True)
class ValidationResult:
    ready: bool
    missing_columns: tuple[str, ...]
    failures: tuple[str, ...]
    metrics: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "missing_columns": list(self.missing_columns),
            "failures": list(self.failures),
            "metrics": dict(self.metrics),
        }


def _missing(frame: pl.DataFrame, required: tuple[str, ...]) -> tuple[str, ...]:
    columns = set(frame.columns)
    return tuple(column for column in required if column not in columns)


def validate_security_master(
    frame: pl.DataFrame, *, authoritative_metadata: Mapping[str, bool]
) -> ValidationResult:
    """Validate a dated security master for prospective research use."""
    missing = _missing(frame, SECURITY_MASTER_REQUIRED_COLUMNS)
    failures: list[str] = []
    metrics: dict[str, Any] = {"rows": frame.height}
    for flag in (
        "permanent_id_semantics_documented",
        "ticker_intervals_authoritative",
        "listing_intervals_authoritative",
        "security_type_authoritative",
        "availability_time_authoritative",
        "coverage_complete_for_universe",
    ):
        if not authoritative_metadata.get(flag, False):
            failures.append(f"metadata:{flag}")
    if not missing:
        null_ids = frame["permanent_security_id"].null_count()
        null_availability = frame["available_at"].null_count()
        duplicate_intervals = frame.select(
            "permanent_security_id", "ticker", "ticker_effective_from"
        ).is_duplicated().sum()
        invalid_ticker_intervals = frame.filter(
            pl.col("ticker_effective_to").is_not_null()
            & (pl.col("ticker_effective_to") <= pl.col("ticker_effective_from"))
        ).height
        invalid_listing_intervals = frame.filter(
            pl.col("listing_end_date").is_not_null()
            & (pl.col("listing_end_date") < pl.col("listing_start_date"))
        ).height
        metrics.update(
            null_permanent_ids=null_ids,
            null_available_at=null_availability,
            duplicate_ticker_intervals=duplicate_intervals,
            invalid_ticker_intervals=invalid_ticker_intervals,
            invalid_listing_intervals=invalid_listing_intervals,
        )
        if null_ids:
            failures.append("null_permanent_security_id")
        if null_availability:
            failures.append("null_available_at")
        if duplicate_intervals:
            failures.append("duplicate_ticker_intervals")
        if invalid_ticker_intervals:
            failures.append("invalid_ticker_intervals")
        if invalid_listing_intervals:
            failures.append("invalid_listing_intervals")
        if frame.is_empty():
            failures.append("empty_security_master")
    return ValidationResult(not missing and not failures, missing, tuple(failures), metrics)


def validate_corporate_actions(
    frame: pl.DataFrame, *, authoritative_metadata: Mapping[str, bool]
) -> ValidationResult:
    """Validate actions needed to value terminal security outcomes."""
    missing = _missing(frame, CORPORATE_ACTION_REQUIRED_COLUMNS)
    failures: list[str] = []
    metrics: dict[str, Any] = {"rows": frame.height}
    for flag in (
        "action_identifier_authoritative",
        "permanent_id_link_authoritative",
        "consideration_semantics_documented",
        "delisting_return_semantics_documented",
        "availability_time_authoritative",
        "coverage_complete_for_period",
    ):
        if not authoritative_metadata.get(flag, False):
            failures.append(f"metadata:{flag}")
    if not missing:
        duplicate_ids = frame["action_id"].is_duplicated().sum()
        null_ids = frame["permanent_security_id"].null_count()
        null_availability = frame["available_at"].null_count()
        invalid_types = frame.filter(
            ~pl.col("action_type").is_in(sorted(ALLOWED_ACTION_TYPES))
        ).height
        terminal = frame.filter(
            pl.col("action_type").is_in(
                ["delisting", "cash_merger", "stock_merger", "mixed_merger", "liquidation"]
            )
        )
        unevaluable_terminal = terminal.filter(
            pl.all_horizontal(
                pl.col("cash_per_share").is_null(),
                pl.col("stock_ratio").is_null(),
                pl.col("delisting_return").is_null(),
                pl.col("liquidation_distribution").is_null(),
            )
        ).height
        metrics.update(
            duplicate_action_ids=duplicate_ids,
            null_permanent_ids=null_ids,
            null_available_at=null_availability,
            invalid_action_types=invalid_types,
            terminal_actions=terminal.height,
            unevaluable_terminal_actions=unevaluable_terminal,
        )
        if duplicate_ids:
            failures.append("duplicate_action_ids")
        if null_ids:
            failures.append("null_permanent_security_id")
        if null_availability:
            failures.append("null_available_at")
        if invalid_types:
            failures.append("invalid_action_types")
        if unevaluable_terminal:
            failures.append("terminal_actions_without_valuation_fields")
    return ValidationResult(not missing and not failures, missing, tuple(failures), metrics)


def validate_prospective_security_snapshot(
    frame: pl.DataFrame, *, authoritative_metadata: Mapping[str, bool]
) -> ValidationResult:
    """Validate a current decision-time universe without claiming history."""
    missing = _missing(frame, PROSPECTIVE_SECURITY_SNAPSHOT_REQUIRED_COLUMNS)
    failures: list[str] = []
    metrics: dict[str, Any] = {"rows": frame.height}
    for flag in (
        "snapshot_complete_for_source_query",
        "permanent_id_semantics_documented",
        "security_type_authoritative_at_observation",
        "exchange_authoritative_at_observation",
        "availability_time_authoritative",
    ):
        if not authoritative_metadata.get(flag, False):
            failures.append(f"metadata:{flag}")
    if not missing:
        admitted = frame.filter(pl.col("inclusion_flag"))
        metrics.update(
            admitted_rows=admitted.height,
            null_permanent_ids=admitted["permanent_security_id"].null_count(),
            null_exchanges=admitted["primary_exchange"].null_count(),
            duplicate_permanent_ids=admitted["permanent_security_id"].is_duplicated().sum(),
            duplicate_tickers=admitted["ticker"].is_duplicated().sum(),
            non_common_or_inactive=admitted.filter(
                ~pl.col("active") | ~pl.col("is_us_common_stock")
            ).height,
        )
        if admitted.is_empty():
            failures.append("empty_admitted_snapshot")
        for metric in (
            "null_permanent_ids",
            "null_exchanges",
            "duplicate_permanent_ids",
            "duplicate_tickers",
            "non_common_or_inactive",
        ):
            if metrics[metric]:
                failures.append(metric)
    return ValidationResult(not missing and not failures, missing, tuple(failures), metrics)
