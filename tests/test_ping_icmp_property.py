"""Property tests locking the ``ping`` ICMP/ICMPv6 wire helpers.

``ethscan.ping`` builds and parses raw ICMP echo packets with five pure
functions: ``_checksum`` (the Internet one's-complement checksum),
``_build_icmp_echo_request`` / ``_build_icmpv6_echo_request`` (packet builders)
and ``_parse_icmp_reply`` / ``_parse_icmpv6_reply`` (packet parsers). The
existing ``test_ping*`` modules only exercise these with a handful of fixed
examples, and the ``*_hostile_sweep`` modules only touch the report
*formatters*. A regression in checksum folding, the ICMPv6 pseudo-header,
header-length handling, the ``1..65535`` identifier match, or the
never-raise contract on hostile input would still pass all of those.

These tests use an *independent* from-scratch oracle: the reference checksum,
packet builders and parsers below are re-derived directly from the documented
wire format (RFC 1071 / RFC 2460 / RFC 4443) and never call ``_checksum``,
``_build_*`` or ``_parse_*`` from ``ethscan``. Thousands of generated packets
are asserted to round-trip exactly, the builders are checked to emit a
verifiable (zero-sum) checksum, and a seeded fuzz proves arbitrary bytes never
raise and always agree with the oracle.
"""

from __future__ import annotations

import random
import socket
import struct

import pytest

from ethscan.ping import (
    ICMP_ECHO_REPLY,
    ICMP_ECHO_REQUEST,
    ICMPV6_ECHO_REPLY,
    ICMPV6_ECHO_REQUEST,
    ICMPV6_NEXT_HEADER,
    _build_icmp_echo_request,
    _build_icmpv6_echo_request,
    _checksum,
    _parse_icmp_reply,
    _parse_icmpv6_reply,
)

_PROPERTY_SEED = 20261201


# ---------------------------------------------------------------------------
# Independent reference oracle (no ethscan logic involved)
# ---------------------------------------------------------------------------


def _ref_checksum(data: bytes) -> int:
    """Reference Internet checksum (RFC 1071) computed from scratch."""
    if len(data) % 2:
        data = data + b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def _ref_build_icmp_echo_request(identifier: int, sequence: int, payload: bytes) -> bytes:
    header = struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, 0, identifier, sequence)
    checksum = _ref_checksum(header + payload)
    header = struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, checksum, identifier, sequence)
    return header + payload


def _ref_icmpv6_pseudo(src_ip: str, dst_ip: str, message: bytes) -> bytes:
    return (
        socket.inet_pton(socket.AF_INET6, src_ip)
        + socket.inet_pton(socket.AF_INET6, dst_ip)
        + struct.pack("!I", len(message))
        + b"\x00\x00\x00"
        + struct.pack("!B", ICMPV6_NEXT_HEADER)
    )


def _ref_build_icmpv6_echo_request(
    identifier: int,
    sequence: int,
    payload: bytes,
    src_ip: str,
    dst_ip: str,
) -> bytes:
    message = struct.pack("!BBHHH", ICMPV6_ECHO_REQUEST, 0, 0, identifier, sequence) + payload
    checksum = _ref_checksum(_ref_icmpv6_pseudo(src_ip, dst_ip, message) + message)
    return struct.pack("!BBHHH", ICMPV6_ECHO_REQUEST, 0, checksum, identifier, sequence) + payload


def _ref_parse_icmp_reply(data: bytes, expected_id: int) -> dict[str, object]:
    if len(data) < 20:
        return {"error": "packet too short for IP header"}
    if (data[0] >> 4) & 0x0F != 4:
        return {"error": "not IPv4"}
    ip_header_len = (data[0] & 0x0F) * 4
    if ip_header_len < 20 or len(data) < ip_header_len:
        return {"error": "IP header truncated"}
    protocol = data[9]
    src_ip = socket.inet_ntoa(data[12:16])
    if len(data) < ip_header_len + 8:
        return {"error": "ICMP header truncated"}
    off = ip_header_len
    icmp_type = data[off]
    icmp_code = data[off + 1]
    icmp_identifier = (data[off + 4] << 8) | data[off + 5]
    icmp_sequence = (data[off + 6] << 8) | data[off + 7]
    if icmp_type != ICMP_ECHO_REPLY or icmp_code != 0:
        return {"error": f"not echo reply: type={icmp_type}, code={icmp_code}"}
    if icmp_identifier != expected_id:
        return {"error": f"identifier mismatch: expected {expected_id}, got {icmp_identifier}"}
    return {
        "type": icmp_type,
        "code": icmp_code,
        "identifier": icmp_identifier,
        "sequence": icmp_sequence,
        "payload": data[off + 8:],
        "src_ip": src_ip,
        "protocol": protocol,
        "error": None,
    }


