"""Oracle verification tests for ethscan.dnsbrute pure helpers.

These tests verify the pure helper functions in ethscan.dnsbrute against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_dnsbrute.py; this file exposes them as regression tests.

Functions verified:
- build_axfr_query (against RFC 1035 wire format specification)
- _parse_dns_name (against a from-scratch wire-format decoder)
- parse_dns_response (against a from-scratch RFC 1035 response parser)
- _extract_ns_records (against a from-scratch record parser)
- _is_subdomain_of (against a from-scratch domain relationship checker)
"""

from __future__ import annotations

from typing import Any

from oracle_verify_dnsbrute import (
    verify_build_axfr_query,
    verify_extract_ns_records,
    verify_is_subdomain_of,
    verify_parse_dns_name,
    verify_parse_dns_response,
)

import pytest


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[Any, ...]]) -> None:
    if mismatches:
        details = "\n".join(
            f"  {func_name}({inp}) => ours={ours!r}, oracle={oracle!r}"
            for inp, ours, oracle in mismatches[:20]
        )
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_build_axfr_query_matches_oracle() -> None:
    """build_axfr_query matches the RFC 1035 wire format oracle."""
    _fail_on_mismatches("build_axfr_query", verify_build_axfr_query())


def test_parse_dns_name_matches_oracle() -> None:
    """_parse_dns_name matches the from-scratch wire-format decoder."""
    _fail_on_mismatches("_parse_dns_name", verify_parse_dns_name())


def test_parse_dns_response_matches_oracle() -> None:
    """parse_dns_response matches the from-scratch RFC 1035 response parser."""
    _fail_on_mismatches("parse_dns_response", verify_parse_dns_response())


def test_extract_ns_records_matches_oracle() -> None:
    """_extract_ns_records matches the from-scratch record parser."""
    _fail_on_mismatches("_extract_ns_records", verify_extract_ns_records())


def test_is_subdomain_of_matches_oracle() -> None:
    """_is_subdomain_of matches the from-scratch domain relationship checker."""
    _fail_on_mismatches("_is_subdomain_of", verify_is_subdomain_of())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])