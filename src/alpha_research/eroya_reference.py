"""Prospective Eroya reference-data capture with immutable request receipts.

This module deliberately separates source capture from research admission.  A
successful HTTP response is evidence that a source was observed at a time; it
is not by itself proof that the response has permanent identifiers or complete
corporate-action semantics.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json
import time

import polars as pl


DEFAULT_BASE_URL = "https://api.eroya.co/v1/"
COMMON_STOCK_TYPES = frozenset({"CS", "COMMON_STOCK", "COMMON STOCK"})
KNOWN_PROVIDER_PAGINATION_HOSTS = frozenset({"api.massive.com", "api.polygon.io"})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()


def redact_url(url: str) -> str:
    """Remove credential-shaped query parameters before persisting a URL."""
    parsed = urlparse(url)
    blocked = {"apikey", "api_key", "token", "access_token", "key"}
    query = [(k, v) for k, v in parse_qsl(parsed.query) if k.lower() not in blocked]
    return urlunparse(parsed._replace(query=urlencode(query)))


def normalize_pagination_target(next_url: str, base_url: str) -> str:
    """Route a provider-leaked cursor URL back through the Eroya gateway.

    Eroya's passthrough response can contain an upstream Massive/Polygon URL.
    Calling that host would both bypass the selected source and reject the
    Eroya credential, so only the cursor-bearing path is retained.
    """
    parsed = urlparse(next_url)
    base_host = urlparse(base_url).netloc
    if not parsed.netloc or parsed.netloc == base_host:
        return next_url
    if parsed.netloc not in KNOWN_PROVIDER_PAGINATION_HOSTS:
        raise ValueError("pagination left Eroya for an unknown host")
    path = parsed.path
    for prefix in ("/v3/", "/v2/", "/v1/"):
        if path.startswith(prefix):
            path = path[len(prefix) :]
            break
    return f"{path.lstrip('/')}?{parsed.query}" if parsed.query else path.lstrip("/")


@dataclass(frozen=True)
class CapturedResponse:
    payload: Mapping[str, Any]
    receipt: Mapping[str, Any]


Transport = Callable[[str, Mapping[str, str]], tuple[int, Mapping[str, str], bytes]]


class EroyaRequestError(RuntimeError):
    def __init__(self, status: int, receipt: Mapping[str, Any], payload: Mapping[str, Any]):
        super().__init__(f"Eroya returned HTTP {status} for {receipt['request_url']}")
        self.status = status
        self.receipt = receipt
        self.payload = payload


class EroyaClient:
    """Small dependency-free client whose transport can be replaced in tests."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport | None = None,
        clock: Callable[[], datetime] = _utc_now,
        request_interval_seconds: float = 0.0,
    ) -> None:
        if not api_key:
            raise ValueError("an Eroya API key is required")
        self._api_key = api_key
        self.base_url = base_url.rstrip("/") + "/"
        self._transport = transport or self._urlopen_transport
        self._clock = clock
        self._request_interval_seconds = request_interval_seconds
        self._last_request_monotonic: float | None = None

    def _pace(self) -> None:
        if self._request_interval_seconds <= 0:
            return
        now = time.monotonic()
        if self._last_request_monotonic is not None:
            remaining = self._request_interval_seconds - (now - self._last_request_monotonic)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_monotonic = time.monotonic()

    def _urlopen_transport(
        self, url: str, headers: Mapping[str, str]
    ) -> tuple[int, Mapping[str, str], bytes]:
        request = Request(url, headers=dict(headers))
        for attempt in range(4):
            try:
                with urlopen(request, timeout=60) as response:  # noqa: S310 - fixed/validated host
                    return response.status, dict(response.headers.items()), response.read()
            except HTTPError as error:
                body = error.read()
                if error.code not in {500, 502, 503, 504} or attempt == 3:
                    return error.code, dict(error.headers.items()), body
                time.sleep(2**attempt)
        raise AssertionError("unreachable retry state")

    def get(self, path: str, params: Mapping[str, Any] | None = None) -> CapturedResponse:
        base_host = urlparse(self.base_url).netloc
        target = urljoin(self.base_url, path.lstrip("/"))
        if urlparse(target).netloc != base_host:
            raise ValueError("refusing a request outside the configured Eroya host")
        encoded = urlencode({k: v for k, v in (params or {}).items() if v is not None})
        url = f"{target}?{encoded}" if encoded else target
        self._pace()
        requested_at = self._clock()
        status, response_headers, body = self._transport(
            url,
            {
                "Authorization": f"Bearer {self._api_key}",
                "Accept": "application/json",
                "User-Agent": "alpha-search-reference-capture/0.1",
            },
        )
        received_at = self._clock()
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            payload = {"raw_error": body.decode("utf-8", errors="replace")[:1000]}
        request_id = next(
            (v for k, v in response_headers.items() if k.lower() in {"x-request-id", "request-id"}),
            None,
        )
        receipt = {
            "source_id": "eroya",
            "request_url": redact_url(url),
            "requested_at": requested_at.isoformat(),
            "received_at": received_at.isoformat(),
            "http_status": status,
            "request_id": request_id,
            "body_sha256": sha256(body).hexdigest(),
            "body_bytes": len(body),
        }
        if status != 200:
            raise EroyaRequestError(status, receipt, payload)
        if not isinstance(payload, dict):
            raise ValueError("Eroya JSON response must be an object")
        return CapturedResponse(payload, receipt)

    def get_all(
        self, path: str, params: Mapping[str, Any] | None = None
    ) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
        """Follow provider-style ``next_url`` pagination on the same host."""
        records: list[Mapping[str, Any]] = []
        receipts: list[Mapping[str, Any]] = []
        for captured in self.iter_pages(path, params):
            page = captured.payload.get("results", captured.payload.get("data", []))
            records.extend(page)
            receipts.append(captured.receipt)
        return records, receipts

    def iter_pages(
        self, path: str, params: Mapping[str, Any] | None = None
    ):
        """Yield source pages so callers can checkpoint every response."""
        next_path: str | None = path
        next_params = params
        seen: set[str] = set()
        while next_path:
            marker = f"{next_path}|{sorted((next_params or {}).items())}"
            if marker in seen:
                raise ValueError("pagination cycle detected")
            seen.add(marker)
            captured = self.get(next_path, next_params)
            page = captured.payload.get("results", captured.payload.get("data", []))
            if not isinstance(page, list) or not all(isinstance(row, dict) for row in page):
                raise ValueError("Eroya page has no object-list results/data field")
            yield captured
            candidate = captured.payload.get("next_url")
            if candidate:
                next_path = normalize_pagination_target(str(candidate), self.base_url)
                next_params = None
            else:
                next_path = None