def _ref_parse_icmpv6_reply(data: bytes, expected_id: int) -> dict[str, object]:
    if len(data) < 8:
        return {"error": "ICMPv6 header truncated"}
    icmp_type = data[0]
    icmp_code = data[1]
    checksum = (data[2] << 8) | data[3]
    icmp_identifier = (data[4] << 8) | data[5]
    icmp_sequence = (data[6] << 8) | data[7]
    if icmp_type != ICMPV6_ECHO_REPLY or icmp_code != 0:
        return {"error": f"not echo reply: type={icmp_type}, code={icmp_code}"}
    if icmp_identifier != expected_id:
        return {"error": f"identifier mismatch: expected {expected_id}, got {icmp_identifier}"}
    return {
        "type": icmp_type,
        "code": icmp_code,
        "checksum": checksum,
        "identifier": icmp_identifier,
        "sequence": icmp_sequence,
        "payload": data[8:],
        "error": None,
    }


# ---------------------------------------------------------------------------
# Generators
# ---------------------------------------------------------------------------


def _random_bytes(rng: random.Random, max_len: int) -> bytes:
    return bytes(rng.randrange(256) for _ in range(rng.randrange(max_len + 1)))


def _random_ipv6(rng: random.Random) -> str:
    return socket.inet_ntop(socket.AF_INET6, bytes(rng.randrange(256) for _ in range(16)))


def _make_ipv4_header(ihl: int, protocol: int, src_ip: str) -> bytes:
    header = bytearray(ihl * 4)
    header[0] = (4 << 4) | ihl
    header[9] = protocol
    header[12:16] = socket.inet_aton(src_ip)
    return bytes(header)


def _make_icmp_reply_packet(identifier: int, sequence: int, src_ip: str, payload: bytes) -> bytes:
    icmp = struct.pack("!BBHHH", ICMP_ECHO_REPLY, 0, 0, identifier, sequence) + payload
    icmp = struct.pack("!BBHHH", ICMP_ECHO_REPLY, 0, _ref_checksum(icmp), identifier, sequence) + payload
    return _make_ipv4_header(5, socket.IPPROTO_ICMP, src_ip) + icmp


# ---------------------------------------------------------------------------
# Checksum
# ---------------------------------------------------------------------------


def test_checksum_matches_reference_over_random_bytes() -> None:
    rng = random.Random(_PROPERTY_SEED)
    for _ in range(4000):
        data = _random_bytes(rng, 64)
        result = _checksum(data)
        assert result == _ref_checksum(data)
        assert 0 <= result <= 0xFFFF


@pytest.mark.parametrize("data", [b"", b"a", b"ab", b"abc", b"hello", b"\xff" * 7])
def test_checksum_known_vectors(data: bytes) -> None:
    assert _checksum(data) == _ref_checksum(data)


def test_checksum_of_data_with_embedded_checksum_is_zero() -> None:
    rng = random.Random(_PROPERTY_SEED + 1)
    for _ in range(2000):
        length = rng.randrange(0, 40)
        data = bytes(rng.randrange(256) for _ in range(length))
        checksum = _ref_checksum(data)
        framed = data + struct.pack("!H", checksum)
        if len(data) % 2:
            # Odd-length payloads are zero-padded before summing, so the
            # embedded-checksum invariant is asserted on the padded form.
            framed = data + b"\x00" + struct.pack("!H", checksum)
        assert _ref_checksum(framed) == 0


# ---------------------------------------------------------------------------
# ICMPv4 request builder
# ---------------------------------------------------------------------------


