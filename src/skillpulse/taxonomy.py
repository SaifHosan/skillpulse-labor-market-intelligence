"""ESCO CSV package discovery, normalized import, validation, and lookup."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import duckdb

from skillpulse import __version__

TAXONOMY_SCHEMA_VERSION = "1.0.0"
SUPPORTED_LANGUAGES = {"en"}
BLOCKED_ALIASES_VERSION = "1.0.0"
DEFAULT_BLOCKED_ALIASES = frozenset({"it"})
CSV_NULL_SENTINEL = "__SKILLPULSE_NULL__"

TABLE_SCHEMAS: dict[str, tuple[tuple[str, str], ...]] = {
    "skills": (
        ("skill_id", "VARCHAR"),
        ("esco_uri", "VARCHAR"),
        ("preferred_label", "VARCHAR"),
        ("description", "VARCHAR"),
        ("language", "VARCHAR"),
        ("esco_version", "VARCHAR"),
        ("import_id", "VARCHAR"),
    ),
    "skill_aliases": (
        ("skill_id", "VARCHAR"),
        ("alias_text", "VARCHAR"),
        ("normalized_alias", "VARCHAR"),
        ("alias_type", "VARCHAR"),
        ("language", "VARCHAR"),
        ("ambiguous", "BOOLEAN"),
        ("blocked", "BOOLEAN"),
        ("esco_version", "VARCHAR"),
    ),
    "skill_relations": (
        ("source_uri", "VARCHAR"),
        ("target_uri", "VARCHAR"),
        ("relationship_type", "VARCHAR"),
        ("esco_version", "VARCHAR"),
    ),
    "occupations": (
        ("occupation_id", "VARCHAR"),
        ("esco_uri", "VARCHAR"),
        ("preferred_label", "VARCHAR"),
        ("alternative_labels", "VARCHAR"),
        ("occupation_code", "VARCHAR"),
        ("language", "VARCHAR"),
        ("esco_version", "VARCHAR"),
    ),
    "occupation_skill_relations": (
        ("occupation_id", "VARCHAR"),
        ("skill_id", "VARCHAR"),
        ("relationship_type", "VARCHAR"),
        ("esco_version", "VARCHAR"),
    ),
}


@dataclass(frozen=True)
class PackagePlan:
    package_path: str
    version: str
    language: str
    output_path: str
    files: Mapping[str, str]
    input_row_counts: Mapping[str, int]


@dataclass(frozen=True)
class ImportManifest:
    taxonomy_schema_version: str
    provider: str
    taxonomy_version: str
    language: str
    import_id: str
    import_timestamp: str
    source_files: Mapping[str, str]
    source_file_checksums_sha256: Mapping[str, str]
    input_row_counts: Mapping[str, int]
    output_row_counts: Mapping[str, int]
    rejection_count: int
    collision_count: int
    blocked_aliases_version: str
    output_checksums_sha256: Mapping[str, str]
    software_version: str


@dataclass(frozen=True)
class ValidationReport:
    table_row_counts: Mapping[str, int]
    duplicate_skill_uris: int
    missing_preferred_labels: int
    orphan_aliases: int
    orphan_skill_relations: int
    orphan_occupation_skill_relations: int
    duplicate_normalized_aliases: int
    alias_collisions: int
    unsupported_languages: int
    malformed_relationship_endpoints: int
    missing_version_metadata: int
    checksum_failures: int
    rejection_count: int

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)


def normalize_alias(value: str) -> str:
    """Normalize Unicode, case, and whitespace while preserving punctuation."""
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def stable_id(uri: str) -> str:
    """Create an internal deterministic ID from an ESCO URI."""
    return hashlib.sha256(uri.encode("utf-8")).hexdigest()


def _value(row: Mapping[str, str], *names: str) -> str | None:
    for name in names:
        value = row.get(name)
        if value is not None and value.strip():
            return value.strip()
    return None


def _aliases(value: str | None) -> list[str]:
    if not value:
        return []
    if "\n" in value or "\r" in value:
        items = value.splitlines()
    else:
        delimiter = "|" if "|" in value else ";"
        items = value.split(delimiter)
    return [item.strip() for item in items if item.strip()]


def _classify(headers: set[str]) -> str | None:
    lowered = {header.casefold() for header in headers}
    if {"concepturi", "preferredlabel"} <= lowered:
        if "skilltype" in lowered or "reuselevel" in lowered:
            # Collection exports share the concept columns with the canonical
            # skill table but add their collection hierarchy directly.
            return "skills" if "broaderconcepturi" not in lowered else None
        if "broaderconcepturi" in lowered or "greenshare" in lowered:
            return None
        occupation_markers = {"iscogroup", "regulatedprofessionnote", "nacecode"}
        if occupation_markers & lowered or "inscheme" not in lowered:
            return "occupations"
        return None
    if {"originalskilluri", "relatedskilluri"} <= lowered:
        return "skill_relations"
    if {"broaderconcepturi", "narrowerconcepturi"} <= lowered or {
        "broaderuri",
        "narroweruri",
    } <= lowered:
        return "skill_relations"
    if any(
        name in lowered for name in ("occupationuri", "occupationconcepturi")
    ) and any(name in lowered for name in ("skilluri", "skillconcepturi")):
        return "occupation_skill_relations"
    return None


def discover_package(
    package_path: Path, *, version: str, language: str, output_root: Path
) -> PackagePlan:
    """Discover ESCO tables by validated headers rather than release filenames."""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f"unsupported ESCO language: {language}")
    if not version.strip():
        raise ValueError("ESCO version is required")
    if not package_path.is_dir():
        raise FileNotFoundError(f"ESCO package directory not found: {package_path}")
    candidates: dict[str, list[Path]] = defaultdict(list)
    counts: dict[str, int] = {}
    for path in sorted(package_path.rglob("*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                continue
            table = _classify(set(reader.fieldnames))
            if table:
                candidates[table].append(path)
                counts[table] = sum(1 for _ in reader)
    if not candidates.get("skills"):
        raise ValueError(
            "no skill concepts CSV found; expected conceptUri and preferredLabel "
            "plus skillType or reuseLevel"
        )
    duplicates = {table: paths for table, paths in candidates.items() if len(paths) > 1}
    if duplicates:
        detail = ", ".join(
            f"{table}: {[path.name for path in paths]}"
            for table, paths in sorted(duplicates.items())
        )
        raise ValueError(f"multiple candidate ESCO files found ({detail})")
    files = {table: str(paths[0]) for table, paths in sorted(candidates.items())}
    output = (
        output_root
        / "processed"
        / "taxonomy"
        / "provider=esco"
        / f"version={version}"
        / f"language={language}"
    )
    return PackagePlan(str(package_path), version, language, str(output), files, counts)


def _read(path: str) -> list[dict[str, str]]:
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_table(
    connection: duckdb.DuckDBPyConnection,
    table: str,
    rows: list[dict[str, Any]],
    destination: Path,
) -> None:
    schema = TABLE_SCHEMAS[table]
    columns = ", ".join(f"{name} {kind}" for name, kind in schema)
    connection.execute(f"CREATE OR REPLACE TABLE {table} ({columns})")
    if rows:
        load_path = destination.with_suffix(".load.csv")
        try:
            with load_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                for row in rows:
                    values = [row.get(name) for name, _ in schema]
                    writer.writerow(
                        [
                            CSV_NULL_SENTINEL if value is None else value
                            for value in values
                        ]
                    )
            connection.execute(
                f"COPY {table} FROM '{load_path.as_posix()}' "
                f"(FORMAT CSV, HEADER FALSE, NULLSTR '{CSV_NULL_SENTINEL}')"
            )
        finally:
            load_path.unlink(missing_ok=True)
    connection.execute(f"COPY {table} TO '{destination.as_posix()}' (FORMAT PARQUET)")


def import_package(
    plan: PackagePlan, *, blocked_aliases: Iterable[str] = DEFAULT_BLOCKED_ALIASES
) -> ImportManifest:
    """Normalize and atomically publish a discovered ESCO package."""
    target = Path(plan.output_path)
    if target.exists():
        raise FileExistsError(f"completed ESCO import exists: {target}")
    staging = target.with_name(target.name + ".tmp")
    staging.mkdir(parents=True, exist_ok=False)
    import_id = hashlib.sha256(
        f"esco:{plan.version}:{plan.language}".encode()
    ).hexdigest()[:16]
    blocked = {normalize_alias(alias) for alias in blocked_aliases}
    skills: list[dict[str, Any]] = []
    aliases: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    occupations: list[dict[str, Any]] = []
    occupation_links: list[dict[str, Any]] = []
    rejections: list[dict[str, str]] = []
    uri_to_skill: dict[str, str] = {}
    uri_to_occupation: dict[str, str] = {}
    try:
        for row_number, row in enumerate(_read(plan.files["skills"]), 2):
            uri, label = (
                _value(row, "conceptUri", "conceptURI"),
                _value(row, "preferredLabel"),
            )
            if not uri or not label:
                rejections.append(
                    {
                        "table": "skills",
                        "row": str(row_number),
                        "reason": "missing URI or preferred label",
                    }
                )
                continue
            if uri in uri_to_skill:
                rejections.append(
                    {
                        "table": "skills",
                        "row": str(row_number),
                        "reason": "duplicate URI",
                    }
                )
                continue
            skill_id = stable_id(uri)
            uri_to_skill[uri] = skill_id
            skills.append(
                {
                    "skill_id": skill_id,
                    "esco_uri": uri,
                    "preferred_label": label,
                    "description": _value(row, "description", "definition"),
                    "language": plan.language,
                    "esco_version": plan.version,
                    "import_id": import_id,
                }
            )
            for alias_type, text in [
                ("preferred", label),
                *[
                    ("alternative", alias)
                    for alias in _aliases(_value(row, "altLabels", "alternativeLabels"))
                ],
            ]:
                normalized = normalize_alias(text)
                aliases.append(
                    {
                        "skill_id": skill_id,
                        "alias_text": text,
                        "normalized_alias": normalized,
                        "alias_type": alias_type,
                        "language": plan.language,
                        "ambiguous": False,
                        "blocked": normalized in blocked,
                        "esco_version": plan.version,
                    }
                )
        if "skill_relations" in plan.files:
            for row in _read(plan.files["skill_relations"]):
                source = _value(
                    row, "broaderConceptUri", "broaderUri", "originalSkillUri"
                )
                target_uri = _value(
                    row, "narrowerConceptUri", "narrowerUri", "relatedSkillUri"
                )
                if source and target_uri:
                    relations.append(
                        {
                            "source_uri": source,
                            "target_uri": target_uri,
                            "relationship_type": _value(
                                row, "relationType", "relationshipType"
                            )
                            or "broader",
                            "esco_version": plan.version,
                        }
                    )
                else:
                    rejections.append(
                        {
                            "table": "skill_relations",
                            "row": "unknown",
                            "reason": "missing relationship endpoint",
                        }
                    )
        if "occupations" in plan.files:
            for row_number, row in enumerate(_read(plan.files["occupations"]), 2):
                uri, label = (
                    _value(row, "conceptUri", "conceptURI"),
                    _value(row, "preferredLabel"),
                )
                if not uri or not label:
                    rejections.append(
                        {
                            "table": "occupations",
                            "row": str(row_number),
                            "reason": "missing URI or preferred label",
                        }
                    )
                    continue
                if uri in uri_to_occupation:
                    rejections.append(
                        {
                            "table": "occupations",
                            "row": str(row_number),
                            "reason": "duplicate URI",
                        }
                    )
                    continue
                occupation_id = stable_id(uri)
                uri_to_occupation[uri] = occupation_id
                occupations.append(
                    {
                        "occupation_id": occupation_id,
                        "esco_uri": uri,
                        "preferred_label": label,
                        "alternative_labels": json.dumps(
                            _aliases(_value(row, "altLabels", "alternativeLabels")),
                            ensure_ascii=False,
                        ),
                        "occupation_code": _value(
                            row, "code", "iscoGroup", "occupationCode"
                        ),
                        "language": plan.language,
                        "esco_version": plan.version,
                    }
                )
        if "occupation_skill_relations" in plan.files:
            for row in _read(plan.files["occupation_skill_relations"]):
                occupation_uri = _value(row, "occupationUri", "occupationConceptUri")
                skill_uri = _value(row, "skillUri", "skillConceptUri")
                if occupation_uri in uri_to_occupation and skill_uri in uri_to_skill:
                    occupation_links.append(
                        {
                            "occupation_id": uri_to_occupation[occupation_uri],
                            "skill_id": uri_to_skill[skill_uri],
                            "relationship_type": _value(
                                row, "relationType", "relationshipType", "importance"
                            )
                            or "related",
                            "esco_version": plan.version,
                        }
                    )
                else:
                    rejections.append(
                        {
                            "table": "occupation_skill_relations",
                            "row": "unknown",
                            "reason": "orphan relationship endpoint",
                        }
                    )
        by_alias: dict[str, set[str]] = defaultdict(set)
        for alias in aliases:
            by_alias[alias["normalized_alias"]].add(alias["skill_id"])
        collisions = {key for key, values in by_alias.items() if len(values) > 1}
        for alias in aliases:
            alias["ambiguous"] = alias["normalized_alias"] in collisions
        tables = {
            "skills": skills,
            "skill_aliases": aliases,
            "skill_relations": relations,
            "occupations": occupations,
            "occupation_skill_relations": occupation_links,
        }
        connection = duckdb.connect()
        for table, rows in tables.items():
            _write_table(connection, table, rows, staging / f"{table}.parquet")
        connection.close()
        collision_rows = collision_report_from_rows(skills, aliases)
        (staging / "collisions.json").write_text(
            json.dumps(collision_rows, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        (staging / "rejections.json").write_text(
            json.dumps(rejections, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        source_checksums = {
            Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for path in plan.files.values()
        }
        output_files = list(staging.glob("*.parquet")) + [
            staging / "collisions.json",
            staging / "rejections.json",
        ]
        output_checksums = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in output_files
        }
        manifest = ImportManifest(
            TAXONOMY_SCHEMA_VERSION,
            "esco",
            plan.version,
            plan.language,
            import_id,
            datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            {table: Path(path).name for table, path in plan.files.items()},
            source_checksums,
            plan.input_row_counts,
            {table: len(rows) for table, rows in tables.items()},
            len(rejections),
            len(collision_rows),
            BLOCKED_ALIASES_VERSION,
            output_checksums,
            __version__,
        )
        (staging / "manifest.json").write_text(
            json.dumps(asdict(manifest), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        staging.rename(target)
        return manifest
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def collision_report_from_rows(
    skills: list[dict[str, Any]], aliases: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Build a deterministic report for aliases linked to multiple concepts."""
    labels = {row["skill_id"]: row["preferred_label"] for row in skills}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in aliases:
        grouped[row["normalized_alias"]].append(row)
    output = []
    for normalized, rows in sorted(grouped.items()):
        ids = sorted({row["skill_id"] for row in rows})
        if len(ids) > 1:
            output.append(
                {
                    "normalized_alias": normalized,
                    "raw_alias_variants": sorted({row["alias_text"] for row in rows}),
                    "candidate_concept_ids": ids,
                    "preferred_labels": sorted({labels[item] for item in ids}),
                    "alias_types": sorted({row["alias_type"] for row in rows}),
                    "language": rows[0]["language"],
                    "collision_count": len(ids),
                }
            )
    return output


