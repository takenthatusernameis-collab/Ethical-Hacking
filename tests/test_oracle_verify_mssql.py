"""Oracle verification tests for ethscan.mssql pure helpers.

These tests verify the pure helper functions in ethscan.mssql against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_mssql.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- _build_prelogin_request
- _parse_prelogin_response
"""

from __future__ import annotations

from oracle_verify_mssql import (
    verify_build_prelogin_request,
    verify_parse_prelogin_response,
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


def test_build_prelogin_request_matches_oracle() -> None:
    """_build_prelogin_request output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_prelogin_request", verify_build_prelogin_request())


def test_parse_prelogin_response_matches_oracle() -> None:
    """_parse_prelogin_response output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_prelogin_response", verify_parse_prelogin_response())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])