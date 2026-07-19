"""Offline tests for ESCO discovery, import, collisions, validation, and lookup."""

import csv
import json
from pathlib import Path

import duckdb
import pytest

from skillpulse.cli import main
from skillpulse.taxonomy import (
    TABLE_SCHEMAS,
    TaxonomyIndex,
    create_views,
    discover_package,
    import_package,
    normalize_alias,
    validate_import,
)


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def package(root: Path, *, alternate_names: bool = False) -> Path:
    source = root / "synthetic-esco"
    names = (
        ("concepts.csv", "jobs.csv")
        if alternate_names
        else ("skills_en.csv", "occupations_en.csv")
    )
    write_csv(
        source / names[0],
        [
            {
                "conceptUri": "urn:skill:ml",
                "preferredLabel": "Machine Learning",
                "altLabels": "ML|shared",
                "description": "Synthetic skill",
                "skillType": "skill",
            },
            {
                "conceptUri": "urn:skill:shared",
                "preferredLabel": "Shared",
                "altLabels": "shared|C++|C#|.NET|R|Node.js|CI/CD",
                "description": "Synthetic collision",
                "skillType": "skill",
            },
            {
                "conceptUri": "urn:skill:it",
                "preferredLabel": "IT",
                "altLabels": "",
                "description": "Synthetic blocked term",
                "skillType": "skill",
            },
            {
                "conceptUri": "",
                "preferredLabel": "Malformed",
                "altLabels": "",
                "description": "",
                "skillType": "skill",
            },
        ],
    )
    write_csv(
        source / "broader.csv",
        [
            {
                "broaderConceptUri": "urn:skill:ml",
                "narrowerConceptUri": "urn:skill:shared",
                "relationType": "broader",
            }
        ],
    )
    write_csv(
        source / names[1],
        [
            {
                "conceptUri": "urn:occupation:data",
                "preferredLabel": "Data Scientist",
                "altLabels": "Data Science Professional",
                "code": "SYN-1",
            }
        ],
    )
    write_csv(
        source / "occupation_skill.csv",
        [
            {
                "occupationUri": "urn:occupation:data",
                "skillUri": "urn:skill:ml",
                "relationType": "essential",
            },
            {
                "occupationUri": "urn:occupation:data",
                "skillUri": "urn:skill:missing",
                "relationType": "optional",
            },
        ],
    )
    return source


def imported(tmp_path: Path) -> Path:
    plan = discover_package(
        package(tmp_path),
        version="1.2-test",
        language="en",
        output_root=tmp_path / "output",
    )
    import_package(plan)
    return Path(plan.output_path)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("  MACHINE   Learning ", "machine learning"),
        ("Ｃ＋＋", "c++"),
        ("C", "c"),
        ("C++", "c++"),
        ("C#", "c#"),
        (".NET", ".net"),
        ("R", "r"),
        ("Node.js", "node.js"),
        ("CI/CD", "ci/cd"),
    ],
)
def test_alias_normalization_preserves_technical_punctuation(
    value: str, expected: str
) -> None:
    assert normalize_alias(value) == expected
    assert normalize_alias(value) == normalize_alias(value)


def test_discovery_supports_alternate_names_and_errors(tmp_path: Path) -> None:
    plan = discover_package(
        package(tmp_path, alternate_names=True),
        version="test",
        language="en",
        output_root=tmp_path,
    )
    assert set(plan.files) == {
        "skills",
        "skill_relations",
        "occupations",
        "occupation_skill_relations",
    }
    with pytest.raises(ValueError, match="unsupported"):
        discover_package(
            Path(plan.package_path), version="test", language="fr", output_root=tmp_path
        )
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="no skill"):
        discover_package(empty, version="test", language="en", output_root=tmp_path)
    write_csv(
        Path(plan.package_path) / "duplicate.csv",
        [
            {
                "conceptUri": "x",
                "preferredLabel": "X",
                "altLabels": "",
                "description": "",
                "skillType": "skill",
            }
        ],
    )
    with pytest.raises(ValueError, match="multiple candidate"):
        discover_package(
            Path(plan.package_path), version="test", language="en", output_root=tmp_path
        )


