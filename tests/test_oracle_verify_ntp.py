"""Oracle verification tests for ethscan.ntp pure helpers.

These tests verify the pure helper functions in ethscan.ntp against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_ntp.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- _build_time_request
- _build_monlist_request
- _format_ref_id
- _format_timestamp
- _parse_time_response
- _parse_monlist_response
"""

from __future__ import annotations

from oracle_verify_ntp import (
    verify_build_monlist_request,
    verify_build_time_request,
    verify_format_ref_id,
    verify_format_timestamp,
    verify_parse_monlist_response,
    verify_parse_time_response,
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


def test_build_time_request_matches_oracle() -> None:
    """_build_time_request output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_time_request", verify_build_time_request())


def test_build_monlist_request_matches_oracle() -> None:
    """_build_monlist_request output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_monlist_request", verify_build_monlist_request())


def test_format_ref_id_matches_oracle() -> None:
    """_format_ref_id output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_format_ref_id", verify_format_ref_id())


def test_format_timestamp_matches_oracle() -> None:
    """_format_timestamp output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_format_timestamp", verify_format_timestamp())


def test_parse_time_response_matches_oracle() -> None:
    """_parse_time_response output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_time_response", verify_parse_time_response())


def test_parse_monlist_response_matches_oracle() -> None:
    """_parse_monlist_response output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_monlist_response", verify_parse_monlist_response())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])