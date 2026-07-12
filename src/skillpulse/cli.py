"""Command-line interface for the SkillPulse foundation."""

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TypeAlias

import duckdb

from skillpulse import __version__
from skillpulse.config import Settings, get_settings
from skillpulse.data.canonical import transform_nyc_job, transform_usajobs
from skillpulse.data.nyc_jobs import build_plan
from skillpulse.data.nyc_jobs import ingest as ingest_nyc
from skillpulse.data.usajobs import ingest_current, ingest_historical
from skillpulse.processing.postings import transform_records, validate
from skillpulse.taxonomy import TaxonomyIndex, discover_package, import_package
from skillpulse.taxonomy import validate_import as validate_taxonomy

CheckResult: TypeAlias = tuple[bool, str]


def _check_python() -> CheckResult:
    required = (3, 11)
    current = sys.version_info[:2]
    version = (
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    )
    if current >= required:
        return True, f"Python {version} is supported"
    return False, f"Python {version} is unsupported; Python 3.11+ is required"


def _check_settings() -> tuple[CheckResult, Settings | None]:
    try:
        settings = get_settings()
    except Exception as error:  # Pydantic provides the actionable error details.
        return (False, f"settings could not be loaded: {error}"), None
    return (
        True,
        "settings loaded "
        f"(data_dir={settings.data_dir}, log_level={settings.log_level})",
    ), settings


def _check_directory(path: Path) -> CheckResult:
    marker = path / ".skillpulse-write-check"
    try:
        path.mkdir(parents=True, exist_ok=True)
        marker.write_text("write check", encoding="utf-8")
        marker.unlink()
    except OSError as error:
        return False, f"data directory is not writable ({path}): {error}"
    return True, f"data directory is writable ({path})"


def _check_duckdb() -> CheckResult:
    try:
        result = duckdb.sql("SELECT 1 AS health_check").fetchone()
    except Exception as error:
        return False, f"DuckDB query failed: {error}"
    if result != (1,):
        return False, f"DuckDB returned an unexpected result: {result}"
    return True, f"DuckDB {duckdb.__version__} imported and query succeeded"


def run_doctor() -> int:
    """Run environment checks and return a process exit code."""
    results: list[CheckResult] = [_check_python()]
    settings_result, settings = _check_settings()
    results.append(settings_result)
    if settings is not None:
        results.extend(_check_directory(path) for path in settings.data_directories)
    else:
        results.append((False, "data directories not checked because settings failed"))
    results.append(_check_duckdb())

    for passed, message in results:
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {message}")

    if all(passed for passed, _ in results):
        print("SkillPulse doctor: all required checks passed.")
        return 0
    print("SkillPulse doctor: one or more required checks failed.")
    return 1


def _version_command() -> int:
    print(f"skillpulse {__version__}")
    return 0


def _doctor_command() -> int:
    return run_doctor()


def _ingest_historical_command(source: str) -> int:
    manifest = ingest_historical(source, get_settings().data_dir)
    print(f"Wrote {manifest.row_count} records; sha256={manifest.checksum_sha256}")
    return 0


