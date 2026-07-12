# Project state

## Current milestone

Session 2 — robust USAJOBS raw-data ingestion.

## Completed

- Python package, CLI, typed settings, and DuckDB environment doctor.
- Automated tests, quality tooling, pre-commit, and CI configuration.
- Credential-free historical JSON ingestion from local files or HTTPS.
- Credential-gated, paginated current USAJOBS search with bounded retries.
- Immutable raw snapshots with source, UTC retrieval time, schema version, row
  count, and SHA-256 checksum manifests.
- Mocked transport tests; no credentials or live labor-market data are committed.

## Verification

- Run `uv run pytest`, `uv run ruff format --check .`, `uv run ruff check .`, and
  `uv run mypy src` before merging.

## Assumptions

- Python 3.11 and 3.12 remain supported.
- Historical exports are JSON objects/arrays; current search uses the documented
  USAJOBS API response envelope.
- Raw snapshots are immutable and are not analytical evidence until normalized.

## Known issues

- Skill extraction, analysis, forecasting, recommendations, dashboards, and
  research experiments are not implemented.
- Historical ZIP/CSV bulk exports are not yet supported.

## Recommended next step

Implement Session 3 processing: normalize a named raw snapshot into Parquet,
preserve source-snapshot lineage, and query it with DuckDB.
