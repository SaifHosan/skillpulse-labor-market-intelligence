# Project state

## Current milestone

Session 3 — NYC Jobs ingestion and canonical multi-source job schema.

## Completed

- Session 1 repository foundation and Session 2 USAJOBS ingestion remain intact.
- Configurable NYC Open Data Socrata adapter for dataset `kpav-sd4t` with limits,
  pagination, date filters, timeout, bounded retries, pacing, dry-run planning,
  immutable page snapshots, versioned manifests, and SHA-256 checksums.
- Typed canonical `JobPosting` schema version `1.0.0`, deterministic posting IDs,
  UTC timestamps, decimal-safe salaries, and structured transformation rejections.
- Source transformations for USAJOBS current/historical shapes and NYC Jobs.
- Atomic immutable Hive-partitioned Parquet output with lineage manifests.
- DuckDB view creation and JSON/human-readable validation reports.
- Canonical data dictionary, source mappings, and documented limitations.

## Verification

- CPython 3.12.13 on Windows.
- `uv sync`: passed; 34 packages resolved and 33 installed packages checked.
- All requested CLI help commands: passed.
- `uv run pytest`: 17 tests passed with 80% total coverage.
- `uv run ruff format --check .`: 21 files already formatted.
- `uv run ruff check .`: passed.
- `uv run mypy src`: passed for 16 source files.
- NYC ingestion, both source transforms, Parquet/DuckDB, and validation smoke tests
  are fixture-backed and passed without a live API request.

## Assumptions and limitations

- NYC field mappings use the published `kpav-sd4t` names represented by sanitized
  fixtures; the dataset ID is configurable if the public dataset changes.
- `posting_updated` is used only when present as the available posting-until value.
- Unsupported or malformed values are rejected rather than silently coerced.
- Raw snapshots are source evidence; canonical Parquet is normalized query data,
  not a claim of analytical findings.

## Not implemented

- ESCO, skill extraction, deduplication, forecasting, recommendations, dashboards,
  and research experiments. Session 4 has not started.

## Recommended next step

Review and merge Session 3 independently. Do not begin Session 4 in this branch.
