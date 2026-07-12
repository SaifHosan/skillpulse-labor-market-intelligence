"""Tests for the SkillPulse command-line interface."""

from pathlib import Path

import pytest

from skillpulse import __version__
from skillpulse.cli import main


def test_cli_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    output = capsys.readouterr().out
    assert "SkillPulse repository foundation tools" in output
    assert "doctor" in output


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == f"skillpulse {__version__}"


def test_cli_without_command_shows_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: skillpulse" in capsys.readouterr().out


def test_doctor_succeeds(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "doctor-data"
    monkeypatch.setenv("SKILLPULSE_DATA_DIR", str(data_dir))
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    assert "[PASS]" in output
    assert "all required checks passed" in output
    assert "[FAIL]" not in output
