# Project state

## Current milestone

Session 1 — repository foundation and engineering contract.

## Completed

- Python package and CLI foundation.
- Typed environment settings and repository-relative data paths.
- DuckDB-backed environment doctor.
- Automated tests, quality tooling, pre-commit, and CI configuration.
- Architecture, decision, contributor, and usage documentation.
- One explicitly synthetic job-posting fixture.

## Verification

- Verification environment: CPython 3.12.13 on Windows.
- `uv sync`: passed; 34 packages resolved and 33 installed packages checked.
- `uv run skillpulse --help`: passed.
- `uv run skillpulse version`: passed; reported `skillpulse 0.1.0`.
- `uv run skillpulse doctor`: passed all Python, settings, directory, and DuckDB
  checks (DuckDB 1.5.4).
- `uv run pytest`: 9 tests passed with 82% total coverage.
- `uv run ruff format --check .`: passed; 15 files already formatted.
- `uv run ruff check .`: passed with no lint errors.
- `uv run mypy src`: passed with no issues in 12 source files.

## Assumptions

- Python 3.11 and 3.12 are the supported CI runtimes.
- No credentials, live API access, or production data are needed for Session 1.
- Empty functional namespaces describe future boundaries, not implemented features.

## Known issues

- USAJOBS ingestion is not implemented.
- Skill extraction, analysis, forecasting, recommendations, dashboards, and
  research experiments are not implemented.

## Recommended next step

Implement only Session 2: the USAJOBS ingestion adapter with credential-free historical ingestion, credential-gated current search, immutable snapshots, manifests, and mocked HTTP tests.
