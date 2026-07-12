"""Versioned canonical job-posting contract and source transformations."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

CANONICAL_SCHEMA_VERSION = "1.0.0"
SALARY_PERIODS = {"hour", "day", "week", "month", "year"}


class JobPosting(BaseModel):
    """Stable cross-source job posting with strict validation."""

    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"] = "1.0.0"
    posting_id: str
    source: Literal["usajobs", "nyc_jobs"]
    source_record_id: str
    source_url: str | None = None
    title: str
    organization: str | None = None
    location_text: str | None = None
    remote_type: str | None = None
    date_posted: datetime | None = None
    date_closed: datetime | None = None
    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    employment_type: str | None = None
    description: str | None = None
    requirements: str | None = None
    education_text: str | None = None
    experience_text: str | None = None
    raw_text: str | None = None
    raw_hash: str
    snapshot_id: str
    ingested_at: datetime

    @field_validator(
        "posting_id", "source_record_id", "title", "raw_hash", "snapshot_id"
    )
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value

    @field_validator("date_posted", "date_closed", "ingested_at")
    @classmethod
    def aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("datetime must be timezone-aware")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def valid_ranges(self) -> JobPosting:
        if (
            self.date_posted
            and self.date_closed
            and self.date_closed < self.date_posted
        ):
            raise ValueError("date_closed precedes date_posted")
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_max < self.salary_min
        ):
            raise ValueError("salary_max is below salary_min")
        if self.salary_period is not None and self.salary_period not in SALARY_PERIODS:
            raise ValueError("unsupported salary_period")
        return self

    def deterministic_json(self) -> str:
        """Serialize with stable ordering for contracts and checksums."""
        return json.dumps(
            self.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        )


class TransformationRejection(BaseModel):
    """Structured source-record transformation failure."""

    source: str
    source_record_id: str | None
    snapshot_id: str
    reason_code: str
    message: str


def canonical_posting_id(source: str, source_record_id: str) -> str:
    """Build a deterministic namespaced identifier."""
    return hashlib.sha256(f"{source}:{source_record_id}".encode()).hexdigest()


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("expected text")
    return value if value != "" else None


def _datetime(value: Any) -> datetime | None:
    text = _text(value)
    if text is None:
        return None
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _decimal(value: Any) -> Decimal | None:
    text = _text(value)
    if text is None:
        return None
    try:
        return Decimal(text.replace(",", "").replace("$", "").strip())
    except InvalidOperation as error:
        raise ValueError("invalid decimal salary") from error


def _raw(record: Mapping[str, Any]) -> tuple[str, str]:
    serialized = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return serialized, hashlib.sha256(serialized.encode()).hexdigest()


def transform_nyc_job(
    record: Mapping[str, Any], snapshot_id: str, ingested_at: datetime
) -> JobPosting:
    """Map verified NYC Open Data kpav-sd4t fields to the canonical contract."""
    source_id = _text(record.get("job_id"))
    title = _text(record.get("business_title"))
    if source_id is None or title is None:
        raise ValueError("NYC record requires job_id and business_title")
    raw_text, raw_hash = _raw(record)
    description_parts = [
        _text(record.get("job_description")),
        _text(record.get("preferred_skills")),
    ]
    description = "\n\nPreferred skills:\n".join(
        part for part in description_parts if part
    )
    period = _text(record.get("salary_frequency"))
    period_map = {
        "Hourly": "hour",
        "Daily": "day",
        "Weekly": "week",
        "Monthly": "month",
        "Annual": "year",
    }
    salary_period = period_map.get(period) if period else None
    if period and salary_period is None:
        raise ValueError(f"unsupported NYC salary frequency: {period}")
    return JobPosting(
        posting_id=canonical_posting_id("nyc_jobs", source_id),
        source="nyc_jobs",
        source_record_id=source_id,
        source_url=f"https://data.cityofnewyork.us/resource/kpav-sd4t.json?job_id={source_id}",
        title=title,
        organization=_text(record.get("agency")),
        location_text=_text(record.get("work_location")),
        remote_type=None,
        date_posted=_datetime(record.get("posting_date")),
        date_closed=_datetime(
            record.get("post_until") or record.get("posting_updated")
        ),
        salary_min=_decimal(record.get("salary_range_from")),
        salary_max=_decimal(record.get("salary_range_to")),
        salary_currency="USD"
        if record.get("salary_range_from") or record.get("salary_range_to")
        else None,
        salary_period=salary_period,
        employment_type=_text(record.get("full_time_part_time_indicator")),
        description=description or None,
        requirements=_text(record.get("minimum_qual_requirements")),
        education_text=None,
        experience_text=None,
        raw_text=raw_text,
        raw_hash=raw_hash,
        snapshot_id=snapshot_id,
        ingested_at=ingested_at,
    )


def transform_usajobs(
    record: Mapping[str, Any], snapshot_id: str, ingested_at: datetime
) -> JobPosting:
    """Map current-search or historical USAJOBS shapes without inventing values."""
    descriptor = record.get("MatchedObjectDescriptor")
    data = descriptor if isinstance(descriptor, Mapping) else record
    source_id = _text(
        data.get("PositionID")
        or data.get("PositionId")
        or data.get("job_id")
        or data.get("id")
    )
    title = _text(
        data.get("PositionTitle") or data.get("title") or data.get("position_title")
    )
    if source_id is None or title is None:
        raise ValueError("USAJOBS record requires source ID and title")
    raw_text, raw_hash = _raw(record)
    org = (
        data.get("OrganizationName")
        or data.get("DepartmentName")
        or data.get("organization")
    )
    locations = data.get("PositionLocation")
    location = None
    if isinstance(locations, list):
        location = (
            "; ".join(
                str(item.get("LocationName"))
                for item in locations
                if isinstance(item, Mapping) and item.get("LocationName")
            )
            or None
        )
    remuneration = data.get("PositionRemuneration")
    pay = (
        remuneration[0]
        if isinstance(remuneration, list)
        and remuneration
        and isinstance(remuneration[0], Mapping)
        else {}
    )
    period_raw = _text(pay.get("RateIntervalCode"))
    period_map = {"Per Year": "year", "Per Hour": "hour", "PA": "year", "PH": "hour"}
    return JobPosting(
        posting_id=canonical_posting_id("usajobs", source_id),
        source="usajobs",
        source_record_id=source_id,
        source_url=_text(data.get("PositionURI") or data.get("url")),
        title=title,
        organization=_text(org),
        location_text=location or _text(data.get("location")),
        remote_type=None,
        date_posted=_datetime(
            data.get("PublicationStartDate") or data.get("date_posted")
        ),
        date_closed=_datetime(
            data.get("ApplicationCloseDate") or data.get("date_closed")
        ),
        salary_min=_decimal(pay.get("MinimumRange")),
        salary_max=_decimal(pay.get("MaximumRange")),
        salary_currency="USD" if pay else None,
        salary_period=period_map.get(period_raw) if period_raw else None,
        employment_type=None,
        description=_text(data.get("UserArea", {}).get("Details", {}).get("JobSummary"))
        if isinstance(data.get("UserArea"), Mapping)
        else _text(data.get("description")),
        requirements=_text(data.get("requirements")),
        education_text=_text(data.get("education")),
        experience_text=_text(data.get("experience")),
        raw_text=raw_text,
        raw_hash=raw_hash,
        snapshot_id=snapshot_id,
        ingested_at=ingested_at,
    )
