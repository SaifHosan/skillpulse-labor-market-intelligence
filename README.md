# SkillPulse

SkillPulse is planned as a system for analyzing public job advertisements,
standardizing skills, measuring labor-market demand, and producing explainable
skill-gap reports for data and AI careers.

This repository currently contains **Session 1 only**: the engineering foundation.
It does not yet implement data ingestion, skill extraction, analysis, forecasting,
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
