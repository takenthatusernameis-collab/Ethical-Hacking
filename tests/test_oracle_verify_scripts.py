"""Regression guard keeping every root ``oracle_verify_*.py`` script honest.

The independent oracle scripts at the repository root re-implement pure
helpers from ``ethscan`` and compare outputs over hostile input matrices.
Only some of them had a ``tests/test_oracle_verify_*.py`` wrapper importing
their helpers, so the unwrapped scripts were executed by nothing in the
test suite. When the ftp and smtp version assessors learned to report bare
single-component majors (``(\\d+(?:\\.\\d+){0,2})``), their property tests
were updated but the root oracle scripts were not, and both silently
rotted: each exited 1 with mismatches against the intentionally changed
behavior while ``pytest`` stayed green.

This module runs every ``oracle_verify_*.py`` script as a subprocess --
the same way a user runs it -- and asserts on its exit code, so a script
drifting away from the code (or a code change breaking an oracle) fails
the suite instead of passing unnoticed. Running them as subprocesses
rather than importing them also covers ``oracle_verify_ssl.py``, which
executes its verification at import time instead of behind ``main()``.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

_SCRIPTS = sorted(REPO_ROOT.glob("oracle_verify_*.py"))


def _script_id(script: Path) -> str:
    return script.stem


@pytest.mark.parametrize("script", _SCRIPTS, ids=_script_id)
def test_oracle_verify_script_passes(script: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(script)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, (
        f"{script.name} exited {result.returncode}\n"
        f"{result.stdout}\n{result.stderr}"
    )


def test_oracle_verify_script_discovery_finds_plausible_count() -> None:
    """Guard the discovery itself: a broken glob would make the checks above vacuous."""
    assert len(_SCRIPTS) >= 40, (
        "oracle_verify_*.py discovery found too few scripts "
        f"({len(_SCRIPTS)}); the repo-root glob may have regressed"
    )
