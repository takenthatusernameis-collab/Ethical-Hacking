"""Oracle verification tests for ethscan.cli pure option validators."""

from __future__ import annotations

import contextlib
import io

import oracle_verify_cli


def test_oracle_verify_cli() -> None:
    assert oracle_verify_cli.main() == 0


def test_oracle_verify_cli_cidr_validators_are_wired() -> None:
    buffer = io.StringIO()
    with contextlib.redirect_stderr(buffer):
        assert oracle_verify_cli.main() == 0
    output = buffer.getvalue()
    assert "OK: _check_cidr" in output
    assert "OK: _check_cidrs" in output
