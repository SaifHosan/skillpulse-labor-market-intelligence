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

## Session 3 ingestion and canonical layer

The Socrata adapter reads NYC Jobs (`kpav-sd4t`) into immutable paginated raw
snapshots. Source-specific pure transformations map NYC and USAJOBS records to
canonical schema `1.0.0`; malformed records are retained as structured rejection
metadata. Successful records are atomically published as partitioned Parquet.
DuckDB views query the partitions in place rather than copying them into a
database. Validation reports preserve snapshot lineage and are not labor-market
findings. Skill extraction and downstream analytics remain unimplemented.

## Session 4 taxonomy layer

ESCO is imported from a user-supplied official CSV package. Header-based discovery
decouples the importer from changing release filenames while requiring explicit,
validated table shapes. Five normalized Parquet tables are atomically published
under provider, version, and language partitions. DuckDB views provide validation
and read-only lookup. Alias normalization preserves punctuation, and collisions or
blocked aliases never become certain matches. This is candidate indexing only;
job-posting skill extraction remains out of scope.
