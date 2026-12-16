#!/usr/bin/env python3
"""Download dated Eroya U.S. daily files with credential-free receipts."""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import json
import os

from alpha_research.eroya_reference import DEFAULT_BASE_URL, EroyaClient


def encoded(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode() + b"\n"


def write_new(path: Path, value: object) -> None:
    if path.exists():
        raise FileExistsError(f"refusing to replace evidence: {path}")
    path.write_bytes(encoded(value))


def download(url: str, destination: Path) -> tuple[int, str]:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Eroya returned an invalid presigned URL")
    partial = destination.with_suffix(destination.suffix + ".partial")
    digest = sha256()
    size = 0
    with urlopen(Request(url, headers={"User-Agent": "alpha-search-price-capture/0.1"}), timeout=120) as response:  # noqa: S310
        with partial.open("xb") as handle:
            while chunk := response.read(1024 * 1024):
                handle.write(chunk)
                digest.update(chunk)
                size += len(chunk)
    partial.rename(destination)
    return size, digest.hexdigest()


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--dataset", default="us-stocks-day-aggs")
    parser.add_argument("--output-root", default="artifacts/alphasearch04/source_captures/eroya_daily")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--api-key-env", default="EROYA_API_KEY")
    parser.add_argument("--requests-per-minute", type=float, default=5.0)
    args = parser.parse_args()
    key = os.environ.get(args.api_key_env)
    if not key:
        print(json.dumps({"decision": "blocked_missing_credential", "missing_env": args.api_key_env}))
        return 2
    if args.requests_per_minute <= 0:
        raise ValueError("requests-per-minute must be positive")

    captured_at = datetime.now(timezone.utc)
    destination = Path(args.output_root) / captured_at.strftime("%Y%m%dT%H%M%S.%fZ")
    files_dir = destination / "files"
    receipts_dir = destination / "receipts"
    files_dir.mkdir(parents=True)
    receipts_dir.mkdir(parents=True)
    client = EroyaClient(
        key, base_url=args.base_url, request_interval_seconds=60.0 / args.requests_per_minute
    )
    listing = client.get(
        "flatfiles/list", {"dataset": args.dataset, "start": args.start, "end": args.end}
    )
    write_new(destination / "listing.json", listing.payload)
    write_new(destination / "listing_receipt.json", listing.receipt)
    listed_files = listing.payload.get("files", [])
    completed = []
    for item in listed_files:
        session_date = str(item["date"])
        target = files_dir / f"{session_date}.csv.gz"
        url_response = client.get(
            "flatfiles/url", {"dataset": args.dataset, "date": session_date, "expiresIn": 900}
        )
        signed_url = url_response.payload.get("url")
        if not signed_url:
            raise ValueError(f"missing presigned URL for {session_date}")
        size, digest = download(str(signed_url), target)
        receipt = {
            "dataset": args.dataset,
            "session_date": session_date,
            "source_key": item.get("key"),
            "source_last_modified": item.get("lastModified"),
            "expected_bytes": item.get("sizeBytes"),
            "downloaded_bytes": size,
            "sha256": digest,
            "download_completed_at": datetime.now(timezone.utc).isoformat(),
            "url_request_receipt": url_response.receipt,
            "presigned_url_persisted": False,
        }
        write_new(receipts_dir / f"{session_date}.json", receipt)
        completed.append(receipt)
    quality = {
        "grain": "one all-market aggregate file per U.S. trading session",
        "dataset": args.dataset,
        "requested_start": args.start,
        "requested_end": args.end,
        "listed_files": len(listed_files),
        "downloaded_files": len(completed),
        "bytes_match": all(r["expected_bytes"] == r["downloaded_bytes"] for r in completed),
        "unique_session_dates": len({r["session_date"] for r in completed}),
        "arrival_timestamps_present": all(bool(r["source_last_modified"]) for r in completed),
        "decision": "complete" if len(completed) == len(listed_files) else "incomplete",
    }
    write_new(destination / "quality_profile.json", quality)
    print(json.dumps({"capture": str(destination), **quality}, sort_keys=True))
    return 0 if quality["decision"] == "complete" and quality["bytes_match"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
