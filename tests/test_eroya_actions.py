from pathlib import Path

import polars as pl

from scripts.normalize_eroya_actions import attach_identity, identity_map, quality


def test_action_identity_links_only_when_directory_mapping_is_unique():
    actions = pl.DataFrame(
        {
            "id": ["a", "b", "c"],
            "ticker": ["ONE", "MANY", "NONE"],
            "execution_date": ["2026-01-01", "2026-01-02", "2026-01-03"],
        }
    )
    mapping = pl.DataFrame(
        {
            "ticker": ["ONE", "MANY"],
            "candidate_security_ids": [["FIGI1"], ["FIGI2", "FIGI3"]],
            "security_id_count": [1, 2],
        }
    )
    linked = attach_identity(actions, mapping)
    assert linked["permanent_security_id"].to_list() == ["FIGI1", None, None]
    assert linked["identity_link_status"].to_list() == [
        "unique_directory_link",
        "ambiguous_directory_link",
        "missing_directory_link",
    ]
    metrics = quality(linked.with_columns(pl.col("execution_date").str.to_date()), "execution_date")
    assert metrics["rows"] == 3
    assert metrics["unique_identity_links"] == 1


def test_identity_map_reconciles_nullable_reference_schema(tmp_path: Path):
    active = tmp_path / "active"
    inactive = tmp_path / "inactive"
    active.mkdir()
    inactive.mkdir()
    pl.DataFrame(
        {
            "ticker": ["ONE"],
            "permanent_security_id": ["FIGI1"],
            "delisted_utc": [None],
        }
    ).write_parquet(active / "ticker_snapshot.parquet")
    pl.DataFrame(
        {
            "ticker": ["ONE"],
            "permanent_security_id": ["FIGI1"],
            "delisted_utc": ["2020-01-01"],
        }
    ).write_parquet(inactive / "ticker_snapshot.parquet")

    result = identity_map(active, inactive)

    assert result["ticker"].to_list() == ["ONE"]
    assert result["security_id_count"].to_list() == [1]
