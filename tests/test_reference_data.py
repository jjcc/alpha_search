from datetime import date, datetime, timezone

import polars as pl

from alpha_research.reference_data import (
    validate_corporate_actions,
    validate_prospective_security_snapshot,
    validate_security_master,
)


def _authoritative(prefix: str) -> dict[str, bool]:
    if prefix == "security":
        return {
            "permanent_id_semantics_documented": True,
            "ticker_intervals_authoritative": True,
            "listing_intervals_authoritative": True,
            "security_type_authoritative": True,
            "availability_time_authoritative": True,
            "coverage_complete_for_universe": True,
        }
    return {
        "action_identifier_authoritative": True,
        "permanent_id_link_authoritative": True,
        "consideration_semantics_documented": True,
        "delisting_return_semantics_documented": True,
        "availability_time_authoritative": True,
        "coverage_complete_for_period": True,
    }


def test_observed_episode_shape_cannot_pass_security_master_contract():
    observed = pl.DataFrame(
        {"ticker": ["ABC"], "episode_start_date": [date(2022, 1, 1)], "episode_end_date": [date(2023, 1, 1)]}
    )
    result = validate_security_master(observed, authoritative_metadata={})
    assert not result.ready
    assert "permanent_security_id" in result.missing_columns
    assert "metadata:permanent_id_semantics_documented" in result.failures


def test_complete_authoritative_security_row_passes():
    now = datetime(2026, 9, 3, tzinfo=timezone.utc)
    frame = pl.DataFrame({
        "permanent_security_id": ["SEC-1"], "issuer_id": ["CIK-1"], "ticker": ["ABC"],
        "ticker_effective_from": [now], "ticker_effective_to": [None],
        "listing_start_date": [date(2020, 1, 2)], "listing_end_date": [None],
        "security_type": ["common_stock"], "primary_exchange": ["NASDAQ"],
        "is_primary_listing": [True], "is_us_common_stock": [True],
        "inclusion_flag": [True], "inclusion_reason": ["eligible"],
        "effective_at": [now], "available_at": [now], "source_id": ["vendor"],
        "source_record_id": ["record-1"],
    })
    assert validate_security_master(frame, authoritative_metadata=_authoritative("security")).ready


def test_terminal_action_without_consideration_fails():
    now = datetime(2026, 9, 3, tzinfo=timezone.utc)
    frame = pl.DataFrame({
        "action_id": ["A1"], "permanent_security_id": ["SEC-1"], "action_type": ["delisting"],
        "announcement_at": [None], "effective_at": [now], "available_at": [now],
        "old_ticker": ["ABC"], "new_ticker": [None], "successor_security_id": [None],
        "cash_per_share": [None], "stock_ratio": [None], "delisting_return": [None],
        "liquidation_distribution": [None], "currency": ["USD"], "source_id": ["vendor"],
        "source_record_id": ["record-1"],
    })
    result = validate_corporate_actions(frame, authoritative_metadata=_authoritative("actions"))
    assert not result.ready
    assert "terminal_actions_without_valuation_fields" in result.failures


def test_prospective_snapshot_passes_without_claiming_historical_intervals():
    now = datetime(2026, 9, 4, tzinfo=timezone.utc)
    frame = pl.DataFrame({
        "permanent_security_id": ["FIGI1"], "ticker": ["ABC"], "security_type": ["CS"],
        "primary_exchange": ["XNAS"], "active": [True], "observed_at": [now],
        "is_us_common_stock": [True], "inclusion_flag": [True], "source_id": ["eroya"],
        "source_record_id": ["FIGI1"],
    })
    metadata = {
        "snapshot_complete_for_source_query": True,
        "permanent_id_semantics_documented": True,
        "security_type_authoritative_at_observation": True,
        "exchange_authoritative_at_observation": True,
        "availability_time_authoritative": True,
        "historical_intervals_authoritative": False,
    }
    result = validate_prospective_security_snapshot(frame, authoritative_metadata=metadata)
    assert result.ready
    assert result.metrics["admitted_rows"] == 1