def create_views(connection: duckdb.DuckDBPyConnection, root: Path) -> None:
    """Create DuckDB views for every normalized taxonomy table."""
    for table in TABLE_SCHEMAS:
        parquet = (root / f"{table}.parquet").as_posix()
        connection.execute(
            f"CREATE OR REPLACE VIEW taxonomy_{table} AS "
            f"SELECT * FROM read_parquet('{parquet}')"
        )


def validate_import(root: Path) -> ValidationReport:
    """Validate referential, alias, version, and checksum contracts."""
    connection = duckdb.connect()
    create_views(connection, root)

    def count(sql: str) -> int:
        row = connection.execute(sql).fetchone()
        return int(row[0]) if row else 0

    counts = {
        table: count(f"SELECT count(*) FROM taxonomy_{table}")
        for table in TABLE_SCHEMAS
    }
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    checksum_failures = sum(
        hashlib.sha256((root / name).read_bytes()).hexdigest() != expected
        for name, expected in manifest["output_checksums_sha256"].items()
    )
    report = ValidationReport(
        counts,
        count("SELECT count(*)-count(DISTINCT esco_uri) FROM taxonomy_skills"),
        count(
            "SELECT count(*) FROM taxonomy_skills "
            "WHERE preferred_label IS NULL OR trim(preferred_label)=''"
        ),
        count(
            "SELECT count(*) FROM taxonomy_skill_aliases a "
            "LEFT JOIN taxonomy_skills s USING(skill_id) WHERE s.skill_id IS NULL"
        ),
        count(
            "SELECT count(*) FROM taxonomy_skill_relations r "
            "LEFT JOIN taxonomy_skills a ON r.source_uri=a.esco_uri "
            "LEFT JOIN taxonomy_skills b ON r.target_uri=b.esco_uri "
            "WHERE a.skill_id IS NULL OR b.skill_id IS NULL"
        ),
        count(
            "SELECT count(*) FROM taxonomy_occupation_skill_relations r "
            "LEFT JOIN taxonomy_occupations o USING(occupation_id) "
            "LEFT JOIN taxonomy_skills s USING(skill_id) "
            "WHERE o.occupation_id IS NULL OR s.skill_id IS NULL"
        ),
        count(
            "SELECT count(*) FROM (SELECT normalized_alias "
            "FROM taxonomy_skill_aliases GROUP BY 1 HAVING count(*)>1)"
        ),
        count(
            "SELECT count(DISTINCT normalized_alias) "
            "FROM taxonomy_skill_aliases WHERE ambiguous"
        ),
        count(
            "SELECT count(*) FROM taxonomy_skills WHERE language NOT IN "
            f"({','.join(repr(item) for item in SUPPORTED_LANGUAGES)})"
        ),
        count(
            "SELECT count(*) FROM taxonomy_skill_relations "
            "WHERE source_uri IS NULL OR target_uri IS NULL"
        ),
        count(
            "SELECT count(*) FROM taxonomy_skills "
            "WHERE esco_version IS NULL OR trim(esco_version)=''"
        ),
        checksum_failures,
        int(manifest["rejection_count"]),
    )
    connection.close()
    return report


