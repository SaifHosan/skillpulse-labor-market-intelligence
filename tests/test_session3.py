"""Offline Session 3 ingestion, schema, transform, Parquet, and validation tests."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request

import duckdb
import pytest

from skillpulse.cli import main
from skillpulse.data.canonical import (
    CANONICAL_SCHEMA_VERSION,
    JobPosting,
    canonical_posting_id,
    transform_nyc_job,
    transform_usajobs,
)
from skillpulse.data.nyc_jobs import build_plan, ingest
from skillpulse.processing.postings import create_view, transform_records, validate

NOW = datetime(2026, 1, 2, tzinfo=UTC)
NYC = {
    "job_id": "123",
    "business_title": "Data Analyst",
    "agency": "TEST AGENCY",
    "work_location": "Manhattan",
    "posting_date": "2026-01-01T00:00:00.000",
    "post_until": "2026-02-01T00:00:00.000",
    "posting_updated": "2026-01-02T00:00:00.000",
    "salary_range_from": "70000",
    "salary_range_to": "90000",
    "salary_frequency": "Annual",
    "job_description": "Analyze sanitized data.",
    "minimum_qual_requirements": "Synthetic requirement",
    "preferred_skills": "SQL",
}
USA = {
    "MatchedObjectDescriptor": {
        "PositionID": "USA-1",
        "PositionTitle": "Analyst",
        "OrganizationName": "Agency",
        "PositionURI": "https://example.invalid/USA-1",
        "PublicationStartDate": "2026-01-01T00:00:00Z",
        "ApplicationCloseDate": "2026-02-01T00:00:00Z",
        "PositionRemuneration": [
            {
                "MinimumRange": "80000",
                "MaximumRange": "100000",
                "RateIntervalCode": "Per Year",
            }
        ],
        "UserArea": {"Details": {"JobSummary": "Synthetic summary"}},
    }
}


class Response:
    def __init__(self, payload: Any) -> None:
        self.payload = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self.payload

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_plan_serializes_filters_and_dry_run_has_no_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = build_plan(
        limit=3,
        page_size=2,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 2, 1),
        snapshot_id="snap",
        output_dir=tmp_path,
    )
    requests: list[Request] = []
    pages = [[NYC, NYC], [NYC]]

    def opener(request: Request, timeout: float) -> Response:
        requests.append(request)
        return Response(pages.pop(0))

    manifest = ingest(plan, opener=opener, pace_seconds=0)
    assert manifest.row_count == 3 and len(requests) == 2
    assert (
        "%24limit=2" in requests[0].full_url and "%24offset=2" in requests[1].full_url
    )
    assert (
        main(
            [
                "ingest",
                "nyc-jobs",
                "--limit",
                "1",
                "--snapshot-id",
                "dry",
                "--output-dir",
                str(tmp_path / "dry"),
                "--dry-run",
            ]
        )
        == 0
    )
    assert (
        '"dataset_id": "kpav-sd4t"' in capsys.readouterr().out
        and not (tmp_path / "dry").exists()
    )


def test_ingest_retry_malformed_manifest_and_immutable(tmp_path: Path) -> None:
    plan = build_plan(
        limit=1,
        page_size=1,
        start_date=None,
        end_date=None,
        snapshot_id="snap",
        output_dir=tmp_path,
    )
    calls = 0

    def retry(request: Request, timeout: float) -> Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise URLError("offline synthetic failure")
        return Response([NYC])

    manifest = ingest(plan, opener=retry, pace_seconds=0)
    page = tmp_path / "raw" / "nyc_jobs" / "snap" / "page-00000.json"
    assert calls == 2 and manifest.checksums_sha256[page.name]
    with pytest.raises(FileExistsError):
        ingest(plan, opener=retry)
    bad = build_plan(
        limit=1,
        page_size=1,
        start_date=None,
        end_date=None,
        snapshot_id="bad",
        output_dir=tmp_path,
    )
    with pytest.raises(ValueError, match="array"):
        ingest(bad, opener=lambda request, timeout: Response({"error": True}))


def test_schema_and_both_source_contracts() -> None:
    nyc = transform_nyc_job(NYC, "snap-n", NOW)
    usa = transform_usajobs(USA, "snap-u", NOW)
    assert (
        set(nyc.model_dump()) == set(usa.model_dump()) == set(JobPosting.model_fields)
    )
    assert nyc.schema_version == usa.schema_version == CANONICAL_SCHEMA_VERSION
    assert nyc.posting_id == canonical_posting_id("nyc_jobs", "123")
    assert (
        nyc.ingested_at.tzinfo == UTC
        and nyc.deterministic_json() == nyc.deterministic_json()
    )
    assert nyc.raw_hash and usa.source_url
    assert nyc.date_closed == datetime(2026, 2, 1, tzinfo=UTC)
    legacy = transform_nyc_job(
        {key: value for key, value in NYC.items() if key != "post_until"}, "snap-n", NOW
    )
    assert legacy.date_closed == datetime(2026, 1, 2, tzinfo=UTC)
    with pytest.raises(ValueError):
        transform_nyc_job({"job_id": "x"}, "snap", NOW)
    with pytest.raises(ValueError):
        JobPosting(**{**nyc.model_dump(), "salary_min": 2, "salary_max": 1})
    with pytest.raises(ValueError):
        JobPosting(
            **{
                **nyc.model_dump(),
                "date_posted": NOW,
                "date_closed": datetime(2025, 1, 1, tzinfo=UTC),
            }
        )


def test_parquet_view_validation_and_overwrite(tmp_path: Path) -> None:
    transform_records(
        [NYC, {"job_id": "bad"}],
        source="nyc_jobs",
        snapshot_id="n",
        transformer=transform_nyc_job,
        output_root=tmp_path,
        ingested_at=NOW,
    )
    transform_records(
        [USA],
        source="usajobs",
        snapshot_id="u",
        transformer=transform_usajobs,
        output_root=tmp_path,
        ingested_at=NOW,
    )
    root = tmp_path / "processed" / "job_postings"
    parquet = next(
        root.glob("schema_version=*/source=nyc_jobs/snapshot_id=n/*.parquet")
    )
    connection = duckdb.connect()
    create_view(connection, root)
    assert connection.execute(
        "SELECT count(*), count(DISTINCT source) FROM canonical_job_postings"
    ).fetchone() == (2, 2)
    assert [
        row[0]
        for row in connection.execute(
            f"DESCRIBE SELECT * FROM read_parquet('{parquet.as_posix()}')"
        ).fetchall()
    ] == list(JobPosting.model_fields)
    report = validate(root)
    assert (
        report.total_rows == 2
        and report.rejected_record_count == 1
        and report.duplicate_posting_ids == 0
        and report.impossible_salary_ranges == 0
    )
    with pytest.raises(FileExistsError):
        transform_records(
            [NYC],
            source="nyc_jobs",
            snapshot_id="n",
            transformer=transform_nyc_job,
            output_root=tmp_path,
        )
