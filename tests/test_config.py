"""Tests for typed settings and path resolution."""

from pathlib import Path

import pytest

from skillpulse.config import REPOSITORY_ROOT, Settings


def test_default_data_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SKILLPULSE_DATA_DIR", raising=False)
    assert Settings().data_dir == REPOSITORY_ROOT / "data"


def test_overridden_absolute_data_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("SKILLPULSE_DATA_DIR", str(tmp_path))
    assert Settings().data_dir == tmp_path


def test_overridden_relative_data_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SKILLPULSE_DATA_DIR", "local-data")
    assert Settings().data_dir == REPOSITORY_ROOT / "local-data"


def test_log_level_is_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SKILLPULSE_LOG_LEVEL", "debug")
    assert Settings().log_level == "DEBUG"
