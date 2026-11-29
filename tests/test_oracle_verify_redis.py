"""Oracle verification tests for ethscan.redis pure helpers.

These tests verify the pure helper functions in ethscan.redis against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_redis.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- _build_resp_array
- _parse_resp_simple_string
- _parse_resp_bulk_string
- _parse_resp
"""

from __future__ import annotations

from oracle_verify_redis import (
    verify_build_resp_array,
    verify_parse_resp,
    verify_parse_resp_bulk_string,
    verify_parse_resp_simple_string,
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


def test_build_resp_array_matches_oracle() -> None:
    """_build_resp_array output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_resp_array", verify_build_resp_array())


def test_parse_resp_simple_string_matches_oracle() -> None:
    """_parse_resp_simple_string output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_resp_simple_string", verify_parse_resp_simple_string())


def test_parse_resp_bulk_string_matches_oracle() -> None:
    """_parse_resp_bulk_string output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_resp_bulk_string", verify_parse_resp_bulk_string())


def test_parse_resp_matches_oracle() -> None:
    """_parse_resp output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_resp", verify_parse_resp())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])