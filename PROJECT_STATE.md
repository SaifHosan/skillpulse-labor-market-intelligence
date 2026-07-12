# Project state

## Current milestone

Session 4 — ESCO taxonomy ingestion, validation, and alias indexing.

## Completed

- Sessions 1–3 foundation, job-source ingestion, and canonical postings remain
  intact.
- User-provided ESCO CSV package discovery based on validated headers rather than
  release-specific filenames, with actionable missing/duplicate/schema errors.
- English taxonomy import with repository-relative or absolute package paths and
  explicit taxonomy-version metadata.
- Five normalized, explicitly typed Parquet tables: skills, skill aliases, skill
  relations, occupations, and occupation-skill relations.
- Atomic publication, overwrite protection, source/output SHA-256 checksums,
  structured rejections, detailed import manifest, and DuckDB views.
- Conservative Unicode/case/whitespace alias normalization that preserves technical
  punctuation; deterministic collision reports and versioned blocked aliases.
- Exact preferred/alternative/normalized lookup, deterministic fuzzy candidate
  ranking, URI lookup, occupation search, and occupation-to-skill lookup.
- Human-readable and JSON validation plus taxonomy CLI dry-run/import/query commands.

## Verification

- Verification environment: CPython 3.12.13 on Windows.
- `uv sync`: passed; 34 packages resolved and 33 installed packages checked.
- All requested taxonomy CLI help commands: passed.
- `uv run pytest`: 30 tests passed with 85% total coverage.
- `uv run ruff format --check .`: passed; 23 files formatted.
- `uv run ruff check .`: passed.
- `uv run mypy src`: passed for 17 source files.
- Fixture-backed dry-run, full import, validation, exact/fuzzy search, collision,
  DuckDB-view, and occupation-to-skill smoke tests passed.
- No real official ESCO package was tested or downloaded; tests use a tiny
  synthetic ESCO-like CSV package only.

## Assumptions and limitations

- English is the only validated language, while language remains explicit in
  partitions and normalized tables for future multilingual work.
- Header discovery supports documented column aliases, not every historical or
  future ESCO export layout.
- Fuzzy similarity uses `difflib.SequenceMatcher`; scores rank candidates and are
  not extraction confidence or analytical evidence.
- Ambiguous and blocked aliases are never marked as certain matches.
- Users remain responsible for obtaining ESCO and complying with its license.

## Not implemented

- Skill extraction, posting deduplication, exploratory analysis, forecasting,
  recommendations, dashboards, and research experiments. Session 5 has not started.

## Recommended next step

Review and merge Session 4 independently. Do not begin Session 5 in this branch.
