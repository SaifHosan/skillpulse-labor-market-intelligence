"""Offline-testable Socrata adapter for NYC Jobs dataset kpav-sd4t."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

NYC_DATASET_ID = "kpav-sd4t"
RAW_SCHEMA_VERSION = "nyc-jobs-raw-v1"


class Response(Protocol):
    def read(self) -> bytes: ...
    def __enter__(self) -> Response: ...
    def __exit__(self, *args: object) -> None: ...


OpenUrl = Callable[[Request, float], Response]


@dataclass(frozen=True)
class RequestPlan:
    dataset_id: str
    limit: int
    page_size: int
    start_date: str | None
    end_date: str | None
    snapshot_id: str
    output_dir: str


@dataclass(frozen=True)
class SnapshotManifest:
    schema_version: str
    source: str
    dataset_id: str
    snapshot_id: str
    retrieved_at: str
    row_count: int
    pages: tuple[str, ...]
    checksums_sha256: Mapping[str, str]


def build_plan(
    *,
    limit: int,
    page_size: int,
    start_date: date | None,
    end_date: date | None,
    snapshot_id: str,
    output_dir: Path,
    dataset_id: str = NYC_DATASET_ID,
) -> RequestPlan:
    """Validate and return a sanitized request plan."""
    if limit < 1 or page_size < 1 or page_size > 50000:
        raise ValueError("limit and page_size must be positive; page_size <= 50000")
    if start_date and end_date and end_date < start_date:
        raise ValueError("end_date precedes start_date")
    if not snapshot_id or any(
        char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
        for char in snapshot_id
    ):
        raise ValueError(
            "snapshot_id must contain only letters, numbers, hyphen, underscore"
        )
    return RequestPlan(
        dataset_id,
        limit,
        min(page_size, limit),
        start_date.isoformat() if start_date else None,
        end_date.isoformat() if end_date else None,
        snapshot_id,
        str(output_dir),
    )


def _open(request: Request, timeout: float) -> Response:
    return cast(Response, urlopen(request, timeout=timeout))  # noqa: S310


def _url(plan: RequestPlan, offset: int, count: int) -> str:
    params: dict[str, str] = {
        "$limit": str(count),
        "$offset": str(offset),
        "$order": "job_id",
    }
    filters = []
    if plan.start_date:
        filters.append(f"posting_date >= '{plan.start_date}T00:00:00.000'")
    if plan.end_date:
        filters.append(f"posting_date <= '{plan.end_date}T23:59:59.999'")
    if filters:
        params["$where"] = " AND ".join(filters)
    return f"https://data.cityofnewyork.us/resource/{plan.dataset_id}.json?{urlencode(params)}"


def ingest(
    plan: RequestPlan,
    *,
    opener: OpenUrl = _open,
    timeout: float = 30.0,
    retries: int = 3,
    pace_seconds: float = 0.1,
) -> SnapshotManifest:
    """Fetch paginated Socrata rows into an immutable page snapshot."""
    target = Path(plan.output_dir) / "raw" / "nyc_jobs" / plan.snapshot_id
    target.mkdir(parents=True, exist_ok=False)
    pages: list[str] = []
    checksums: dict[str, str] = {}
    total = 0
    try:
        while total < plan.limit:
            count = min(plan.page_size, plan.limit - total)
            request = Request(
                _url(plan, total, count), headers={"Accept": "application/json"}
            )
            for attempt in range(retries + 1):
                try:
                    with opener(request, timeout) as response:
                        payload: Any = json.loads(response.read().decode())
                    break
                except (HTTPError, URLError, TimeoutError) as error:
                    if attempt == retries:
                        raise RuntimeError(
                            f"NYC Jobs request failed: {error}"
                        ) from error
                    time.sleep(0.25 * (2**attempt))
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    raise ValueError("NYC Jobs returned invalid JSON") from error
            if not isinstance(payload, list) or any(
                not isinstance(row, Mapping) for row in payload
            ):
                raise ValueError("NYC Jobs response must be an array of objects")
            if not payload:
                break
            name = f"page-{len(pages):05d}.json"
            encoded = (
                json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
            ).encode()
            (target / name).write_bytes(encoded)
            pages.append(name)
            checksums[name] = hashlib.sha256(encoded).hexdigest()
            total += len(payload)
            if len(payload) < count:
                break
            if pace_seconds:
                time.sleep(pace_seconds)
        now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        manifest = SnapshotManifest(
            RAW_SCHEMA_VERSION,
            "nyc_jobs",
            plan.dataset_id,
            plan.snapshot_id,
            now,
            total,
            tuple(pages),
            checksums,
        )
        (target / "manifest.json").write_text(
            json.dumps(asdict(manifest), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return manifest
    except Exception:
        for child in target.glob("*"):
            child.unlink()
        target.rmdir()
        raise
