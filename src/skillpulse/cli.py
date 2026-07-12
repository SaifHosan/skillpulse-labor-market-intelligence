"""Command-line interface for the SkillPulse foundation."""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TypeAlias

import duckdb

from skillpulse import __version__
from skillpulse.config import Settings, get_settings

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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the SkillPulse command-line interface."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Callable[[], int] | None = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 0
    return handler()
