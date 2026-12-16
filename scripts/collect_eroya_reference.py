#!/usr/bin/env python3
"""Capture one complete Eroya ticker directory for prospective AlphaSearch04."""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path
import json
import os

from alpha_research.eroya_reference import (
    DEFAULT_BASE_URL,
    EroyaClient,
    normalize_ticker_snapshot,
    write_immutable_capture,
)


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--output-root", default="artifacts/alphasearch04/source_captures/eroya")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--api-key-env", default="EROYA_API_KEY")
    parser.add_argument("--as-of", help="Optional source-supported historical date; current Eroya spec has none")
    parser.add_argument(
        "--active", choices=("true", "false"), default="true",
        help="Capture active or inactive records; keep them in separate immutable captures",
    )
    parser.add_argument("--requests-per-minute", type=float, default=5.0)
    args = parser.parse_args()

    key = os.environ.get(args.api_key_env)
    if not key:
        print(json.dumps({"decision": "blocked_missing_credential", "missing_env": args.api_key_env}))
        return 2
    if args.requests_per_minute <= 0:
        raise ValueError("requests-per-minute must be positive")
    observed_at = datetime.now(timezone.utc)
    params = {"market": "stocks", "active": args.active, "limit": 1000, "sort": "ticker"}
    if args.as_of:
        params["date"] = args.as_of
    client = EroyaClient(
        key, base_url=args.base_url, request_interval_seconds=60.0 / args.requests_per_minute
    )
    records, receipts = client.get_all("reference/tickers", params)
    frame, profile = normalize_ticker_snapshot(records, observed_at=observed_at)
    capture_id = observed_at.strftime("%Y%m%dT%H%M%S.%fZ")
    destination = Path(args.output_root) / f"active_{args.active}" / capture_id
    write_immutable_capture(
        destination, records=records, receipts=receipts, normalized=frame, profile=profile
    )
    print(json.dumps({"capture": str(destination), **profile}, sort_keys=True))
    return 0 if profile["decision"] == "admissible_snapshot" else 3


if __name__ == "__main__":
    raise SystemExit(main())