def test_official_v1_2_1_headers_ignore_derived_collections(tmp_path: Path) -> None:
    source = tmp_path / "official-layout"
    write_csv(
        source / "canonical-skills.csv",
        [
            {
                "conceptType": "KnowledgeSkillCompetence",
                "conceptUri": "urn:skill:one",
                "skillType": "skill/competence",
                "reuseLevel": "cross-sector",
                "preferredLabel": "Primary skill",
                "altLabels": "First alias\nSecond alias",
                "hiddenLabels": "",
                "status": "released",
                "modifiedDate": "2024-01-01",
                "scopeNote": "",
                "definition": "",
                "inScheme": "urn:scheme:skills",
                "description": "Description",
            },
            {
                "conceptType": "KnowledgeSkillCompetence",
                "conceptUri": "urn:skill:one",
                "skillType": "skill/competence",
                "reuseLevel": "cross-sector",
                "preferredLabel": "Primary skill",
                "altLabels": "First alias\nSecond alias",
                "hiddenLabels": "",
                "status": "released",
                "modifiedDate": "2024-02-01",
                "scopeNote": "",
                "definition": "",
                "inScheme": "urn:scheme:skills",
                "description": "Description",
            },
        ],
    )
    write_csv(
        source / "derived-skill-collection.csv",
        [
            {
                "conceptType": "KnowledgeSkillCompetence",
                "conceptUri": "urn:skill:one",
                "preferredLabel": "Primary skill",
                "status": "released",
                "skillType": "skill/competence",
                "reuseLevel": "cross-sector",
                "altLabels": "",
                "description": "Description",
                "broaderConceptUri": "urn:collection:one",
                "broaderConceptPT": "Collection",
            }
        ],
    )
    write_csv(
        source / "canonical-occupations.csv",
        [
            {
                "conceptType": "Occupation",
                "conceptUri": "urn:occupation:one",
                "iscoGroup": "1234",
                "preferredLabel": "Test occupation",
                "altLabels": "",
                "hiddenLabels": "",
                "status": "released",
                "modifiedDate": "2024-01-01",
                "regulatedProfessionNote": "unregulated",
                "scopeNote": "",
                "definition": "",
                "inScheme": "urn:scheme:occupations",
                "description": "Description",
                "code": "1234.1",
                "naceCode": "",
            },
            {
                "conceptType": "Occupation",
                "conceptUri": "urn:occupation:one",
                "iscoGroup": "1234",
                "preferredLabel": "Test occupation",
                "altLabels": "",
                "hiddenLabels": "",
                "status": "released",
                "modifiedDate": "2024-02-01",
                "regulatedProfessionNote": "unregulated",
                "scopeNote": "",
                "definition": "",
                "inScheme": "urn:scheme:occupations",
                "description": "Description",
                "code": "1234.1",
                "naceCode": "",
            },
        ],
    )
    write_csv(
        source / "occupation-groups.csv",
        [
            {
                "conceptType": "ISCOGroup",
                "conceptUri": "urn:group:one",
                "code": "1234",
                "preferredLabel": "Test group",
                "status": "released",
                "altLabels": "",
                "inScheme": "urn:scheme:groups",
                "description": "Description",
            }
        ],
    )
    write_csv(
        source / "skill-relations.csv",
        [
            {
                "originalSkillUri": "urn:skill:one",
                "originalSkillType": "skill/competence",
                "relationType": "optional",
                "relatedSkillType": "knowledge",
                "relatedSkillUri": "urn:skill:one",
            }
        ],
    )
    write_csv(
        source / "occupation-skill-relations.csv",
        [
            {
                "occupationUri": "urn:occupation:one",
                "occupationLabel": "Test occupation",
                "relationType": "essential",
                "skillType": "skill/competence",
                "skillUri": "urn:skill:one",
                "skillLabel": "Primary skill",
            }
        ],
    )

    plan = discover_package(
        source, version="1.2.1", language="en", output_root=tmp_path / "output"
    )
    assert {name: Path(path).name for name, path in plan.files.items()} == {
        "occupation_skill_relations": "occupation-skill-relations.csv",
        "occupations": "canonical-occupations.csv",
        "skill_relations": "skill-relations.csv",
        "skills": "canonical-skills.csv",
    }
    manifest = import_package(plan)
    root = Path(plan.output_path)
    assert manifest.output_row_counts == {
        "skills": 1,
        "skill_aliases": 3,
        "skill_relations": 1,
        "occupations": 1,
        "occupation_skill_relations": 1,
    }
    assert manifest.rejection_count == 2
    rejections = json.loads((root / "rejections.json").read_text(encoding="utf-8"))
    assert rejections == [
        {"reason": "duplicate URI", "row": "3", "table": "skills"},
        {"reason": "duplicate URI", "row": "3", "table": "occupations"},
    ]
    assert not list(root.glob("*.load.csv"))
    assert validate_import(root).duplicate_skill_uris == 0
    index = TaxonomyIndex(root)
    assert index.search("First alias", fuzzy=False)[0]["preferred_label"] == (
        "Primary skill"
    )
    assert index.search("Second alias", fuzzy=False)[0]["preferred_label"] == (
        "Primary skill"
    )


