#!/usr/bin/env python3
"""Capture Eroya split/dividend history and a ticker-event capability sample."""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os

from alpha_research.eroya_reference import DEFAULT_BASE_URL, EroyaClient


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()


def write_new(path: Path, value: object) -> None:
    if path.exists():
        raise FileExistsError(f"refusing to replace evidence: {path}")
    path.write_bytes(canonical(value) + b"\n")


def profile(records: list[dict], *, date_field: str) -> dict:
    ids = [row.get("id") for row in records]
    tickers = [str(row.get("ticker") or "").strip().upper() for row in records]
    dates = [row.get(date_field) for row in records if row.get(date_field)]
    return {
        "rows": len(records),
        "unique_event_ids": len(set(ids)),
        "missing_event_ids": sum(value is None for value in ids),
        "duplicate_event_rows": len(ids) - len(set(ids)),
        "unique_tickers": len(set(tickers)),
        "empty_tickers": sum(not value for value in tickers),
        "minimum_event_date": min(dates) if dates else None,
        "maximum_event_date": max(dates) if dates else None,
    }


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--start", default="2021-01-01")
    parser.add_argument("--ticker-event-sample", default="AAPL")
    parser.add_argument("--output-root", default="artifacts/alphasearch04/source_captures/eroya_actions")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--api-key-env", default="EROYA_API_KEY")
    args = parser.parse_args()
    key = os.environ.get(args.api_key_env)
    if not key:
        print(json.dumps({"decision": "blocked_missing_credential", "missing_env": args.api_key_env}))
        return 2

    observed_at = datetime.now(timezone.utc)
    client = EroyaClient(key, base_url=args.base_url)
    splits, split_receipts = client.get_all(
        "reference/splits",
        {"execution_date.gte": args.start, "limit": 1000, "sort": "execution_date", "order": "asc"},
    )
    dividends, dividend_receipts = client.get_all(
        "reference/dividends",
        {"ex_dividend_date.gte": args.start, "limit": 1000, "sort": "ex_dividend_date", "order": "asc"},
    )
    event = client.get(f"reference/tickers/{args.ticker_event_sample}/events")
    quality = {
        "grain": "one provider corporate-action event",
        "captured_at": observed_at.isoformat(),
        "requested_start": args.start,
        "splits": profile(splits, date_field="execution_date"),
        "dividends": profile(dividends, date_field="ex_dividend_date"),
        "ticker_event_capability": {
            "ticker": args.ticker_event_sample,
            "available": event.receipt["http_status"] == 200,
            "result_sha256": sha256(canonical(event.payload.get("results"))).hexdigest(),
        },
        "terminal_consideration_coverage": False,
        "decision": "usable_adjustment_inputs_not_complete_terminal_actions",
    }
    destination = Path(args.output_root) / observed_at.strftime("%Y%m%dT%H%M%S.%fZ")
    destination.mkdir(parents=True)
    write_new(destination / "splits.json", splits)
    write_new(destination / "split_receipts.json", split_receipts)
    write_new(destination / "dividends.json", dividends)
    write_new(destination / "dividend_receipts.json", dividend_receipts)
    write_new(destination / "ticker_event_sample.json", event.payload)
    write_new(destination / "ticker_event_receipt.json", event.receipt)
    write_new(destination / "quality_profile.json", quality)
    print(json.dumps({"capture": str(destination), **quality}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
