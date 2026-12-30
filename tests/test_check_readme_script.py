"""Regression tests for the standalone ``check_readme.py`` drift checker.

The test suite already guards README/CLI command and option sync through
``tests/test_readme_sync.py``. These tests cover the standalone script itself:
its parser, its option comparison (including boolean ``--foo/--no-foo`` pairs
and aliases), its exit codes, and its ability to run from any working
directory using the checkout's README rather than the caller's.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

import check_readme

REPO_ROOT = Path(__file__).resolve().parent.parent
README_PATH = REPO_ROOT / "README.md"


def _scan_bullet(readme: str) -> str:
    for line in readme.splitlines():
        if "`scan` command" in line:
            return line
    raise AssertionError("README has no scan bullet")


def _replace_in_bullet(readme: str, old: str, new: str) -> str:
    bullet = _scan_bullet(readme)
    assert old in bullet, f"{old!r} not found in scan bullet"
    return readme.replace(bullet, bullet.replace(old, new), 1)


def _report_bullet(readme: str) -> str:
    for line in readme.splitlines():
        if "`report` command" in line:
            return line
    raise AssertionError("README has no report bullet")


def test_collect_drift_real_readme_is_clean() -> None:
    assert check_readme.collect_drift(README_PATH.read_text(encoding="utf-8")) == []


def _synthetic_scan_readme() -> str:
    return "- **Example: `scan` command supports `--target`.**\n"


def test_collect_drift_requires_every_cli_command() -> None:
    problems = check_readme.collect_drift(_synthetic_scan_readme())
    missing = [p for p in problems if "not documented in README" in p]
    assert len(missing) == len(check_readme.cli.commands) - 1
    assert all("`scan`" not in p for p in missing)


def test_collect_drift_unknown_command() -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    renamed = _scan_bullet(readme).replace(
        "`scan` command", "`boguscommand` command", 1
    )
    problems = check_readme.collect_drift(readme.replace(_scan_bullet(readme), renamed, 1))
    assert any(
        "README documents unknown CLI command: boguscommand" in p
        for p in problems
    )


def test_collect_drift_missing_option() -> None:
    readme = _replace_in_bullet(README_PATH.read_text(encoding="utf-8"), "--workers", "")
    problems = check_readme.collect_drift(readme)
    assert any(
        "CLI options missing from README bullet for scan: ['--workers']" in p
        for p in problems
    )


def test_collect_drift_unknown_option() -> None:
    readme = _replace_in_bullet(
        README_PATH.read_text(encoding="utf-8"),
        "--workers",
        "--workers --definitely-not-an-option",
    )
    problems = check_readme.collect_drift(readme)
    assert any(
        "README documents options the CLI does not expose for scan: "
        "['--definitely-not-an-option']" in p
        for p in problems
    )


def test_collect_drift_boolean_secondary_option() -> None:
    readme = _replace_in_bullet(
        README_PATH.read_text(encoding="utf-8"),
        "--no-open-only",
        "",
    )
    problems = check_readme.collect_drift(readme)
    assert any(
        "CLI options missing from README bullet for scan: ['--no-open-only']"
        in p
        for p in problems
    )


def test_collect_drift_option_alias() -> None:
    readme = README_PATH.read_text(encoding="utf-8")
    bullet = _report_bullet(readme)
    drifted_bullet = re.sub(r"(?<!-)--format\b", "", bullet)
    assert drifted_bullet != bullet
    problems = check_readme.collect_drift(readme.replace(bullet, drifted_bullet, 1))
    assert any(
        "CLI options missing from README bullet for report: ['--format']" in p
        for p in problems
    )


def test_collect_drift_detects_removed_option_token_only(
    tmp_path: Path,
) -> None:
    # A token embedded in a longer option name must not be mistaken for the
    # documented option (e.g. removing "--format" from "--output-format").
    readme = README_PATH.read_text(encoding="utf-8")
    bullet = _report_bullet(readme)
    drifted_bullet = bullet.replace("--output-format", "--output-form")
    problems = check_readme.collect_drift(readme.replace(bullet, drifted_bullet, 1))
    assert any(
        "CLI options missing from README bullet for report: ['--output-format']"
        in p
        for p in problems
    )


def test_main_exit_zero_on_real_readme(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert check_readme.main() == 0
    output = capsys.readouterr().out
    assert "No drift (README and CLI agree)." in output


def test_main_exit_one_on_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    readme = _replace_in_bullet(README_PATH.read_text(encoding="utf-8"), "--workers", "")
    path = tmp_path / "README.md"
    path.write_text(readme, encoding="utf-8")
    monkeypatch.setattr(check_readme, "README_PATH", path)
    assert check_readme.main() == 1
    output = capsys.readouterr().out
    assert "DRIFT:" in output
    assert "--workers" in output


def test_main_exit_two_when_readme_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(check_readme, "README_PATH", tmp_path / "missing.md")
    assert check_readme.main() == 2
    assert "cannot read" in capsys.readouterr().err


def test_script_runs_from_another_working_directory(
    tmp_path: Path,
) -> None:
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "check_readme.py")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "No drift (README and CLI agree)." in result.stdout