"""Oracle verification tests for ethscan.memcached pure helpers.

These tests verify the pure helper functions in ethscan.memcached against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_memcached.py; this file exposes them as regression
tests so they run as part of the pytest gate.

Functions verified:
- _build_memcached_request
- _parse_version_response
- _parse_stats_response
- _coerce_int
"""

from __future__ import annotations

from oracle_verify_memcached import (
    verify_build_memcached_request,
    verify_coerce_int,
    verify_parse_stats_response,
    verify_parse_version_response,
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


def test_build_memcached_request_matches_oracle() -> None:
    """_build_memcached_request output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_memcached_request", verify_build_memcached_request())


def test_parse_version_response_matches_oracle() -> None:
    """_parse_version_response output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_version_response", verify_parse_version_response())


def test_parse_stats_response_matches_oracle() -> None:
    """_parse_stats_response output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_stats_response", verify_parse_stats_response())


def test_coerce_int_matches_oracle() -> None:
    """_coerce_int output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_coerce_int", verify_coerce_int())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])