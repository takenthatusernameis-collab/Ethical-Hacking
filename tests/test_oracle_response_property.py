"""Property tests locking the ``oracle`` response parsers.

``_parse_accept_response`` and ``_parse_refuse_response`` decode untrusted
Oracle TNS responses (Accept / Refuse) from a possibly hostile listener.
The existing ``test_oracle*`` tests only exercise a handful of fixed
examples, so a regression in the TNS header framing, version slicing, or
error-data / error-code extraction would still pass them.

These tests use an *independent* from-scratch TNS wire encoder (no
``ethscan`` helper is called) and assert full round-trip equality against
an oracle that computes the expected result from the high-level packet spec
(it never re-parses the produced bytes), plus known vectors, wrong-type /
too-short handling, a hostile-bytes fuzz, and an exhaustive truncation
sweep proving the parsers only ever return a dict with the documented key
set and never raise.
"""

from __future__ import annotations

import re
import random
import struct
from typing import Any

import pytest

from ethscan.oracle import _parse_accept_response, _parse_refuse_response

_PROPERTY_SEED = 20261201

_ACCEPT_KEYS = {"version", "error"}
_REFUSE_KEYS = {"error", "error_code"}


# ---------------------------------------------------------------------------
# Independent from-scratch TNS wire encoder (no ethscan helper used)
# ---------------------------------------------------------------------------


def _tns_header(pkt_type: int, total_length: int) -> bytes:
    """Build an 8-byte TNS header: !HHBBH."""
    return struct.pack("!HHBBH", total_length & 0xFFFF, 0x0000, pkt_type & 0xFF, 0x00, 0x0000)


def _build_accept_packet(version: int, *, pkt_type: int = 0x02, trailing: bytes = b"") -> bytes:
    """Build an Accept packet: TNS header + 2-byte version payload (+ trailing)."""
    payload = struct.pack("!H", version & 0xFFFF)
    header = _tns_header(pkt_type, 8 + len(payload))
    return header + payload + trailing


def _build_refuse_packet(
    error_data: bytes,
    *,
    pkt_type: int = 0x04,
    reason: int = 0,
    trailing: bytes = b"",
) -> bytes:
    """Build a Refuse packet: TNS header + reason(2) + data_length(2) + data (+ trailing)."""
    data_length = len(error_data)
    payload = bytearray()
    payload += struct.pack("!H", reason & 0xFFFF)
    payload += struct.pack("!H", data_length & 0xFFFF)
    payload += error_data
    header = _tns_header(pkt_type, 8 + len(payload))
    return header + bytes(payload) + trailing


# ---------------------------------------------------------------------------
# Independent oracle (computes expected result from the spec, not the bytes)
# ---------------------------------------------------------------------------


def _oracle_accept_result(version: int, pkt_type: int = 0x02) -> dict[str, Any]:
    """Expected result of _parse_accept_response for a well-formed Accept packet.

    Computed from the high-level spec (version int, packet type); the wire
    bytes are never re-parsed here.
    """
    if pkt_type != 0x02:
        return {
            "version": None,
            "error": f"Expected Accept response (type 0x02), got type 0x{pkt_type:02x}",
        }
    return {"version": f"{version & 0xFFFF}", "error": None}


def _oracle_refuse_result(error_data: bytes, pkt_type: int = 0x04) -> dict[str, Any]:
    """Expected result of _parse_refuse_response for a well-formed Refuse packet.

    Computed from the high-level spec (raw error_data bytes); the wire
    bytes are never re-parsed here.
    """
    if pkt_type != 0x04:
        return {
            "error": f"Expected Refuse response (type 0x04), got type 0x{pkt_type:02x}",
            "error_code": None,
        }
    error_str = error_data.decode("utf-8", errors="replace")
    match = re.search(r"\(ERR=(\d+)\)", error_str)
    error_code = int(match.group(1)) if match else None
    return {"error": error_str, "error_code": error_code}


# ---------------------------------------------------------------------------
# Round-trip against the independent oracle
# ---------------------------------------------------------------------------


