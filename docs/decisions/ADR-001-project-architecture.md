# ADR-001: Project architecture

- Status: Accepted
- Date: 2026-07-12

## Context

SkillPulse needs a small, reproducible engineering base before any source
ingestion or labor-market analysis is introduced.

## Decision

Use Python 3.11+, uv dependency management, and a `src` package layout. Use typed
Pydantic settings for environment configuration, DuckDB as the future analytical
query engine, pytest for tests, Ruff for formatting and linting, mypy for static
typing, pre-commit for local checks, and GitHub Actions for Python 3.11 and 3.12.

Keep future functional areas as empty package namespaces so architectural
boundaries are visible without claiming functionality. Future analytical tables
will use Parquet, while DuckDB will provide query access. Raw source snapshots
will be immutable and generated datasets will have provenance metadata.

## Consequences

The foundation is lightweight and testable without credentials, live APIs, or
production data. Later sessions must implement capabilities behind these
boundaries and update the project state; this decision alone provides none of
those capabilities.