def normalize_ticker_snapshot(
    records: list[Mapping[str, Any]], *, observed_at: datetime
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Normalize one immutable directory observation without inventing identity."""
    observed = observed_at.astimezone(timezone.utc)
    normalized: list[dict[str, Any]] = []
    for row in records:
        ticker = str(row.get("ticker") or "").strip().upper()
        security_type = str(row.get("type") or "").strip().upper()
        stable_id = row.get("share_class_figi")
        market = str(row.get("market") or "").lower()
        locale = str(row.get("locale") or "").lower()
        active = bool(row.get("active", False))
        common = security_type in COMMON_STOCK_TYPES
        eligible = bool(ticker and stable_id and active and market == "stocks" and locale == "us" and common)
        normalized.append(
            {
                "permanent_security_id": stable_id,
                "issuer_id": row.get("cik"),
                "composite_figi": row.get("composite_figi"),
                "ticker": ticker or None,
                "security_type": security_type or None,
                "primary_exchange": row.get("primary_exchange"),
                "market": market or None,
                "locale": locale or None,
                "active": active,
                "delisted_utc": row.get("delisted_utc"),
                "source_last_updated_utc": row.get("last_updated_utc"),
                "observed_at": observed,
                "is_us_common_stock": common and market == "stocks" and locale == "us",
                "inclusion_flag": eligible,
                "inclusion_reason": "eligible" if eligible else "missing_or_ineligible_reference_fields",
                "source_id": "eroya",
                "source_record_id": str(stable_id or ticker or ""),
            }
        )
    frame = pl.DataFrame(normalized) if normalized else pl.DataFrame()
    rows = frame.height
    eligible_candidates = (
        frame.filter(pl.col("active") & pl.col("is_us_common_stock")).height if rows else 0
    )
    eligible = frame.filter(pl.col("inclusion_flag")).height if rows else 0
    duplicates = (
        frame.filter(pl.col("permanent_security_id").is_not_null())
        .select("permanent_security_id")
        .is_duplicated()
        .sum()
        if rows
        else 0
    )
    profile = {
        "grain": "one source ticker-directory row at one observed_at timestamp",
        "rows": rows,
        "active_us_common_stock_rows": eligible_candidates,
        "eligible_rows": eligible,
        "stable_id_coverage_for_active_us_common_stock": (
            eligible / eligible_candidates if eligible_candidates else 0.0
        ),
        "duplicate_non_null_permanent_security_ids": duplicates,
        "empty_tickers": frame["ticker"].null_count() if rows else 0,
        "decision": (
            "admissible_snapshot"
            if rows and eligible_candidates and eligible == eligible_candidates and duplicates == 0
            else "blocked_reference_quality"
        ),
    }
    return frame, profile


def write_immutable_capture(
    directory: Path,
    *,
    records: list[Mapping[str, Any]],
    receipts: list[Mapping[str, Any]],
    normalized: pl.DataFrame,
    profile: Mapping[str, Any],
) -> None:
    """Write a new capture directory and refuse replacement of prior evidence."""
    if directory.exists():
        raise FileExistsError(f"capture already exists: {directory}")
    directory.mkdir(parents=True)
    (directory / "raw_records.json").write_bytes(_canonical_json(records) + b"\n")
    (directory / "receipts.json").write_bytes(_canonical_json(receipts) + b"\n")
    (directory / "quality_profile.json").write_bytes(_canonical_json(profile) + b"\n")
    normalized.write_parquet(directory / "ticker_snapshot.parquet")


def pending_terminal_value(*, confirmed_cash: float | None = None) -> dict[str, Any]:
    """Causal fallback: recognize no terminal value before cash is confirmed."""
    if confirmed_cash is None:
        return {"value_per_share": 0.0, "status": "pending_unresolved", "provisional": True}
    if confirmed_cash < 0:
        raise ValueError("confirmed terminal cash cannot be negative")
    return {"value_per_share": float(confirmed_cash), "status": "confirmed_cash", "provisional": False}
