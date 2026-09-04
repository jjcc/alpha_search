from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from alpha_research.eroya_reference import (
    EroyaClient,
    normalize_ticker_snapshot,
    normalize_pagination_target,
    pending_terminal_value,
    redact_url,
    write_immutable_capture,
)


def test_capture_redacts_key_and_normalizes_complete_stable_identity(tmp_path: Path):
    now = datetime(2026, 9, 3, 15, tzinfo=timezone.utc)
    ticks = iter([now, now + timedelta(seconds=1)])

    def transport(url, headers):
        assert headers["Authorization"] == "Bearer secret"
        return 200, {"X-Request-Id": "req-1"}, (
            b'{"results":[{"ticker":"ABC","market":"stocks","locale":"us",'
            b'"type":"CS","active":true,"share_class_figi":"BBG001",'
            b'"composite_figi":"BBG000","cik":"1","primary_exchange":"XNAS"}]}'
        )

    client = EroyaClient("secret", transport=transport, clock=lambda: next(ticks))
    records, receipts = client.get_all("reference/tickers", {"apiKey": "secret"})
    frame, profile = normalize_ticker_snapshot(records, observed_at=now)
    assert profile["decision"] == "admissible_snapshot"
    assert receipts[0]["request_id"] == "req-1"
    assert "secret" not in receipts[0]["request_url"]
    destination = tmp_path / "capture"
    write_immutable_capture(
        destination, records=records, receipts=receipts, normalized=frame, profile=profile
    )
    with pytest.raises(FileExistsError):
        write_immutable_capture(
            destination, records=records, receipts=receipts, normalized=frame, profile=profile
        )


def test_missing_figi_blocks_snapshot():
    rows = [{"ticker": "ABC", "market": "stocks", "locale": "us", "type": "CS", "active": True}]
    _, profile = normalize_ticker_snapshot(rows, observed_at=datetime.now(timezone.utc))
    assert profile["stable_id_coverage_for_active_us_common_stock"] == 0
    assert profile["decision"] == "blocked_reference_quality"


def test_terminal_value_is_zero_until_confirmed():
    assert pending_terminal_value()["value_per_share"] == 0
    assert pending_terminal_value()["provisional"]
    assert pending_terminal_value(confirmed_cash=4.25)["value_per_share"] == 4.25
    with pytest.raises(ValueError):
        pending_terminal_value(confirmed_cash=-1)


def test_redact_url_removes_multiple_credential_spellings():
    clean = redact_url("https://api.eroya.co/v1/x?apiKey=a&token=b&ticker=ABC")
    assert clean == "https://api.eroya.co/v1/x?ticker=ABC"


def test_provider_pagination_is_routed_back_through_eroya():
    target = normalize_pagination_target(
        "https://api.massive.com/v3/reference/tickers?cursor=abc",
        "https://api.eroya.co/v1/",
    )
    assert target == "reference/tickers?cursor=abc"
    with pytest.raises(ValueError):
        normalize_pagination_target(
            "https://untrusted.example/v3/reference/tickers?cursor=abc",
            "https://api.eroya.co/v1/",
        )
