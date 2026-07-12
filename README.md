# SkillPulse

SkillPulse is planned as a system for analyzing public job advertisements,
standardizing skills, measuring labor-market demand, and producing explainable
skill-gap reports for data and AI careers.

This repository contains the foundation, USAJOBS and NYC Jobs raw ingestion, and
a canonical cross-source job-posting schema with Parquet and DuckDB validation.
It does not yet implement skill extraction, analysis, forecasting,
recommendations, dashboards, or research experiments.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)

## Setup

```bash
uv sync
uv run skillpulse --help
uv run skillpulse doctor
```

The CLI provides:

- `skillpulse --help` — list available commands.
- `skillpulse version` — print the package version.
- `skillpulse doctor` — validate Python, settings, data-directory writes, and a
  basic DuckDB query.

## Configuration

Configuration is read from environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `SKILLPULSE_DATA_DIR` | `data` | Data root; relative paths resolve from the repository root. |
| `SKILLPULSE_LOG_LEVEL` | `INFO` | Logging level. |

Copy `.env.example` values into your shell or local tooling if useful. Do not
commit a real `.env` file or credentials.

USAJOBS ingestion supports credential-free historical JSON files or HTTPS URLs:

```bash
uv run skillpulse ingest-usajobs historical PATH_OR_HTTPS_URL
```

Current search requires `SKILLPULSE_USAJOBS_API_KEY` and
`SKILLPULSE_USAJOBS_USER_AGENT` (the registered email address):

```bash
uv run skillpulse ingest-usajobs current --keyword "data science" --location "Remote"
```

Each run creates an immutable directory under `data/raw/usajobs/` containing the
records and a provenance manifest with source, retrieval time, schema version,
row count, and SHA-256 checksum.

Session 3 commands (all support `--help`) are:

```bash
uv run skillpulse ingest nyc-jobs --limit 100 --dry-run
uv run skillpulse transform postings --source nyc_jobs --snapshot-id SNAPSHOT
uv run skillpulse data validate --json
```

NYC Jobs uses the configurable Socrata dataset `kpav-sd4t`, bounded pagination,
timeouts, retries, and request pacing. Canonical outputs are immutable Hive-style
partitions under `data/processed/job_postings/schema_version=1.0.0/source=.../`.
Raw snapshots preserve source responses; canonical Parquet provides normalized,
typed query data. See `docs/data_dictionary.md` for mappings and limitations.

Session 4 imports a user-provided official ESCO CSV package without relying on a
permanent download URL:

```bash
uv run skillpulse taxonomy import-esco --path PATH --version VERSION --dry-run
uv run skillpulse taxonomy import-esco --path PATH --version VERSION
uv run skillpulse taxonomy validate --root IMPORT_DIRECTORY --json
uv run skillpulse taxonomy search "machine learning" --root IMPORT_DIRECTORY
uv run skillpulse taxonomy collisions --root IMPORT_DIRECTORY
uv run skillpulse taxonomy occupation "data scientist" --root IMPORT_DIRECTORY
```

The import creates five immutable Parquet tables under
`data/processed/taxonomy/provider=esco/version=.../language=en/`. Search provides
candidate retrieval only; it does not extract skills from job advertisements.
See `docs/taxonomy.md` for package discovery, licensing, and lookup semantics.

## Synthetic fixture

`data/samples/synthetic_job_posting.json` is a tiny, invented fixture for local
testing. It is explicitly synthetic and must never be cited or described as real
labor-market evidence.

## Development checks

```bash
uv run pytest
uv run ruff format --check .
uv run ruff check .
uv run mypy src
```

Project boundaries and future-facing contracts are documented in
`docs/architecture.md`, `AGENTS.md`, and `PROJECT_STATE.md`.

## License

MIT
