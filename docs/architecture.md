# Architecture

## Session 1 scope

Session 1 establishes packaging, configuration, testing, quality checks, CI, and
the command-line health check. The implementation uses a Python `src` layout so
tests exercise the installed package rather than relying on the repository root
being importable.

## Repository boundaries

- `src/skillpulse/` contains reusable application code.
- `tests/` contains automated behavioral tests.
- `configs/` is reserved for non-secret configuration artifacts.
- `data/raw/`, `data/interim/`, and `data/processed/` define future data stages.
- `data/samples/` contains only small, clearly labeled development fixtures.
- `notebooks/` is reserved for exploration, not reusable business logic.
- `reports/` is reserved for generated figures and tables.
- `docs/decisions/` records durable architecture decisions.

The package namespaces for processing, skills, analysis, forecasting,
recommendation, evaluation, and app concerns are placeholders only. Their
presence defines intended boundaries; it does not imply implemented capability.

## Runtime foundation

Typed settings are loaded from `SKILLPULSE_*` environment variables. Relative
data paths are anchored to the repository root, avoiding dependence on the
caller's working directory. DuckDB is the only data runtime dependency and is
currently used solely by the doctor health check.

## Data contract for future sessions

Future raw source snapshots are immutable. Future analytical data is stored as
Parquet and queried with DuckDB. Generated datasets carry source, retrieval time,
schema version, row count, and checksum metadata, and analytical outputs identify
the source snapshot from which they were derived.

No ingestion pipeline or analytical workflow is implemented in Session 1.
