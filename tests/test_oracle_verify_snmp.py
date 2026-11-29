"""Oracle verification tests for ethscan.snmp pure helpers.

These tests verify the pure helper functions in ethscan.snmp against
independent oracles over a hostile input matrix. The independent oracles
live in oracle_verify_snmp.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Functions verified:
- _encode_length
- _encode_tlv
- _encode_integer
- _encode_octet_string
- _encode_base128
- _encode_oid_value
- _encode_oid
- _encode_null
- _build_get_request
- _parse_tlv
- _split_first_subidentifier
- _parse_oid
- _decode_varbind_value
- _parse_snmp_message
"""

from __future__ import annotations

from oracle_verify_snmp import (
    verify_build_get_request,
    verify_decode_varbind_value,
    verify_encode_base128,
    verify_encode_integer,
    verify_encode_length,
    verify_encode_null,
    verify_encode_octet_string,
    verify_encode_oid,
    verify_encode_oid_value,
    verify_encode_tlv,
    verify_parse_oid,
    verify_parse_snmp_message,
    verify_parse_tlv,
    verify_split_first_subidentifier,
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


def test_encode_length_matches_oracle() -> None:
    """_encode_length output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_length", verify_encode_length())


def test_encode_tlv_matches_oracle() -> None:
    """_encode_tlv output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_tlv", verify_encode_tlv())


def test_encode_integer_matches_oracle() -> None:
    """_encode_integer output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_integer", verify_encode_integer())


def test_encode_octet_string_matches_oracle() -> None:
    """_encode_octet_string output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_octet_string", verify_encode_octet_string())


def test_encode_base128_matches_oracle() -> None:
    """_encode_base128 output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_base128", verify_encode_base128())


def test_encode_oid_value_matches_oracle() -> None:
    """_encode_oid_value output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_oid_value", verify_encode_oid_value())


def test_encode_oid_matches_oracle() -> None:
    """_encode_oid output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_oid", verify_encode_oid())


def test_encode_null_matches_oracle() -> None:
    """_encode_null output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_encode_null", verify_encode_null())


def test_build_get_request_matches_oracle() -> None:
    """_build_get_request output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_build_get_request", verify_build_get_request())


def test_parse_tlv_matches_oracle() -> None:
    """_parse_tlv output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_tlv", verify_parse_tlv())


def test_split_first_subidentifier_matches_oracle() -> None:
    """_split_first_subidentifier output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_split_first_subidentifier", verify_split_first_subidentifier())


def test_parse_oid_matches_oracle() -> None:
    """_parse_oid output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_oid", verify_parse_oid())


def test_decode_varbind_value_matches_oracle() -> None:
    """_decode_varbind_value output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_decode_varbind_value", verify_decode_varbind_value())


def test_parse_snmp_message_matches_oracle() -> None:
    """_parse_snmp_message output matches the oracle for all hostile inputs."""
    _fail_on_mismatches("_parse_snmp_message", verify_parse_snmp_message())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])