def test_build_icmp_echo_request_matches_reference() -> None:
    rng = random.Random(_PROPERTY_SEED + 2)
    for _ in range(3000):
        identifier = rng.randrange(0x10000)
        sequence = rng.randrange(0x10000)
        payload = _random_bytes(rng, 48)
        packet = _build_icmp_echo_request(identifier, sequence, payload)
        assert packet == _ref_build_icmp_echo_request(identifier, sequence, payload)
        assert packet[0] == ICMP_ECHO_REQUEST
        assert packet[1] == 0
        assert (packet[4] << 8 | packet[5]) == identifier
        assert (packet[6] << 8 | packet[7]) == sequence
        assert packet[8:] == payload
        # A correct checksum makes the whole packet sum to zero.
        assert _ref_checksum(packet) == 0


def test_build_icmp_echo_request_default_payload() -> None:
    packet = _build_icmp_echo_request(7, 9)
    assert len(packet) == 8
    assert packet == _ref_build_icmp_echo_request(7, 9, b"")
    assert _ref_checksum(packet) == 0


# ---------------------------------------------------------------------------
# ICMPv6 request builder
# ---------------------------------------------------------------------------


def test_build_icmpv6_echo_request_matches_reference() -> None:
    rng = random.Random(_PROPERTY_SEED + 3)
    for _ in range(3000):
        identifier = rng.randrange(0x10000)
        sequence = rng.randrange(0x10000)
        payload = _random_bytes(rng, 48)
        src_ip = _random_ipv6(rng)
        dst_ip = _random_ipv6(rng)
        packet = _build_icmpv6_echo_request(identifier, sequence, payload, src_ip, dst_ip)
        assert packet == _ref_build_icmpv6_echo_request(identifier, sequence, payload, src_ip, dst_ip)
        assert packet[0] == ICMPV6_ECHO_REQUEST
        assert packet[1] == 0
        assert (packet[4] << 8 | packet[5]) == identifier
        assert (packet[6] << 8 | packet[7]) == sequence
        assert packet[8:] == payload
        message = packet
        assert _ref_checksum(_ref_icmpv6_pseudo(src_ip, dst_ip, message) + message) == 0


def test_build_icmpv6_echo_request_default_addresses() -> None:
    packet = _build_icmpv6_echo_request(11, 22, b"xyz")
    assert packet == _ref_build_icmpv6_echo_request(11, 22, b"xyz", "::", "::1")
    assert len(packet) == 8 + 3


# ---------------------------------------------------------------------------
# ICMPv4 reply parser
# ---------------------------------------------------------------------------


def test_parse_icmp_reply_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 4)
    for _ in range(3000):
        identifier = rng.randrange(0x10000)
        sequence = rng.randrange(0x10000)
        payload = _random_bytes(rng, 40)
        src_ip = socket.inet_ntoa(bytes(rng.randrange(256) for _ in range(4)))
        packet = _make_icmp_reply_packet(identifier, sequence, src_ip, payload)
        result = _parse_icmp_reply(packet, identifier)
        assert result == _ref_parse_icmp_reply(packet, identifier)
        assert result is not None
        assert result["error"] is None
        assert result["identifier"] == identifier
        assert result["sequence"] == sequence
        assert result["payload"] == payload
        assert result["src_ip"] == src_ip


def test_parse_icmp_reply_identifier_mismatch_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 5)
    for _ in range(1000):
        identifier = rng.randrange(0x10000)
        other = rng.randrange(0x10000)
        if other == identifier:
            other = (other + 1) & 0xFFFF
        packet = _make_icmp_reply_packet(identifier, 1, "10.0.0.1", b"")
        result = _parse_icmp_reply(packet, other)
        assert result == _ref_parse_icmp_reply(packet, other)
        assert result is not None
        assert result["error"] == f"identifier mismatch: expected {other}, got {identifier}"


