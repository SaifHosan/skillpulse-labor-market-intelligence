"""USAJOBS ingestion with immutable, auditable raw snapshots."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SCHEMA_VERSION = "usajobs-raw-v1"
SEARCH_URL = "https://data.usajobs.gov/api/search"


class Response(Protocol):
    """Minimal response interface used by the injectable HTTP transport."""

    def read(self) -> bytes: ...

    def __enter__(self) -> Response: ...

    def __exit__(self, *args: object) -> None: ...


OpenUrl = Callable[[Request, float], Response]


@dataclass(frozen=True)
class SnapshotManifest:
    """Provenance recorded beside each immutable raw snapshot."""

    source: str
    retrieved_at: str
    schema_version: str
    row_count: int
    checksum_sha256: str
    snapshot_file: str


def _default_open(request: Request, timeout: float) -> Response:
    return cast(Response, urlopen(request, timeout=timeout))  # noqa: S310


def _request_json(
    request: Request,
    *,
    opener: OpenUrl,
    timeout: float,
    retries: int,
) -> Any:
    for attempt in range(retries + 1):
        try:
            with opener(request, timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError) as error:
            retryable = not isinstance(error, HTTPError) or error.code in {
                429,
                500,
                502,
                503,
                504,
            }
            if attempt == retries or not retryable:
                raise RuntimeError(f"USAJOBS request failed: {error}") from error
            time.sleep(0.25 * (2**attempt))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("USAJOBS returned invalid JSON") from error
    raise AssertionError("unreachable")


def _records(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, Mapping)]
    if not isinstance(payload, Mapping):
        raise ValueError("USAJOBS payload must be a JSON object or array")
    search_result = payload.get("SearchResult")
    if isinstance(search_result, Mapping):
        items = search_result.get("SearchResultItems", [])
    else:
        items = payload.get("SearchResultItems", payload.get("items", []))
    if not isinstance(items, list):
        raise ValueError("USAJOBS records field must be an array")
    return [item for item in items if isinstance(item, Mapping)]


def write_snapshot(
    records: list[Mapping[str, Any]],
    *,
    source: str,
    destination: Path,
    retrieved_at: datetime | None = None,
) -> SnapshotManifest:
    """Write records and provenance without overwriting an existing snapshot."""
    timestamp = (retrieved_at or datetime.now(UTC)).astimezone(UTC)
    stamp = timestamp.strftime("%Y%m%dT%H%M%S.%fZ")
    directory = destination / "raw" / "usajobs" / stamp
    directory.mkdir(parents=True, exist_ok=False)
    snapshot = directory / "records.json"
    body = json.dumps(
        records, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    encoded = (body + "\n").encode("utf-8")
    snapshot.write_bytes(encoded)
    manifest = SnapshotManifest(
        source=source,
        retrieved_at=timestamp.isoformat().replace("+00:00", "Z"),
        schema_version=SCHEMA_VERSION,
        row_count=len(records),
        checksum_sha256=hashlib.sha256(encoded).hexdigest(),
        snapshot_file=snapshot.name,
    )
    (directory / "manifest.json").write_text(
        json.dumps(asdict(manifest), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def ingest_historical(
    source: str | Path,
    destination: Path,
    *,
    opener: OpenUrl = _default_open,
    timeout: float = 30.0,
) -> SnapshotManifest:
    """Ingest a credential-free historical JSON export from a file or HTTPS URL."""
    source_text = str(source)
    if source_text.startswith("https://"):
        payload = _request_json(
            Request(source_text, headers={"Accept": "application/json"}),
            opener=opener,
            timeout=timeout,
            retries=2,
        )
    else:
        try:
            payload = json.loads(Path(source).read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError("historical USAJOBS file contains invalid JSON") from error
    return write_snapshot(
        _records(payload), source=source_text, destination=destination
    )


def ingest_current(
    query: Mapping[str, str],
    destination: Path,
    *,
    api_key: str,
    user_agent: str,
    opener: OpenUrl = _default_open,
    timeout: float = 30.0,
    retries: int = 3,
    max_pages: int = 100,
) -> SnapshotManifest:
    """Fetch all available current-search pages and persist one raw snapshot."""
    if not api_key.strip() or not user_agent.strip():
        raise ValueError("USAJOBS API key and user agent email are required")
    if max_pages < 1:
        raise ValueError("max_pages must be positive")
    headers = {
        "Authorization-Key": api_key,
        "User-Agent": user_agent,
        "Host": "data.usajobs.gov",
    }
    records: list[Mapping[str, Any]] = []
    page = 1
    total_pages = 1
    while page <= min(total_pages, max_pages):
        params = dict(query)
        params["Page"] = str(page)
        url = f"{SEARCH_URL}?{urlencode(params)}"
        payload = _request_json(
            Request(url, headers=headers),
            opener=opener,
            timeout=timeout,
            retries=retries,
        )
        records.extend(_records(payload))
        result = payload.get("SearchResult", {}) if isinstance(payload, Mapping) else {}
        user_area = result.get("UserArea", {}) if isinstance(result, Mapping) else {}
        details = user_area.get("Details", {}) if isinstance(user_area, Mapping) else {}
        try:
            total_pages = max(1, int(details.get("TotalPages", 1)))
        except (TypeError, ValueError):
            total_pages = 1
        page += 1
    source = f"{SEARCH_URL}?{urlencode(dict(query))}"
    return write_snapshot(records, source=source, destination=destination)
