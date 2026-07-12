"""Canonical Parquet materialization and DuckDB validation."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
from pydantic import ValidationError

from skillpulse import __version__
from skillpulse.data.canonical import (
    CANONICAL_SCHEMA_VERSION,
    JobPosting,
    TransformationRejection,
)


@dataclass(frozen=True)
class OutputManifest:
    schema_version: str
    source_snapshot_ids: tuple[str, ...]
    transformed_at: str
    record_count: int
    rejection_count: int
    file_checksums_sha256: Mapping[str, str]
    software_version: str


@dataclass(frozen=True)
class ValidationReport:
    total_rows: int
    rows_by_source: Mapping[str, int]
    duplicate_posting_ids: int
    duplicate_source_record_ids: int
    missing_titles: int
    missing_descriptions: int
    invalid_date_ranges: int
    impossible_salary_ranges: int
    unsupported_salary_periods: int
    missing_snapshot_ids: int
    schema_versions: Mapping[str, int]
    rejected_record_count: int

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)


def transform_records(
    records: list[Mapping[str, Any]],
    *,
    source: str,
    snapshot_id: str,
    transformer: Callable[[Mapping[str, Any], str, datetime], JobPosting],
    output_root: Path,
    ingested_at: datetime | None = None,
) -> OutputManifest:
    """Transform records and atomically publish an immutable Parquet partition."""
    timestamp = (ingested_at or datetime.now(UTC)).astimezone(UTC)
    accepted: list[JobPosting] = []
    rejected: list[TransformationRejection] = []
    for record in records:
        try:
            accepted.append(transformer(record, snapshot_id, timestamp))
        except (ValueError, TypeError, ValidationError) as error:
            candidate = (
                record.get("job_id") or record.get("PositionID") or record.get("id")
            )
            rejected.append(
                TransformationRejection(
                    source=source,
                    source_record_id=str(candidate) if candidate else None,
                    snapshot_id=snapshot_id,
                    reason_code="invalid_source_record",
                    message=str(error),
                )
            )
    target = (
        output_root
        / "processed"
        / "job_postings"
        / f"schema_version={CANONICAL_SCHEMA_VERSION}"
        / f"source={source}"
        / f"snapshot_id={snapshot_id}"
    )
    if target.exists():
        raise FileExistsError(f"completed output exists: {target}")
    staging = target.with_name(target.name + ".tmp")
    staging.mkdir(parents=True, exist_ok=False)
    parquet = staging / "part-00000.parquet"
    try:
        rows = [item.model_dump(mode="json") for item in accepted]
        columns = list(JobPosting.model_fields)
        input_json = staging / ".canonical-input.json"
        input_json.write_text(
            json.dumps(rows or [{column: None for column in columns}]), encoding="utf-8"
        )
        connection = duckdb.connect()
        connection.execute(
            "CREATE TABLE postings AS SELECT * FROM read_json_auto(?)",
            [str(input_json)],
        )
        connection.execute(
            "ALTER TABLE postings ALTER COLUMN salary_min TYPE DECIMAL(18, 2)"
        )
        connection.execute(
            "ALTER TABLE postings ALTER COLUMN salary_max TYPE DECIMAL(18, 2)"
        )
        for column in ("date_posted", "date_closed", "ingested_at"):
            connection.execute(
                f"ALTER TABLE postings ALTER COLUMN {column} TYPE TIMESTAMPTZ"
            )
        if not rows:
            connection.execute("DELETE FROM postings")
        connection.execute(f"COPY postings TO '{parquet.as_posix()}' (FORMAT PARQUET)")
        connection.close()
        input_json.unlink()
        rejection_file = staging / "rejections.json"
        rejection_file.write_text(
            json.dumps(
                [item.model_dump() for item in rejected], indent=2, sort_keys=True
            )
            + "\n",
            encoding="utf-8",
        )
        checksums = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (parquet, rejection_file)
        }
        manifest = OutputManifest(
            CANONICAL_SCHEMA_VERSION,
            (snapshot_id,),
            timestamp.isoformat().replace("+00:00", "Z"),
            len(accepted),
            len(rejected),
            checksums,
            __version__,
        )
        (staging / "manifest.json").write_text(
            json.dumps(asdict(manifest), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        staging.rename(target)
        return manifest
    except Exception:
        if staging.exists():
            for path in staging.glob("*"):
                path.unlink()
            staging.rmdir()
        raise


def create_view(connection: duckdb.DuckDBPyConnection, dataset_root: Path) -> None:
    """Create a replaceable view over all canonical Hive partitions."""
    pattern = (
        dataset_root
        / "schema_version=*"
        / "source=*"
        / "snapshot_id=*"
        / "part-*.parquet"
    ).as_posix()
    connection.execute(
        "CREATE OR REPLACE VIEW canonical_job_postings AS SELECT * "
        f"FROM read_parquet('{pattern}', hive_partitioning=true, "
        "union_by_name=true)"
    )


def validate(dataset_root: Path) -> ValidationReport:
    """Validate canonical Parquet records and include persisted rejections."""
    connection = duckdb.connect()
    create_view(connection, dataset_root)

    def one(sql: str) -> int:
        row = connection.execute(sql).fetchone()
        return int(row[0]) if row else 0

    def grouped(column: str) -> dict[str, int]:
        return {
            str(key): int(value)
            for key, value in connection.execute(
                f"SELECT {column}, count(*) FROM canonical_job_postings GROUP BY 1"
            ).fetchall()
        }

    periods = "'hour','day','week','month','year'"
    rejection_count = 0
    for manifest in dataset_root.glob(
        "schema_version=*/source=*/snapshot_id=*/manifest.json"
    ):
        rejection_count += int(json.loads(manifest.read_text())["rejection_count"])
    report = ValidationReport(
        one("SELECT count(*) FROM canonical_job_postings"),
        grouped("source"),
        one(
            "SELECT count(*) FROM (SELECT posting_id FROM canonical_job_postings "
            "GROUP BY 1 HAVING count(*) > 1)"
        ),
        one(
            "SELECT count(*) FROM (SELECT source, source_record_id "
            "FROM canonical_job_postings GROUP BY 1,2 HAVING count(*) > 1)"
        ),
        one(
            "SELECT count(*) FROM canonical_job_postings "
            "WHERE title IS NULL OR trim(title) = ''"
        ),
        one(
            "SELECT count(*) FROM canonical_job_postings "
            "WHERE description IS NULL OR trim(description) = ''"
        ),
        one(
            "SELECT count(*) FROM canonical_job_postings "
            "WHERE date_closed < date_posted"
        ),
        one(
            "SELECT count(*) FROM canonical_job_postings WHERE salary_max < salary_min"
        ),
        one(
            "SELECT count(*) FROM canonical_job_postings "
            "WHERE salary_period IS NOT NULL "
            f"AND salary_period NOT IN ({periods})"
        ),
        one(
            "SELECT count(*) FROM canonical_job_postings "
            "WHERE snapshot_id IS NULL OR trim(snapshot_id) = ''"
        ),
        grouped("schema_version"),
        rejection_count,
    )
    connection.close()
    return report