def test_parse_icmp_reply_error_branches_match_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 6)
    cases: list[bytes] = [
        b"",
        b"\x00" * 19,
        b"\x00" * 20,  # version 0 -> not IPv4
        b"\x40" + b"\x00" * 19,  # version 4, ihl 0 -> IP header truncated
        b"\x45" + b"\x00" * 18,  # ihl 5 but only 19 bytes -> truncated
        _make_ipv4_header(5, socket.IPPROTO_ICMP, "1.1.1.1") + b"\x00" * 4,  # ICMP truncated
    ]
    wrong_type = _make_ipv4_header(5, socket.IPPROTO_ICMP, "1.1.1.1") + struct.pack(
        "!BBHHH", ICMP_ECHO_REQUEST, 0, 0, 1, 1
    )
    cases.append(wrong_type)
    for _ in range(2000):
        cases.append(_random_bytes(rng, 60))
    for data in cases:
        expected_id = rng.randrange(0x10000)
        result = _parse_icmp_reply(data, expected_id)
        assert result == _ref_parse_icmp_reply(data, expected_id)


# ---------------------------------------------------------------------------
# ICMPv6 reply parser
# ---------------------------------------------------------------------------


def test_parse_icmpv6_reply_roundtrip_matches_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 7)
    for _ in range(3000):
        identifier = rng.randrange(0x10000)
        sequence = rng.randrange(0x10000)
        payload = _random_bytes(rng, 40)
        message = struct.pack("!BBHHH", ICMPV6_ECHO_REPLY, 0, 0, identifier, sequence) + payload
        packet = struct.pack(
            "!BBHHH", ICMPV6_ECHO_REPLY, 0, _ref_checksum(message), identifier, sequence
        ) + payload
        result = _parse_icmpv6_reply(packet, identifier)
        assert result == _ref_parse_icmpv6_reply(packet, identifier)
        assert result is not None
        assert result["error"] is None
        assert result["identifier"] == identifier
        assert result["sequence"] == sequence
        assert result["payload"] == payload


def test_parse_icmpv6_reply_error_branches_match_oracle() -> None:
    rng = random.Random(_PROPERTY_SEED + 8)
    cases: list[bytes] = [
        b"",
        b"\x00" * 7,  # truncated
        struct.pack("!BBHHH", ICMPV6_ECHO_REQUEST, 0, 0, 1, 1),  # wrong type
        struct.pack("!BBHHH", ICMPV6_ECHO_REPLY, 1, 0, 1, 1),  # wrong code
    ]
    for _ in range(2000):
        cases.append(_random_bytes(rng, 60))
    for data in cases:
        expected_id = rng.randrange(0x10000)
        result = _parse_icmpv6_reply(data, expected_id)
        assert result == _ref_parse_icmpv6_reply(data, expected_id)


# ---------------------------------------------------------------------------
# Never-raise fuzz + cross round-trip
# ---------------------------------------------------------------------------


def test_parsers_never_raise_on_hostile_input() -> None:
    rng = random.Random(_PROPERTY_SEED + 9)
    for _ in range(4000):
        data = _random_bytes(rng, 80)
        expected_id = rng.randrange(0x10000)
        v4 = _parse_icmp_reply(data, expected_id)
        v6 = _parse_icmpv6_reply(data, expected_id)
        assert v4 == _ref_parse_icmp_reply(data, expected_id)
        assert v6 == _ref_parse_icmpv6_reply(data, expected_id)


def test_request_builder_output_parses_as_not_echo_reply() -> None:
    rng = random.Random(_PROPERTY_SEED + 10)
    for _ in range(1000):
        identifier = rng.randrange(0x10000)
        sequence = rng.randrange(0x10000)
        payload = _random_bytes(rng, 24)
        request = _build_icmp_echo_request(identifier, sequence, payload)
        packet = _make_ipv4_header(5, socket.IPPROTO_ICMP, "2.2.2.2") + request
        result = _parse_icmp_reply(packet, identifier)
        assert result is not None
        assert result["error"] == f"not echo reply: type={ICMP_ECHO_REQUEST}, code=0"

        request6 = _build_icmpv6_echo_request(identifier, sequence, payload, "::1", "::1")
        result6 = _parse_icmpv6_reply(request6, identifier)
        assert result6 is not None
        assert result6["error"] == f"not echo reply: type={ICMPV6_ECHO_REQUEST}, code=0"