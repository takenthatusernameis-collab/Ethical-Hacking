"""Oracle verification tests for ethscan.postgresql pure helpers.

These tests verify the pure helper functions in ethscan.postgresql against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_postgresql.py; this file exposes them as regression
tests so they run as part of the pytest gate.

Functions verified:
- _build_startup_request
- _parse_error_fields
- _parse_startup_response
"""

from __future__ import annotations

from oracle_verify_postgresql import (
    verify_build_startup_request,
    verify_parse_error_fields,
    verify_parse_startup_response,
)

import pytest


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[str, str, str]]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func_name}({inp}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_build_startup_request_matches_oracle() -> None:
    """_build_startup_request output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_startup_request", verify_build_startup_request())


def test_parse_error_fields_matches_oracle() -> None:
    """_parse_error_fields output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_error_fields", verify_parse_error_fields())


def test_parse_startup_response_matches_oracle() -> None:
    """_parse_startup_response output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_startup_response", verify_parse_startup_response())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])