def _ingest_current_command(keyword: str, location: str | None) -> int:
    settings = get_settings()
    query = {"Keyword": keyword}
    if location:
        query["LocationName"] = location
    if not settings.usajobs_api_key or not settings.usajobs_user_agent:
        print(
            "Current search requires SKILLPULSE_USAJOBS_API_KEY and "
            "SKILLPULSE_USAJOBS_USER_AGENT.",
            file=sys.stderr,
        )
        return 2
    manifest = ingest_current(
        query,
        settings.data_dir,
        api_key=settings.usajobs_api_key,
        user_agent=settings.usajobs_user_agent,
    )
    print(f"Wrote {manifest.row_count} records; sha256={manifest.checksum_sha256}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="skillpulse",
        description="SkillPulse repository foundation tools.",
    )
    subparsers = parser.add_subparsers(dest="command")

    version_parser = subparsers.add_parser("version", help="show package version")
    version_parser.set_defaults(handler=_version_command)

    doctor_parser = subparsers.add_parser(
        "doctor", help="check the local development environment"
    )
    doctor_parser.set_defaults(handler=_doctor_command)
    ingest_parser = subparsers.add_parser("ingest-usajobs", help="ingest USAJOBS data")
    modes = ingest_parser.add_subparsers(dest="ingest_mode", required=True)
    historical = modes.add_parser("historical", help="ingest historical JSON")
    historical.add_argument("source")
    current = modes.add_parser("current", help="search the current API")
    current.add_argument("--keyword", required=True)
    current.add_argument("--location")
    ingest = subparsers.add_parser("ingest", help="ingest source data")
    ingest_sources = ingest.add_subparsers(dest="source", required=True)
    nyc = ingest_sources.add_parser("nyc-jobs", help="ingest NYC Open Data jobs")
    nyc.add_argument("--limit", type=int, default=100)
    nyc.add_argument("--page-size", type=int, default=1000)
    nyc.add_argument("--start-date", type=date.fromisoformat)
    nyc.add_argument("--end-date", type=date.fromisoformat)
    nyc.add_argument("--snapshot-id", default=None)
    nyc.add_argument("--output-dir", type=Path)
    nyc.add_argument("--dry-run", action="store_true")
    transform = subparsers.add_parser("transform", help="transform raw snapshots")
    transform_modes = transform.add_subparsers(dest="transform_mode", required=True)
    postings = transform_modes.add_parser("postings", help="create canonical Parquet")
    postings.add_argument("--source", choices=("usajobs", "nyc_jobs"), required=True)
    postings.add_argument("--snapshot-id", required=True)
    postings.add_argument("--output-dir", type=Path)
    data = subparsers.add_parser("data", help="inspect processed data")
    data_modes = data.add_subparsers(dest="data_mode", required=True)
    validation = data_modes.add_parser("validate", help="validate canonical postings")
    validation.add_argument("--output-dir", type=Path)
    validation.add_argument("--json", action="store_true")
    validation.add_argument("--max-errors", type=int, default=0)
    taxonomy = subparsers.add_parser("taxonomy", help="import and query taxonomies")
    taxonomy_modes = taxonomy.add_subparsers(dest="taxonomy_mode", required=True)
    esco = taxonomy_modes.add_parser("import-esco", help="import an ESCO CSV package")
    esco.add_argument("--path", type=Path)
    esco.add_argument("--version")
    esco.add_argument("--language", default=None)
    esco.add_argument("--output-dir", type=Path)
    esco.add_argument("--dry-run", action="store_true")
    taxonomy_validate = taxonomy_modes.add_parser(
        "validate", help="validate an ESCO import"
    )
    taxonomy_validate.add_argument("--root", type=Path, required=True)
    taxonomy_validate.add_argument("--json", action="store_true")
    taxonomy_validate.add_argument("--max-errors", type=int, default=0)
    search = taxonomy_modes.add_parser("search", help="search ESCO skill candidates")
    search.add_argument("query")
    search.add_argument("--root", type=Path, required=True)
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--exact", action="store_true")
    search.add_argument("--json", action="store_true")
    collisions = taxonomy_modes.add_parser("collisions", help="show alias collisions")
    collisions.add_argument("--root", type=Path, required=True)
    collisions.add_argument("--json", action="store_true")
    occupation = taxonomy_modes.add_parser("occupation", help="search ESCO occupations")
    occupation.add_argument("query")
    occupation.add_argument("--root", type=Path, required=True)
    occupation.add_argument("--limit", type=int, default=10)
    occupation.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the SkillPulse command-line interface."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "ingest-usajobs" and args.ingest_mode == "historical":
        return _ingest_historical_command(args.source)
    if args.command == "ingest-usajobs" and args.ingest_mode == "current":
        return _ingest_current_command(args.keyword, args.location)
    settings = get_settings()
    if args.command == "ingest" and args.source == "nyc-jobs":
        snapshot_id = args.snapshot_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        plan = build_plan(
            limit=args.limit,
            page_size=args.page_size,
            start_date=args.start_date,
            end_date=args.end_date,
            snapshot_id=snapshot_id,
            output_dir=args.output_dir or settings.data_dir,
            dataset_id=settings.nyc_jobs_dataset_id,
        )
        if args.dry_run:
            print(json.dumps(plan.__dict__, indent=2, sort_keys=True))
            return 0
        manifest = ingest_nyc(plan)
        print(
            f"Wrote {manifest.row_count} NYC Jobs records in snapshot "
            f"{manifest.snapshot_id}"
        )
        return 0
    if args.command == "transform" and args.transform_mode == "postings":
        root = args.output_dir or settings.data_dir
        raw = root / "raw" / args.source / args.snapshot_id
        files = (
            [raw / "records.json"]
            if args.source == "usajobs"
            else sorted(raw.glob("page-*.json"))
        )
        records = [
            record
            for path in files
            for record in json.loads(path.read_text(encoding="utf-8"))
        ]
        transformer = (
            transform_usajobs if args.source == "usajobs" else transform_nyc_job
        )
        output_manifest = transform_records(
            records,
            source=args.source,
            snapshot_id=args.snapshot_id,
            transformer=transformer,
            output_root=root,
        )
        print(
            f"Canonical records: {output_manifest.record_count}; "
            f"rejected: {output_manifest.rejection_count}"
        )
        return 0
    if args.command == "data" and args.data_mode == "validate":
        report = validate(
            (args.output_dir or settings.data_dir) / "processed" / "job_postings"
        )
        if args.json:
            print(report.to_json())
        else:
            print(
                f"Rows: {report.total_rows}; sources: {dict(report.rows_by_source)}; "
                f"rejected: {report.rejected_record_count}"
            )
        errors = (
            report.duplicate_posting_ids
            + report.duplicate_source_record_ids
            + report.missing_titles
            + report.invalid_date_ranges
            + report.impossible_salary_ranges
            + report.unsupported_salary_periods
            + report.missing_snapshot_ids
        )
        return 1 if errors > args.max_errors else 0
    if args.command == "taxonomy" and args.taxonomy_mode == "import-esco":
        package_path = args.path or settings.esco_package_path
        version = args.version or settings.esco_version
        if package_path is None or version is None:
            parser.error("ESCO package --path and --version are required")
        taxonomy_plan = discover_package(
            package_path,
            version=version,
            language=args.language or settings.esco_language,
            output_root=args.output_dir or settings.data_dir,
        )
        if args.dry_run:
            print(json.dumps(taxonomy_plan.__dict__, indent=2, sort_keys=True))
            return 0
        imported = import_package(taxonomy_plan)
        print(
            f"Imported {imported.output_row_counts.get('skills', 0)} ESCO skills; "
            f"collisions: {imported.collision_count}"
        )
        return 0
    if args.command == "taxonomy" and args.taxonomy_mode == "validate":
        taxonomy_report = validate_taxonomy(args.root)
        print(
            taxonomy_report.to_json()
            if args.json
            else (
                f"Tables: {dict(taxonomy_report.table_row_counts)}; "
                f"collisions: {taxonomy_report.alias_collisions}; "
                f"rejections: {taxonomy_report.rejection_count}"
            )
        )
        errors = (
            taxonomy_report.duplicate_skill_uris
            + taxonomy_report.missing_preferred_labels
            + taxonomy_report.orphan_aliases
            + taxonomy_report.orphan_skill_relations
            + taxonomy_report.orphan_occupation_skill_relations
            + taxonomy_report.unsupported_languages
            + taxonomy_report.malformed_relationship_endpoints
            + taxonomy_report.missing_version_metadata
            + taxonomy_report.checksum_failures
        )
        return 1 if errors > args.max_errors else 0
    if args.command == "taxonomy" and args.taxonomy_mode == "search":
        results = TaxonomyIndex(args.root).search(
            args.query, limit=args.limit, fuzzy=not args.exact
        )
        print(
            json.dumps(results, indent=2, sort_keys=True)
            if args.json
            else "\n".join(
                f"{item['preferred_label']} ({item['similarity']:.3f}, "
                f"certain={item['certain']})"
                for item in results
            )
        )
        return 0
    if args.command == "taxonomy" and args.taxonomy_mode == "collisions":
        results = json.loads(
            (args.root / "collisions.json").read_text(encoding="utf-8")
        )
        print(
            json.dumps(results, indent=2, sort_keys=True)
            if args.json
            else f"Alias collisions: {len(results)}"
        )
        return 0
    if args.command == "taxonomy" and args.taxonomy_mode == "occupation":
        index = TaxonomyIndex(args.root)
        results = index.occupations(args.query, limit=args.limit)
        for item in results:
            item["skills"] = index.occupation_skills(item["occupation_id"])
        print(
            json.dumps(results, indent=2, sort_keys=True)
            if args.json
            else "\n".join(
                f"{item['preferred_label']} ({len(item['skills'])} skills)"
                for item in results
            )
        )
        return 0
    handler: Callable[[], int] | None = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    return handler()
