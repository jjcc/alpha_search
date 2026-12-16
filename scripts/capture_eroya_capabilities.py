#!/usr/bin/env python3
"""Persist small live receipts proving Eroya reference/action capabilities."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import os

from alpha_research.eroya_reference import EroyaClient


def write_new(path: Path, value: object) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def main() -> int:
    key = os.environ.get("EROYA_API_KEY")
    if not key:
        print(json.dumps({"decision": "blocked_missing_credential"}))
        return 2
    captured_at = datetime.now(timezone.utc)
    destination = Path("artifacts/alphasearch04/source_captures/eroya_capabilities") / captured_at.strftime(
        "%Y%m%dT%H%M%S.%fZ"
    )
    destination.mkdir(parents=True)
    client = EroyaClient(key, request_interval_seconds=12.0)
    calls = {
        "ticker_event": ("reference/tickers/AAPL/events", None),
        "splits": ("reference/splits", {"ticker": "AAPL", "limit": 1}),
        "dividends": ("reference/dividends", {"ticker": "AAPL", "limit": 1}),
    }
    summary = {"captured_at": captured_at.isoformat(), "capabilities": {}}
    for name, (path, params) in calls.items():
        response = client.get(path, params)
        write_new(destination / f"{name}_sample.json", response.payload)
        write_new(destination / f"{name}_receipt.json", response.receipt)
        results = response.payload.get("results")
        if isinstance(results, list):
            result_keys = sorted(results[0]) if results else []
        elif isinstance(results, dict):
            result_keys = sorted(results)
        else:
            result_keys = []
        summary["capabilities"][name] = {
            "http_status": response.receipt["http_status"],
            "request_id_present": bool(response.receipt.get("request_id")),
            "result_keys": result_keys,
        }
    summary["decision"] = (
        "reference_actions_available"
        if all(item["http_status"] == 200 for item in summary["capabilities"].values())
        else "blocked_capability"
    )
    write_new(destination / "quality_profile.json", summary)
    print(json.dumps({"capture": str(destination), **summary}, sort_keys=True))
    return 0 if summary["decision"] == "reference_actions_available" else 3


if __name__ == "__main__":
    raise SystemExit(main())
