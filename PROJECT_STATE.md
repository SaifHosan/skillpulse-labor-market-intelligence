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
- `uv run pytest`: 31 tests passed with 86% total coverage.
- `uv run ruff format --check .`: passed; 23 files formatted.
- `uv run ruff check .`: passed.
- `uv run mypy src`: passed for 17 source files.
- Fixture-backed dry-run, full import, validation, exact/fuzzy search, collision,
  DuckDB-view, and occupation-to-skill smoke tests passed.
- Official ESCO v1.2.1 English CSV compatibility was validated on 2026-07-19
  against `C:\Users\monou\Downloads\ESCO-v1.2.1-en` without copying the package
  into the repository.
- Canonical file/header inspection selected `skills_en.csv` (`conceptType`,
  `conceptUri`, `skillType`, `reuseLevel`, `preferredLabel`, `altLabels`,
  `hiddenLabels`, `status`, `modifiedDate`, `scopeNote`, `definition`, `inScheme`,
  `description`) and `occupations_en.csv` (`conceptType`, `conceptUri`, `iscoGroup`,
  `preferredLabel`, `altLabels`, `hiddenLabels`, `status`, `modifiedDate`,
  `regulatedProfessionNote`, `scopeNote`, `definition`, `inScheme`, `description`,
  `code`, `naceCode`).
- Relationship inspection selected `skillSkillRelations_en.csv`
  (`originalSkillUri`, `originalSkillType`, `relationType`, `relatedSkillType`,
  `relatedSkillUri`) and `occupationSkillRelations_en.csv` (`occupationUri`,
  `occupationLabel`, `relationType`, `skillType`, `skillUri`, `skillLabel`).
- The official-package dry-run passed without output writes. Input counts were
  13,960 skills, 3,043 occupations, 5,818 skill-skill relations, and 126,051
  occupation-skill relations.
- The full temporary import passed after excluding derived collections/groups,
  recognizing the official skill-relation headers, splitting newline-delimited
  aliases, rejecting duplicate concept URIs deterministically, and using native
  DuckDB bulk loading for real-package scale.
- Published temporary output counts were 13,939 skills, 100,393 aliases, 5,818
  skill-skill relations, 3,039 occupations, and 126,051 occupation-skill
  relations. All transient bulk-load files were removed before publication.
- There were 25 structured rejections: 21 repeated skill URIs and 4 repeated
  occupation URIs. Every repeated source group differed only in `modifiedDate`;
  the first otherwise-identical record was retained. There were 692 normalized
  cross-concept alias collisions and one blocked alias row (`it`) linked to one
  skill concept.
- Exact lookup for `machine learning` returned the preferred skill with similarity
  1.0 and `certain=true`. Fuzzy lookup for `machine learnin` ranked the same skill
  first at 0.967742. Exact lookup for blocked `IT` returned `computer technology`
  with similarity 1.0 and `certain=false`.
- Occupation lookup for `data scientist` returned the exact occupation at similarity
  1.0 with 97 linked skills: 63 essential and 34 optional.
- All five DuckDB views opened and matched manifest counts. Taxonomy validation
  passed with zero duplicate skill URIs, missing labels, orphan aliases, orphan
  relations, unsupported languages, malformed endpoints, missing version metadata,
  or checksum failures; it reported the expected 25 rejections and 692 collisions.
- The official-package Parquet, JSON, DuckDB, temporary, and test outputs were
  deleted after aggregate results were recorded. No ESCO source or generated data
  is tracked.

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
