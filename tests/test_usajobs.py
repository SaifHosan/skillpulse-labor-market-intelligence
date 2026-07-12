"""Tests for USAJOBS ingestion without live network access."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.request import Request

import pytest

from skillpulse.data.usajobs import ingest_current, ingest_historical, write_snapshot


class FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.body = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self.body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_historical_file_writes_manifest(tmp_path: Path) -> None:
    source = tmp_path / "export.json"
    source.write_text(json.dumps([{"id": 2}, {"id": 1}]), encoding="utf-8")
    manifest = ingest_historical(source, tmp_path / "data")
    snapshot_dir = next((tmp_path / "data" / "raw" / "usajobs").iterdir())
    body = (snapshot_dir / "records.json").read_bytes()
    stored = json.loads((snapshot_dir / "manifest.json").read_text())
    assert manifest.row_count == 2
    assert stored["checksum_sha256"] == hashlib.sha256(body).hexdigest()
    assert stored["schema_version"] == "usajobs-raw-v1"


def test_current_search_follows_pages_and_sends_credentials(tmp_path: Path) -> None:
    requests: list[Request] = []

    def opener(request: Request, timeout: float) -> FakeResponse:
        requests.append(request)
        page = 2 if "Page=2" in request.full_url else 1
        return FakeResponse(
            {
                "SearchResult": {
                    "SearchResultItems": [{"page": page}],
                    "UserArea": {"Details": {"TotalPages": "2"}},
                }
            }
        )

    manifest = ingest_current(
        {"Keyword": "data science"},
        tmp_path,
        api_key="test-key",
        user_agent="test@example.invalid",
        opener=opener,
    )
    assert manifest.row_count == 2
    assert len(requests) == 2
    assert requests[0].get_header("Authorization-key") == "test-key"
    assert "Keyword=data+science" in requests[0].full_url


def test_current_search_requires_credentials(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="required"):
        ingest_current({}, tmp_path, api_key="", user_agent="")


def test_snapshot_is_immutable(tmp_path: Path) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    write_snapshot([], source="test", destination=tmp_path, retrieved_at=now)
    with pytest.raises(FileExistsError):
        write_snapshot([], source="test", destination=tmp_path, retrieved_at=now)
