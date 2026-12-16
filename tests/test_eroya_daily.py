from pathlib import Path
import gzip
import json

from alpha_research.eroya_daily import normalize_capture, write_normalized


def test_daily_capture_normalizes_partition_date_and_receipt(tmp_path: Path):
    capture = tmp_path / "capture"
    (capture / "files").mkdir(parents=True)
    (capture / "receipts").mkdir()
    with gzip.open(capture / "files" / "2026-09-03.csv.gz", "wt") as handle:
        handle.write("ticker,volume,open,close,high,low,window_start,transactions\n")
        handle.write("abc,100,10,11,12,9,1788408000000000000,7\n")
    receipt = {
        "session_date": "2026-09-03", "source_key": "key", "source_last_modified": "2026-09-04T15:00:00Z",
        "expected_bytes": 1, "downloaded_bytes": 1, "sha256": "abc", "download_completed_at": "2026-09-04T15:01:00Z",
    }
    (capture / "receipts" / "2026-09-03.json").write_text(json.dumps(receipt))
    frame, manifest, profile = normalize_capture(capture)
    assert frame["ticker"].to_list() == ["ABC"]
    assert str(frame["trade_date"][0]) == "2026-09-03"
    assert manifest.height == 1
    assert profile["decision"] == "schema_and_arrival_ready_adjustment_unverified"
    write_normalized(capture)
    assert (capture / "normalized_v2" / "daily_prices.parquet").exists()