def test_import_manifest_collisions_views_validation_and_overwrite(
    tmp_path: Path,
) -> None:
    plan = discover_package(
        package(tmp_path),
        version="1.2-test",
        language="en",
        output_root=tmp_path / "output",
    )
    manifest = import_package(plan)
    root = Path(plan.output_path)
    assert manifest.output_row_counts["skills"] == 3
    assert manifest.rejection_count == 2 and manifest.collision_count == 1
    assert set(manifest.output_checksums_sha256) >= {
        f"{table}.parquet" for table in TABLE_SCHEMAS
    }
    collisions = json.loads((root / "collisions.json").read_text())
    assert (
        collisions[0]["normalized_alias"] == "shared"
        and collisions[0]["collision_count"] == 2
    )
    connection = duckdb.connect()
    create_views(connection, root)
    assert all(
        connection.execute(f"SELECT count(*) FROM taxonomy_{table}").fetchone()
        is not None
        for table in TABLE_SCHEMAS
    )
    report = validate_import(root)
    assert (
        report.alias_collisions == 1
        and report.rejection_count == 2
        and report.checksum_failures == 0
    )
    assert (
        report.orphan_aliases
        == report.orphan_skill_relations
        == report.orphan_occupation_skill_relations
        == 0
    )
    with pytest.raises(FileExistsError):
        import_package(plan)


def test_lookup_exact_fuzzy_ambiguity_uri_and_occupation(tmp_path: Path) -> None:
    root = imported(tmp_path)
    index = TaxonomyIndex(root)
    exact = index.search("ML", fuzzy=False)
    assert exact[0]["preferred_label"] == "Machine Learning" and exact[0]["certain"]
    ambiguous = index.search("shared", fuzzy=False)
    assert len(ambiguous) >= 2 and all(
        item["ambiguous"] and not item["certain"] for item in ambiguous
    )
    blocked = index.search("IT", fuzzy=False)
    assert blocked[0]["blocked"] and not blocked[0]["certain"]
    fuzzy = index.search("machine learnin", limit=2)
    assert (
        fuzzy[0]["preferred_label"] == "Machine Learning"
        and fuzzy[0]["similarity"] > fuzzy[1]["similarity"]
    )
    assert index.by_uri("urn:skill:ml")["preferred_label"] == "Machine Learning"
    occupations = index.occupations("data scientist")
    assert occupations[0]["preferred_label"] == "Data Scientist"
    assert (
        index.occupation_skills(occupations[0]["occupation_id"])[0]["preferred_label"]
        == "Machine Learning"
    )


def test_taxonomy_cli_dry_run_search_validation_and_collisions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = package(tmp_path)
    output = tmp_path / "output"
    arguments = [
        "taxonomy",
        "import-esco",
        "--path",
        str(source),
        "--version",
        "test",
        "--output-dir",
        str(output),
    ]
    assert main([*arguments, "--dry-run"]) == 0 and not (output / "processed").exists()
    assert main(arguments) == 0
    root = (
        output
        / "processed"
        / "taxonomy"
        / "provider=esco"
        / "version=test"
        / "language=en"
    )
    assert main(["taxonomy", "validate", "--root", str(root), "--json"]) == 0
    assert (
        main(
            [
                "taxonomy",
                "search",
                "machine learning",
                "--root",
                str(root),
                "--exact",
                "--json",
            ]
        )
        == 0
    )
    assert main(["taxonomy", "collisions", "--root", str(root), "--json"]) == 0
    assert (
        main(
            ["taxonomy", "occupation", "data scientist", "--root", str(root), "--json"]
        )
        == 0
    )
    output_text = capsys.readouterr().out
    assert "Machine Learning" in output_text and "Data Scientist" in output_text
