#!/usr/bin/env python3
"""Capture Eroya split/dividend history and a ticker-event capability sample."""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os

from alpha_research.eroya_reference import (
    DEFAULT_BASE_URL,
    EroyaClient,
    EroyaRequestError,
    normalize_pagination_target,
)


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


def collect_checkpointed(
    client: EroyaClient,
    destination: Path,
    name: str,
    path: str,
    params: dict,
    *,
    page_budget: int,
) -> tuple[list[dict], bool]:
    pages = destination / name / "pages"
    receipts = destination / name / "receipts"
    pages.mkdir(parents=True, exist_ok=True)
    receipts.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    existing = sorted(pages.glob("*.json"))
    for page_path in existing:
        payload = json.loads(page_path.read_text())
        records.extend(payload.get("results", payload.get("data", [])))
    complete = destination / name / "complete.json"
    if complete.exists():
        return records, True
    page_no = len(existing)
    if existing:
        last_payload = json.loads(existing[-1].read_text())
        candidate = last_payload.get("next_url")
        if not candidate:
            write_new(complete, {"pages": page_no, "rows": len(records)})
            return records, True
        path = normalize_pagination_target(str(candidate), client.base_url)
        params = None
    try:
        new_pages = 0
        for page_no, captured in enumerate(client.iter_pages(path, params), start=page_no + 1):
            write_new(pages / f"{page_no:06d}.json", captured.payload)
            write_new(receipts / f"{page_no:06d}.json", captured.receipt)
            records.extend(captured.payload.get("results", captured.payload.get("data", [])))
            new_pages += 1
            if new_pages >= page_budget and captured.payload.get("next_url"):
                return records, False
    except EroyaRequestError as error:
        failure = destination / name / f"failure_{page_no + 1:06d}.json"
        write_new(
            failure,
            {"status": error.status, "receipt": error.receipt, "payload": error.payload},
        )
        raise
    write_new(complete, {"pages": page_no, "rows": len(records)})
    return records, True


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--start", default="2021-01-01")
    parser.add_argument("--end")
    parser.add_argument("--ticker-event-sample", default="AAPL")
    parser.add_argument("--skip-ticker-event-sample", action="store_true")
    parser.add_argument("--output-root", default="artifacts/alphasearch04/source_captures/eroya_actions")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--api-key-env", default="EROYA_API_KEY")
    parser.add_argument("--resume-dir", help="Resume an existing checkpointed capture directory")
    parser.add_argument("--page-budget", type=int, default=40, help="Maximum new pages per dataset in one process")
    parser.add_argument("--requests-per-minute", type=float, default=5.0)
    args = parser.parse_args()
    key = os.environ.get(args.api_key_env)
    if not key:
        print(json.dumps({"decision": "blocked_missing_credential", "missing_env": args.api_key_env}))
        return 2
    if args.requests_per_minute <= 0 or args.page_budget <= 0:
        raise ValueError("requests-per-minute and page-budget must be positive")

    observed_at = datetime.now(timezone.utc)
    client = EroyaClient(
        key, base_url=args.base_url, request_interval_seconds=60.0 / args.requests_per_minute
    )
    destination = (
        Path(args.resume_dir)
        if args.resume_dir
        else Path(args.output_root) / observed_at.strftime("%Y%m%dT%H%M%S.%fZ")
    )
    if args.resume_dir:
        if not (destination / "run.json").exists():
            raise FileNotFoundError(f"resume directory has no run.json: {destination}")
    else:
        destination.mkdir(parents=True)
        write_new(destination / "run.json", {"captured_at": observed_at.isoformat(), "requested_start": args.start, "requested_end": args.end})
    split_params = {"execution_date.gte": args.start, "limit": 1000, "sort": "execution_date", "order": "asc"}
    dividend_params = {"ex_dividend_date.gte": args.start, "limit": 1000, "sort": "ex_dividend_date", "order": "asc"}
    if args.end:
        split_params["execution_date.lte"] = args.end
        dividend_params["ex_dividend_date.lte"] = args.end
    splits, splits_complete = collect_checkpointed(
        client, destination, "splits", "reference/splits",
        split_params,
        page_budget=args.page_budget,
    )
    if not splits_complete:
        print(json.dumps({"capture": str(destination), "decision": "checkpoint_incomplete", "dataset": "splits"}))
        return 4
    dividends, dividends_complete = collect_checkpointed(
        client, destination, "dividends", "reference/dividends",
        dividend_params,
        page_budget=args.page_budget,
    )
    if not dividends_complete:
        print(json.dumps({"capture": str(destination), "decision": "checkpoint_incomplete", "dataset": "dividends"}))
        return 4
    event = None if args.skip_ticker_event_sample else client.get(
        f"reference/tickers/{args.ticker_event_sample}/events"
    )
    quality = {
        "grain": "one provider corporate-action event",
        "captured_at": observed_at.isoformat(),
        "requested_start": args.start,
        "splits": profile(splits, date_field="execution_date"),
        "dividends": profile(dividends, date_field="ex_dividend_date"),
        "ticker_event_capability": None if event is None else {
            "ticker": args.ticker_event_sample,
            "available": event.receipt["http_status"] == 200,
            "result_sha256": sha256(canonical(event.payload.get("results"))).hexdigest(),
        },
        "terminal_consideration_coverage": False,
        "decision": "usable_adjustment_inputs_not_complete_terminal_actions",
    }
    if event is not None:
        write_new(destination / "ticker_event_sample.json", event.payload)
        write_new(destination / "ticker_event_receipt.json", event.receipt)
    write_new(destination / "quality_profile.json", quality)
    print(json.dumps({"capture": str(destination), **quality}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
