"""Oracle verification tests for ethscan.netbios pure helpers.

These tests verify the pure helper functions in ethscan.netbios (name
encoding/decoding, qname construction, name-flag decoding, and NBSTAT RDATA
parsing) against independent RFC 1001/1002 oracles over a hostile/truncated
input matrix. The independent oracles live in
oracle_verify_netbios_helpers.py; this file exposes them as regression tests
so they run as part of the pytest gate.

Network paths (_send_recv, run_netbios, _derive_assessment) are intentionally
not covered here: they require UDP sockets or live responders. The full NBNS
response parser is covered separately by
tests/test_netbios_response_differential_property.py and
oracle_verify_netbios.py.

Functions verified:
- _encode_name_chars / _decode_name_chars / _encode_qname
- _parse_name_flags
- _parse_nbtstat_rdata
"""

from __future__ import annotations

import pytest

from oracle_verify_netbios_helpers import (
    oracle_decode_name_chars,
    oracle_encode_name_chars,
    oracle_parse_name_flags,
    oracle_parse_nbtstat_rdata,
    verify_encoding,
    verify_flags,
    verify_rdata,
)
from ethscan import netbios


def _fail_on_mismatches(func_name: str, mismatches: list[tuple[str, str, str]]) -> None:
    if mismatches:
        details = "\n".join(f"  {func_name}({case}) => {detail}" for _, case, detail in mismatches[:20])
        if len(mismatches) > 20:
            details += f"\n  ... and {len(mismatches) - 20} more"
        pytest.fail(f"{func_name} has {len(mismatches)} mismatches:\n{details}")


def test_encode_decode_qname_matches_oracle() -> None:
    """First-level name encoding/decoding/qname match the RFC 1001 oracle."""
    _fail_on_mismatches("_encode_name_chars/_decode_name_chars/_encode_qname", verify_encoding())


def test_parse_name_flags_matches_oracle() -> None:
    """_parse_name_flags matches the independent 16-bit flag oracle for all values."""
    _fail_on_mismatches("_parse_name_flags", verify_flags())


def test_parse_nbtstat_rdata_matches_oracle() -> None:
    """_parse_nbtstat_rdata matches the RFC 1002 4.2.18 oracle, incl. truncation."""
    _fail_on_mismatches("_parse_nbtstat_rdata", verify_rdata())


def test_oracle_detects_implementation_mutations() -> None:
    """The oracles are not vacuous: seeded implementation mutations are detected."""
    import random

    # Broken encoding: no upper-casing. Mixed-case names must diverge.
    def broken_encode(name: str, suffix: int) -> bytes:
        padded = name.encode("ascii")[:15].ljust(15, b" ")
        raw = padded + bytes([suffix & 0xFF])
        chars = bytearray()
        for byte in raw:
            chars.append((byte >> 4) + 0x41)
            chars.append((byte & 0x0F) + 0x41)
        return bytes(chars)

    rng = random.Random(7)
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -_"
    detected = False
    for _ in range(300):
        name = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 20)))
        suffix = rng.randrange(256)
        if broken_encode(name, suffix) != oracle_encode_name_chars(name, suffix):
            detected = True
            break
    assert detected, "encode oracle failed to detect a missing upper-casing mutation"

    # Broken flags: drop the conflict bit (0x0800).
    def broken_flags(flags: int) -> dict[str, object]:
        return oracle_parse_name_flags(flags & ~0x0800)

    assert any(
        broken_flags(f) != oracle_parse_name_flags(f) for f in range(65536)
    ), "flags oracle failed to detect a dropped conflict bit"

    # Broken RDATA: drop the trailing MAC (a targeted parsing mutation).
    def broken_rdata(rdata: bytes) -> dict[str, object]:
        result = netbios._parse_nbtstat_rdata(rdata)
        result["mac"] = None
        return result

    detected = False
    for _ in range(200):
        count = rng.randint(0, 4)
        rdata = bytearray([count])
        for _ in range(count):
            rdata += bytes(rng.randrange(256) for _ in range(18))
        rdata += bytes(rng.randrange(256) for _ in range(6))
        payload = bytes(rdata)
        if broken_rdata(payload) != oracle_parse_nbtstat_rdata(payload):
            detected = True
            break
    assert detected, "rdata oracle failed to detect a missing-MAC mutation"

    # Sanity: the oracles agree with each other on valid inputs.
    assert netbios._encode_name_chars("SERVER", 0x20) == oracle_encode_name_chars("SERVER", 0x20)
    assert netbios._parse_name_flags(0x8403) == oracle_parse_name_flags(0x8403)
    assert netbios._decode_name_chars(b"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA") == oracle_decode_name_chars(
        b"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    )