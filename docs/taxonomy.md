# ESCO taxonomy import and lookup

## Package responsibility

Obtain an official ESCO CSV package from the European Commission and review its
current licensing and attribution terms. SkillPulse does not download, redistribute,
or commit the package. Configure `SKILLPULSE_ESCO_PACKAGE_PATH`,
`SKILLPULSE_ESCO_VERSION`, and `SKILLPULSE_ESCO_LANGUAGE=en`, or pass CLI options.
Relative package paths resolve from the repository root.

## Discovery and import

Release filenames are not stable, so discovery scans CSV headers. A skill concept
file must contain `conceptUri`, `preferredLabel`, and `skillType` or `reuseLevel`.
Occupation concept files contain `conceptUri` and `preferredLabel` without the
skill discriminator. Derived collection and group exports are excluded using their
structural hierarchy and scheme columns. Relationship files are recognized from
broader/narrower, original/related skill, or occupation/skill URI columns. Alternate
label, description, code, and relation-type columns are optional. ESCO v1.2.1
newline-separated alternate labels are expanded into individual aliases. Missing
skill files, duplicate candidates, unsupported language, and unsupported schemas
produce actionable errors.

Use `taxonomy import-esco ... --dry-run` to display candidate files, source row
counts, and the output directory without writes. A completed import is never
overwritten. Publication uses a sibling staging directory and atomic rename.
Native DuckDB loading uses transient per-table CSV files inside staging; each is
deleted immediately after its typed Parquet table is written and none is published.

## Normalized tables

- `skills`: stable SHA-256 ID, ESCO URI, preferred label, description, language,
  ESCO version, and deterministic import ID.
- `skill_aliases`: skill ID, raw and normalized text, preferred/alternative type,
  language, ambiguity and blocked flags, and ESCO version.
- `skill_relations`: source/target URIs, relation type, and version.
- `occupations`: ID, URI, preferred and JSON-serialized alternative labels, code,
  language, and version.
- `occupation_skill_relations`: resolved occupation/skill IDs, relation or
  importance category, and version.

Every Parquet schema has deterministic column order and explicit DuckDB types.
The manifest records taxonomy/schema/software versions, UTC import time, source
filenames and checksums, input/output counts, rejections, collisions, and output
checksums. Malformed rows and later occurrences of duplicate concept URIs go to
`rejections.json`; the first source occurrence is retained deterministically.

## Alias semantics

Normalization applies Unicode NFKC, case folding, whitespace trimming, and
whitespace collapsing. Punctuation is preserved, so `C`, `C++`, `C#`, `.NET`,
`R`, `RStudio`, `Node.js`, `CI/CD`, `Power BI`, and `scikit-learn` remain distinct.
Serialization and sorting are deterministic.

An alias linked to multiple concepts is marked ambiguous and listed in
`collisions.json` with raw variants, candidate IDs, preferred labels, alias types,
language, and collision count. Versioned blocked-alias configuration currently
blocks the dangerous ordinary-language term `it`; blocked and ambiguous results
are never marked certain. Valid one-character technical skills are preserved.

## Lookup and limitations

Exact preferred and alternative aliases use normalized equality. Fuzzy lookup uses
Python `difflib.SequenceMatcher` ratio, ranked by descending score and then
preferred label and stable ID. The score is returned, the result limit is
configurable, and ambiguity remains visible. URI, occupation, and occupation-skill
lookups use DuckDB views over Parquet.

English is the only validated language in Session 4, though language is retained
in every relevant table and partition. Discovery supports documented column aliases,
not every historical or future ESCO layout. No real package is bundled, and this
index does not extract skills, deduplicate postings, or produce analytical findings.
