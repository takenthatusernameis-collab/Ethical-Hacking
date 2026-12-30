"""Oracle verification tests for ethscan.dnssec pure helpers.

These tests verify the pure helper functions in ethscan.dnssec against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_dnssec.py; this file exposes them as regression tests.

Functions verified:
- _get_parent_zone (against a from-scratch label-walking oracle)
- _parse_dns_name (against a from-scratch wire-format decoder)
- _parse_dnskey_response (against a from-scratch RFC 4034 parser)
- _parse_ds_response (against a from-scratch RFC 4034 parser)
- _build_dns_query (against a from-scratch RFC 1035/6891 wire builder)
"""

from __future__ import annotations

import random
import struct
from typing import Any

from ethscan.dnssec import _build_dns_query
from oracle_verify_dnssec import (
    verify_get_parent_zone,
    verify_parse_dns_name,
    verify_parse_dnskey_response,
    verify_parse_ds_response,
    verify_build_dns_query,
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


def test_get_parent_zone_matches_oracle() -> None:
    """_get_parent_zone matches the from-scratch label-walking oracle."""
    _fail_on_mismatches("_get_parent_zone", verify_get_parent_zone())


def test_parse_dns_name_matches_oracle() -> None:
    """_parse_dns_name matches the from-scratch wire-format decoder."""
    _fail_on_mismatches("_parse_dns_name", verify_parse_dns_name())


def test_parse_dnskey_response_matches_oracle() -> None:
    """_parse_dnskey_response matches the from-scratch RFC 4034 parser."""
    _fail_on_mismatches("_parse_dnskey_response", verify_parse_dnskey_response())


def test_parse_ds_response_matches_oracle() -> None:
    """_parse_ds_response matches the from-scratch RFC 4034 parser."""
    _fail_on_mismatches("_parse_ds_response", verify_parse_ds_response())


def test_build_dns_query_matches_oracle() -> None:
    """_build_dns_query matches the from-scratch RFC 1035/6891 wire builder."""
    _fail_on_mismatches("_build_dns_query", verify_build_dns_query())


def test_build_dns_query_uses_random_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 16-bit header ID is written from the query ID source."""
    monkeypatch.setattr(random, "randint", lambda low, high: 0xBEEF)
    query = _build_dns_query("example.com", 48, True)
    assert struct.unpack(">H", query[:2])[0] == 0xBEEF


if __name__ == "__main__":
    pytest.main([__file__, "-v"])