def test_accept_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(2000):
        version = rng.randint(0, 0xFFFF)
        data = _build_accept_packet(version)
        assert _parse_accept_response(data) == _oracle_accept_result(version)


def test_refuse_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        choice = rng.randint(0, 3)
        if choice == 0:
            error_data = bytes(rng.randint(0x20, 0x7E) for _ in range(rng.randint(0, 40)))
        elif choice == 1:
            error_data = f"(ERR={rng.randint(0, 65535)})".encode("ascii")
        elif choice == 2:
            error_data = (
                f"some text (ERR={rng.randint(0, 65535)}) more".encode("ascii")
                + bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 5)))
            )
        else:
            error_data = b""
        reason = rng.randint(0, 0xFFFF)
        data = _build_refuse_packet(error_data, reason=reason)
        assert _parse_refuse_response(data) == _oracle_refuse_result(error_data)


def test_accept_roundtrip_ignores_trailing_bytes() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(500):
        version = rng.randint(0, 0xFFFF)
        trailing = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 30)))
        data = _build_accept_packet(version, trailing=trailing)
        assert _parse_accept_response(data) == _oracle_accept_result(version)


def test_refuse_roundtrip_ignores_trailing_bytes() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(500):
        error_data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 20)))
        trailing = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 30)))
        data = _build_refuse_packet(error_data, trailing=trailing)
        assert _parse_refuse_response(data) == _oracle_refuse_result(error_data)


# ---------------------------------------------------------------------------
# Known vectors
# ---------------------------------------------------------------------------


def test_accept_known_vector() -> None:
    data = _build_accept_packet(0x03EF)  # version 1007
    parsed = _parse_accept_response(data)
    assert parsed == {"version": "1007", "error": None}


def test_accept_version_zero() -> None:
    data = _build_accept_packet(0)
    parsed = _parse_accept_response(data)
    assert parsed == {"version": "0", "error": None}


def test_accept_max_version() -> None:
    data = _build_accept_packet(0xFFFF)
    parsed = _parse_accept_response(data)
    assert parsed == {"version": "65535", "error": None}


def test_refuse_known_vector_with_error_code() -> None:
    error_data = "(DESCRIPTION=(ERR=12514))".encode("utf-8")
    data = _build_refuse_packet(error_data)
    parsed = _parse_refuse_response(data)
    assert parsed == {"error": "(DESCRIPTION=(ERR=12514))", "error_code": 12514}


def test_refuse_known_vector_no_error_code() -> None:
    error_data = "Some error message".encode("utf-8")
    data = _build_refuse_packet(error_data)
    parsed = _parse_refuse_response(data)
    assert parsed == {"error": "Some error message", "error_code": None}


def test_refuse_zero_length_error() -> None:
    data = _build_refuse_packet(b"")
    parsed = _parse_refuse_response(data)
    assert parsed == {"error": "", "error_code": None}


def test_refuse_binary_error_data_decodes_with_replace() -> None:
    error_data = b"\xff\xfe\xfd"
    data = _build_refuse_packet(error_data)
    parsed = _parse_refuse_response(data)
    assert parsed == _oracle_refuse_result(error_data)
    assert isinstance(parsed["error"], str)
    assert parsed["error_code"] is None


def test_refuse_multiple_error_codes_first_only() -> None:
    error_data = "(ERR=12541)(ERR=12543)".encode("ascii")
    data = _build_refuse_packet(error_data)
    parsed = _parse_refuse_response(data)
    assert parsed == {"error": "(ERR=12541)(ERR=12543)", "error_code": 12541}


# ---------------------------------------------------------------------------
# Wrong packet type / too short / empty handling
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pkt_type", [0x01, 0x03, 0x04, 0x05, 0x10, 0xFF])
def test_accept_wrong_packet_type(pkt_type: int) -> None:
    data = _build_accept_packet(0x03EF, pkt_type=pkt_type)
    parsed = _parse_accept_response(data)
    assert parsed["version"] is None
    assert parsed["error"] == f"Expected Accept response (type 0x02), got type 0x{pkt_type:02x}"