class TaxonomyIndex:
    """Read-only DuckDB-backed deterministic taxonomy candidate index."""

    def __init__(self, root: Path) -> None:
        self.connection = duckdb.connect()
        create_views(self.connection, root)

    def search(
        self, query: str, *, limit: int = 10, fuzzy: bool = True
    ) -> list[dict[str, Any]]:
        normalized = normalize_alias(query)
        rows = self.connection.execute(
            "SELECT a.alias_text,a.normalized_alias,a.alias_type,a.ambiguous,"
            "a.blocked,s.skill_id,s.esco_uri,s.preferred_label "
            "FROM taxonomy_skill_aliases a JOIN taxonomy_skills s USING(skill_id)"
        ).fetchall()
        results = []
        for (
            alias_text,
            candidate,
            alias_type,
            ambiguous,
            blocked,
            skill_id,
            uri,
            label,
        ) in rows:
            score = (
                1.0
                if candidate == normalized
                else SequenceMatcher(None, normalized, candidate).ratio()
            )
            if candidate == normalized or fuzzy:
                results.append(
                    {
                        "skill_id": skill_id,
                        "esco_uri": uri,
                        "preferred_label": label,
                        "matched_alias": alias_text,
                        "alias_type": alias_type,
                        "similarity": round(score, 6),
                        "ambiguous": bool(ambiguous),
                        "blocked": bool(blocked),
                        "certain": score == 1.0 and not ambiguous and not blocked,
                    }
                )
        results.sort(
            key=lambda item: (
                -item["similarity"],
                item["preferred_label"].casefold(),
                item["skill_id"],
            )
        )
        return results[: max(1, limit)]

    def by_uri(self, uri: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM taxonomy_skills WHERE esco_uri=?", [uri]
        ).fetchone()
        return (
            dict(
                zip([item[0] for item in self.connection.description], row, strict=True)
            )
            if row
            else None
        )

    def occupations(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        normalized = normalize_alias(query)
        rows = self.connection.execute(
            "SELECT occupation_id,esco_uri,preferred_label FROM taxonomy_occupations"
        ).fetchall()
        ranked = [
            {
                "occupation_id": item[0],
                "esco_uri": item[1],
                "preferred_label": item[2],
                "similarity": round(
                    SequenceMatcher(None, normalized, normalize_alias(item[2])).ratio(),
                    6,
                ),
            }
            for item in rows
        ]
        return sorted(
            ranked,
            key=lambda item: (
                -item["similarity"],
                item["preferred_label"].casefold(),
                item["occupation_id"],
            ),
        )[:limit]

    def occupation_skills(self, occupation_id: str) -> list[dict[str, Any]]:
        columns = "s.skill_id,s.esco_uri,s.preferred_label,r.relationship_type"
        rows = self.connection.execute(
            f"SELECT {columns} FROM taxonomy_occupation_skill_relations r "
            "JOIN taxonomy_skills s USING(skill_id) WHERE r.occupation_id=? "
            "ORDER BY s.preferred_label,s.skill_id",
            [occupation_id],
        ).fetchall()
        return [
            dict(
                zip(
                    ("skill_id", "esco_uri", "preferred_label", "relationship_type"),
                    row,
                    strict=True,
                )
            )
            for row in rows
        ]