@pytest.mark.parametrize("pkt_type", [0x01, 0x02, 0x03, 0x05, 0x10, 0xFF])
def test_refuse_wrong_packet_type(pkt_type: int) -> None:
    data = _build_refuse_packet(b"err", pkt_type=pkt_type)
    parsed = _parse_refuse_response(data)
    assert parsed["error_code"] is None
    assert parsed["error"] == f"Expected Refuse response (type 0x04), got type 0x{pkt_type:02x}"


def test_accept_empty_data() -> None:
    parsed = _parse_accept_response(b"")
    assert parsed["version"] is None
    assert parsed["error"] == "Response too short: 0 bytes"


def test_refuse_empty_data() -> None:
    parsed = _parse_refuse_response(b"")
    assert parsed["error_code"] is None
    assert parsed["error"] == "Response too short: 0 bytes"


def test_accept_header_only_no_payload() -> None:
    data = _tns_header(0x02, 8)
    parsed = _parse_accept_response(data)
    assert parsed["version"] is None
    assert parsed["error"] == "Accept payload too short to contain version"


def test_refuse_header_only_no_payload() -> None:
    data = _tns_header(0x04, 8)
    parsed = _parse_refuse_response(data)
    assert parsed["error_code"] is None
    assert parsed["error"] == "Refuse payload too short"


def test_accept_payload_one_byte() -> None:
    data = _tns_header(0x02, 9) + b"\x00"
    parsed = _parse_accept_response(data)
    assert parsed["version"] is None
    assert parsed["error"] == "Accept payload too short to contain version"


def test_refuse_payload_three_bytes() -> None:
    data = _tns_header(0x04, 11) + b"\x00\x00\x00"
    parsed = _parse_refuse_response(data)
    assert parsed["error_code"] is None
    assert parsed["error"] == "Refuse payload too short"


def test_refuse_data_length_mismatch() -> None:
    # Claims 99 data bytes but none follow.
    data = _tns_header(0x04, 10) + struct.pack("!HH", 0x0000, 99)
    parsed = _parse_refuse_response(data)
    assert parsed["error_code"] is None
    assert "does not match" in parsed["error"]


# ---------------------------------------------------------------------------
# Hostile input: the parser must only ever return a dict, never raise
# ---------------------------------------------------------------------------


def test_accept_hostile_random_bytes_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 10)
    for _ in range(4000):
        length = rng.randint(0, 120)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_accept_response(payload)
        assert isinstance(result, dict)
        assert set(result.keys()) == _ACCEPT_KEYS
        assert result["version"] is None or isinstance(result["version"], str)
        assert result["error"] is None or isinstance(result["error"], str)


def test_refuse_hostile_random_bytes_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 11)
    for _ in range(4000):
        length = rng.randint(0, 120)
        payload = bytes(rng.randint(0, 255) for _ in range(length))
        result = _parse_refuse_response(payload)
        assert isinstance(result, dict)
        assert set(result.keys()) == _REFUSE_KEYS
        assert result["error"] is None or isinstance(result["error"], str)
        assert result["error_code"] is None or isinstance(result["error_code"], int)


# ---------------------------------------------------------------------------
# Truncation sweep: every strict prefix must yield a valid dict (never raise)
# ---------------------------------------------------------------------------


def test_accept_truncation_sweep_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 12)
    for _ in range(300):
        version = rng.randint(0, 0xFFFF)
        data = _build_accept_packet(version)
        for end in range(len(data) + 1):
            result = _parse_accept_response(data[:end])
            assert isinstance(result, dict)
            assert set(result.keys()) == _ACCEPT_KEYS


def test_refuse_truncation_sweep_never_raises() -> None:
    rng = random.Random(_PROPERTY_SEED + 13)
    for _ in range(300):
        error_data = bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 20)))
        data = _build_refuse_packet(error_data)
        for end in range(len(data) + 1):
            result = _parse_refuse_response(data[:end])
            assert isinstance(result, dict)
            assert set(result.keys()) == _REFUSE_KEYS
