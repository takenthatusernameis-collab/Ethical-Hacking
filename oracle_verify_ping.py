#!/usr/bin/env python3
"""Independent oracle verification for ethscan.ping pure ICMP helpers.

This script verifies the pure wire-format helpers in ethscan.ping against
stdlib-only oracles (struct, socket, random) over a hostile input matrix.

Functions verified:
- _checksum
- _build_icmp_echo_request
- _parse_icmp_reply
- _build_icmpv6_echo_request
- _parse_icmpv6_reply

Network paths (probe_icmp, run_ping, _resolve_host, _try_create_raw_socket)
are intentionally out of scope: they require sockets and/or raw privileges.
The oracle covers only the pure packet construction/parsing/checksum layer.

The script runs silently on success, prints mismatches on failure, and exits
with a non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import socket
import struct
import sys
from typing import Any, cast

from ethscan.ping import (
    ICMP_ECHO_REQUEST,
    ICMP_ECHO_REPLY,
    ICMPV6_ECHO_REQUEST,
    ICMPV6_ECHO_REPLY,
    ICMPV6_NEXT_HEADER,
    _build_icmp_echo_request,
    _build_icmpv6_echo_request,
    _checksum,
    _parse_icmp_reply,
    _parse_icmpv6_reply,
)

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct, socket)
# ──────────────────────────────────────────────────────────────────────────────


def oracle_checksum(data: bytes) -> int:
    """Oracle for _checksum: standard RFC 1071 one's complement sum.

    Fully folds the 16-bit sum (unlike the implementation's two-fold shortcut,
    which is equivalent for the low 16 bits but is verified independently here).
    """
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def oracle_build_icmp_echo_request(
    identifier: int,
    sequence: int,
    payload: bytes = b"",
) -> bytes:
    """Oracle for _build_icmp_echo_request using struct + oracle_checksum."""
    header = struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, 0, identifier, sequence)
    checksum = oracle_checksum(header + payload)
    return struct.pack("!BBHHH", ICMP_ECHO_REQUEST, 0, checksum, identifier, sequence) + payload


def oracle_parse_icmp_reply(
    data: bytes,
    expected_id: int,
) -> tuple[str, dict[str, Any] | None]:
    """Oracle for _parse_icmp_reply.

    Returns (kind, fields) where kind is one of "ok", "short", "not_ipv4",
    "ip_truncated", "icmp_truncated", "not_echo", "id_mismatch". On "ok",
    fields is the canonical parsed dict.
    """
    if len(data) < 20:
        return "short", None

    version = (data[0] >> 4) & 0x0F
    if version != 4:
        return "not_ipv4", None

    ihl = data[0] & 0x0F
    ip_header_len = ihl * 4
    if ip_header_len < 20 or len(data) < ip_header_len:
        return "ip_truncated", None

    if len(data) < ip_header_len + 8:
        return "icmp_truncated", None

    offset = ip_header_len
    icmp_type = data[offset]
    icmp_code = data[offset + 1]
    identifier, sequence = struct.unpack("!HH", data[offset + 4:offset + 8])

    if icmp_type != ICMP_ECHO_REPLY or icmp_code != 0:
        return "not_echo", None

    if identifier != expected_id:
        return "id_mismatch", None

    return "ok", {
        "type": icmp_type,
        "code": icmp_code,
        "identifier": identifier,
        "sequence": sequence,
        "payload": data[offset + 8:],
        "src_ip": socket.inet_ntoa(data[12:16]),
        "protocol": data[9],
        "error": None,
    }


def oracle_build_icmpv6_echo_request(
    identifier: int,
    sequence: int,
    payload: bytes = b"",
    src_ip: str = "::",
    dst_ip: str = "::1",
) -> bytes:
    """Oracle for _build_icmpv6_echo_request using struct + oracle_checksum."""
    message = struct.pack("!BBHHH", ICMPV6_ECHO_REQUEST, 0, 0, identifier, sequence) + payload
    pseudo = (
        socket.inet_pton(socket.AF_INET6, src_ip)
        + socket.inet_pton(socket.AF_INET6, dst_ip)
        + struct.pack("!I", len(message))
        + b"\x00\x00\x00"
        + struct.pack("!B", ICMPV6_NEXT_HEADER)
    )
    checksum = oracle_checksum(pseudo + message)
    return struct.pack("!BBHHH", ICMPV6_ECHO_REQUEST, 0, checksum, identifier, sequence) + payload


def oracle_parse_icmpv6_reply(
    data: bytes,
    expected_id: int,
) -> tuple[str, dict[str, Any] | None]:
    """Oracle for _parse_icmpv6_reply.

    Returns (kind, fields) where kind is one of "ok", "short", "not_echo",
    "id_mismatch". The checksum is read but not validated (the module does not
    validate it without the IPv6 pseudo-header).
    """
    if len(data) < 8:
        return "short", None

    icmp_type = data[0]
    icmp_code = data[1]
    identifier, sequence = struct.unpack("!HH", data[4:8])

    if icmp_type != ICMPV6_ECHO_REPLY or icmp_code != 0:
        return "not_echo", None

    if identifier != expected_id:
        return "id_mismatch", None

    return "ok", {
        "type": icmp_type,
        "code": icmp_code,
        "checksum": struct.unpack("!H", data[2:4])[0],
        "identifier": identifier,
        "sequence": sequence,
        "payload": data[8:],
        "error": None,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Input matrices
# ──────────────────────────────────────────────────────────────────────────────


def build_v4_packet(
    *,
    src_ip: str = "10.0.0.1",
    dst_ip: str = "10.0.0.2",
    icmp_type: int = ICMP_ECHO_REPLY,
    icmp_code: int = 0,
    identifier: int = 12345,
    sequence: int = 1,
    payload: bytes = b"",
    ihl: int = 5,
    protocol: int = socket.IPPROTO_ICMP,
    total_length: int | None = None,
) -> bytes:
    """Build a synthetic IPv4 packet containing an ICMP message.

    The IP header checksum is left as zero because _parse_icmp_reply does not
    validate it; the oracle mirrors that behavior.
    """
    ip_header_len = ihl * 4
    options = b"\x00" * (ip_header_len - 20) if ip_header_len > 20 else b""
    if total_length is None:
        total_length = ip_header_len + 8 + len(payload)

    ip_header = struct.pack(
        "!BBHHHBBH4s4s",
        (4 << 4) | ihl,
        0,
        total_length,
        0,
        0,
        64,
        protocol,
        0,
        socket.inet_aton(src_ip),
        socket.inet_aton(dst_ip),
    ) + options

    icmp_message = struct.pack(
        "!BBHHH", icmp_type, icmp_code, 0, identifier, sequence
    ) + payload
    icmp_checksum = oracle_checksum(icmp_message)
    icmp_header = struct.pack(
        "!BBHHH", icmp_type, icmp_code, icmp_checksum, identifier, sequence
    ) + payload
    return ip_header + icmp_header


def generate_checksum_cases() -> list[bytes]:
    """Hostile/exhaustive inputs for _checksum."""
    cases: list[bytes] = [
        b"",
        b"a",
        b"abc",
        b"hello",
        b"\x00" * 1000,
        b"\xff" * 1000,
        b"\xff" * 100000,
        b"\x55" * 300000,
        b"\x00\xff" * 500,
        bytes(range(256)) * 4,
    ]

    # Exhaustive 16-bit word sums (two words) and sampled larger sums.
    for total in range(0x20000):
        cases.append(struct.pack("!HH", total >> 16, total & 0xFFFF))
    for total in range(0, 0x1000000, 0x10001):
        cases.append(
            struct.pack(
                "!HHHH",
                (total >> 48) & 0xFFFF,
                (total >> 32) & 0xFFFF,
                (total >> 16) & 0xFFFF,
                total & 0xFFFF,
            )
        )

    rng = random.Random(20261218)
    for length in list(range(0, 512)) + [1024, 4096, 65535, 65536, 65537, 100000, 200000]:
        for _ in range(4 if length < 512 else 2):
            cases.append(rng.randbytes(length))
    return cases


def generate_build_v4_cases() -> list[tuple[int, int, bytes]]:
    """(identifier, sequence, payload) cases for the IPv4 request builder."""
    cases = [
        (0, 0, b""),
        (0, 1, b""),
        (1, 0, b""),
        (12345, 1, b"test"),
        (12345, 1, b"a"),
        (12345, 1, b"abcdefghij"),
        (0xFFFF, 0xFFFF, b""),
        (0xFFFF, 0, b"\x00\xff" * 8),
        (0, 0xFFFF, b"\xff" * 3),
        (0x1234, 0x5678, bytes(range(256))),
        (0xABCD, 0xEF01, b"\x00\x01\xff\xff\x00\x00"),
    ]
    rng = random.Random(20261218)
    for _ in range(200):
        cases.append(
            (
                rng.randrange(0x10000),
                rng.randrange(0x10000),
                rng.randbytes(rng.randrange(0, 128)),
            )
        )
    return cases


def generate_parse_v4_cases() -> list[tuple[bytes, int]]:
    """(packet, expected_id) cases for the IPv4 reply parser."""
    cases: list[tuple[bytes, int]] = []

    # Valid packets: varied addresses, protocols, header lengths, payloads.
    for ihl in range(5, 10):
        for src, dst in (
            ("10.0.0.1", "10.0.0.2"),
            ("192.168.1.1", "192.168.1.254"),
            ("127.0.0.1", "127.0.0.1"),
            ("0.0.0.0", "255.255.255.255"),
            ("203.0.113.7", "198.51.100.23"),
        ):
            for identifier, sequence in (
                (0, 0),
                (12345, 1),
                (0xFFFF, 0xFFFF),
                (0xABCD, 0x1234),
            ):
                for payload in (b"", b"x", b"test", bytes(range(64)), b"\x00\xff" * 20):
                    cases.append(
                        (
                            build_v4_packet(
                                src_ip=src,
                                dst_ip=dst,
                                identifier=identifier,
                                sequence=sequence,
                                payload=payload,
                                ihl=ihl,
                            ),
                            identifier,
                        )
                    )

    # Valid packets with a deliberately wrong IP checksum and total_length
    # (the parser does not validate either).
    cases.append(
        (
            build_v4_packet(identifier=777, sequence=9, payload=b"opts", ihl=6, total_length=0),
            777,
        )
    )

    # Invalid variants of a valid packet.
    valid = build_v4_packet(identifier=4242, sequence=7, payload=b"body")
    for length in range(0, len(valid)):
        cases.append((valid[:length], 4242))

    not_ipv4 = bytearray(valid)
    not_ipv4[0] = 0x60 | (not_ipv4[0] & 0x0F)
    cases.append((bytes(not_ipv4), 4242))

    for bad_ihl in range(0, 5):
        truncated = bytearray(valid)
        truncated[0] = 0x40 | bad_ihl
        cases.append((bytes(truncated), 4242))

    for bad_type in (3, 11, 128, 255):
        wrong_type = bytearray(valid)
        wrong_type[20] = bad_type
        cases.append((bytes(wrong_type), 4242))

    for bad_code in (1, 2, 255):
        wrong_code = bytearray(valid)
        wrong_code[21] = bad_code
        cases.append((bytes(wrong_code), 4242))

    wrong_id = bytearray(valid)
    wrong_id[24:26] = struct.pack("!H", 4243)
    cases.append((bytes(wrong_id), 4242))

    # ICMP header truncated (keep the full IP header, cut into the ICMP body).
    cases.append((valid[:20 + 7], 4242))
    cases.append((valid[:20 + 8], 4242))
    cases.append((valid[:20 + 8 + 3], 4242))

    # Random bytes.
    rng = random.Random(20261218)
    for _ in range(1500):
        cases.append((rng.randbytes(rng.randrange(0, 160)), rng.randrange(0x10000)))

    # Structured near-valid packets with random truncation/field corruption.
    for _ in range(800):
        packet = bytearray(
            build_v4_packet(
                src_ip=rng.choice(
                    ("10.0.0.1", "192.168.0.1", "127.0.0.1", "8.8.8.8")
                ),
                identifier=rng.randrange(0x10000),
                sequence=rng.randrange(0x10000),
                payload=rng.randbytes(rng.randrange(0, 40)),
                ihl=rng.randrange(5, 10),
            )
        )
        operation = rng.randrange(4)
        if operation == 0 and packet:
            del packet[rng.randrange(len(packet)):]
        elif operation == 1 and packet:
            packet[rng.randrange(len(packet))] ^= 1 << rng.randrange(8)
        elif operation == 2:
            packet[0] = rng.randrange(256)
        elif len(packet) >= 28:
            packet[rng.randrange(20, 28)] = rng.randrange(256)
        cases.append((bytes(packet), rng.randrange(0x10000)))

    return cases


def generate_build_v6_cases() -> list[tuple[int, int, bytes, str, str]]:
    """(identifier, sequence, payload, src_ip, dst_ip) for the v6 builder."""
    cases = [
        (0, 0, b"", "::", "::1"),
        (12345, 1, b"test", "2001:db8::1", "2001:db8::2"),
        (12345, 1, b"", "2001:db8::1", "2001:db8::2"),
        (0xFFFF, 0xFFFF, b"\x00\xff" * 16, "fe80::1", "ff02::1"),
        (0, 0xFFFF, b"\xff" * 3, "::1", "::"),
        (0x1234, 0x5678, bytes(range(256)), "2001:db8::1", "2001:db8::2"),
        (0xABCD, 0xEF01, b"\x00\x01\xff\xff\x00\x00", "::1", "::2"),
    ]
    rng = random.Random(20261218)
    addresses = (
        "::",
        "::1",
        "2001:db8::1",
        "2001:db8::2",
        "fe80::1",
        "ff02::1",
        "ffff::1",
        "2001:db8:0:0:0:0:0:1",
    )
    for _ in range(200):
        cases.append(
            (
                rng.randrange(0x10000),
                rng.randrange(0x10000),
                rng.randbytes(rng.randrange(0, 128)),
                rng.choice(addresses),
                rng.choice(addresses),
            )
        )
    return cases


def generate_parse_v6_cases() -> list[tuple[bytes, int]]:
    """(packet, expected_id) cases for the IPv6 reply parser."""
    cases: list[tuple[bytes, int]] = []

    def v6_message(
        *,
        icmp_type: int = ICMPV6_ECHO_REPLY,
        icmp_code: int = 0,
        checksum: int = 0,
        identifier: int = 12345,
        sequence: int = 1,
        payload: bytes = b"",
    ) -> bytes:
        message = struct.pack(
            "!BBHHH", icmp_type, icmp_code, checksum, identifier, sequence
        ) + payload
        pseudo = (
            socket.inet_pton(socket.AF_INET6, "2001:db8::1")
            + socket.inet_pton(socket.AF_INET6, "2001:db8::2")
            + struct.pack("!I", len(message))
            + b"\x00\x00\x00"
            + struct.pack("!B", ICMPV6_NEXT_HEADER)
        )
        if checksum == 0:
            checksum = oracle_checksum(pseudo + message)
            message = struct.pack(
                "!BBHHH", icmp_type, icmp_code, checksum, identifier, sequence
            ) + payload
        return message

    # Valid packets, including deliberately wrong checksums (not validated).
    for identifier, sequence in (
        (0, 0),
        (12345, 1),
        (0xFFFF, 0xFFFF),
        (0xABCD, 0x1234),
    ):
        for payload in (b"", b"x", b"test", bytes(range(64)), b"\x00\xff" * 20):
            cases.append((v6_message(identifier=identifier, sequence=sequence, payload=payload), identifier))
    cases.append((v6_message(identifier=5, sequence=6, checksum=0x1234, payload=b"badcs"), 5))

    # Invalid variants of a valid packet.
    valid = v6_message(identifier=4242, sequence=7, payload=b"body")
    for length in range(0, len(valid)):
        cases.append((valid[:length], 4242))

    for bad_type in (ICMPV6_ECHO_REQUEST, 130, 255):
        wrong_type = bytearray(valid)
        wrong_type[0] = bad_type
        cases.append((bytes(wrong_type), 4242))

    for bad_code in (1, 2, 255):
        wrong_code = bytearray(valid)
        wrong_code[1] = bad_code
        cases.append((bytes(wrong_code), 4242))

    wrong_id = bytearray(valid)
    wrong_id[4:6] = struct.pack("!H", 4243)
    cases.append((bytes(wrong_id), 4242))

    # Random bytes.
    rng = random.Random(20261218)
    for _ in range(1200):
        cases.append((rng.randbytes(rng.randrange(0, 96)), rng.randrange(0x10000)))

    # Structured near-valid packets with random truncation/field corruption.
    for _ in range(700):
        packet = bytearray(
            v6_message(
                identifier=rng.randrange(0x10000),
                sequence=rng.randrange(0x10000),
                payload=rng.randbytes(rng.randrange(0, 40)),
            )
        )
        operation = rng.randrange(4)
        if operation == 0 and packet:
            del packet[rng.randrange(len(packet)):]
        elif operation == 1 and packet:
            packet[rng.randrange(len(packet))] ^= 1 << rng.randrange(8)
        elif operation == 2:
            packet[0] = rng.randrange(256)
        elif len(packet) >= 8:
            packet[rng.randrange(4, 8)] = rng.randrange(256)
        cases.append((bytes(packet), rng.randrange(0x10000)))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification
# ──────────────────────────────────────────────────────────────────────────────


def _classify_v4_error(result: dict[str, Any]) -> str:
    error = result.get("error")
    if error is None:
        return "ok"
    if error == "packet too short for IP header":
        return "short"
    if error == "not IPv4":
        return "not_ipv4"
    if error == "IP header truncated":
        return "ip_truncated"
    if error == "ICMP header truncated":
        return "icmp_truncated"
    if isinstance(error, str) and error.startswith("not echo reply:"):
        return "not_echo"
    if isinstance(error, str) and error.startswith("identifier mismatch:"):
        return "id_mismatch"
    return "unknown"


def _classify_v6_error(result: dict[str, Any]) -> str:
    error = result.get("error")
    if error is None:
        return "ok"
    if error == "ICMPv6 header truncated":
        return "short"
    if isinstance(error, str) and error.startswith("not echo reply:"):
        return "not_echo"
    if isinstance(error, str) and error.startswith("identifier mismatch:"):
        return "id_mismatch"
    return "unknown"


def verify_checksum() -> list[tuple[str, str, str]]:
    """Verify _checksum against the fully-folded RFC 1071 oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for i, data in enumerate(generate_checksum_cases()):
        our_result = _checksum(data)
        oracle_result = oracle_checksum(data)
        if our_result != oracle_result:
            mismatches.append((f"case_{i}_len{len(data)}", hex(our_result), hex(oracle_result)))
    return mismatches


def verify_build_icmp_echo_request() -> list[tuple[str, str, str]]:
    """Verify _build_icmp_echo_request against the independent builder."""
    mismatches: list[tuple[str, str, str]] = []
    for identifier, sequence, payload in generate_build_v4_cases():
        desc = f"id={identifier}, seq={sequence}, payload_len={len(payload)}"
        our_result = _build_icmp_echo_request(identifier, sequence, payload)
        oracle_result = oracle_build_icmp_echo_request(identifier, sequence, payload)
        if our_result != oracle_result:
            mismatches.append((desc, our_result.hex(), oracle_result.hex()))
            continue
        # Independently validate the checksum field.
        header = struct.unpack("!BBHHH", our_result[:8])
        # Recompute over the message with the checksum field zeroed.
        zeroed = struct.pack("!BBHHH", header[0], header[1], 0, header[3], header[4]) + payload
        if oracle_checksum(zeroed) != header[2]:
            mismatches.append((desc + " [checksum]", hex(header[2]), hex(oracle_checksum(zeroed))))
    return mismatches


def verify_parse_icmp_reply() -> list[tuple[str, str, str]]:
    """Verify _parse_icmp_reply against the independent parser."""
    mismatches: list[tuple[str, str, str]] = []
    for i, (data, expected_id) in enumerate(generate_parse_v4_cases()):
        desc = f"case_{i}_len{len(data)}_id{expected_id}"
        try:
            our_result = _parse_icmp_reply(data, expected_id)
        except Exception as e:  # noqa: BLE001
            mismatches.append((desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_kind, oracle_fields = oracle_parse_icmp_reply(data, expected_id)

        if oracle_kind == "ok":
            if not isinstance(our_result, dict) or our_result.get("error") is not None:
                mismatches.append((desc, str(our_result), "ok"))
            elif our_result != oracle_fields:
                mismatches.append((desc, str(our_result), str(oracle_fields)))
        else:
            if not isinstance(our_result, dict) or our_result.get("error") is None:
                mismatches.append((desc, "valid result", oracle_kind))
            else:
                our_kind = _classify_v4_error(cast(dict[str, Any], our_result))
                if our_kind != oracle_kind:
                    mismatches.append((desc, our_kind, oracle_kind))
    return mismatches


def verify_build_icmpv6_echo_request() -> list[tuple[str, str, str]]:
    """Verify _build_icmpv6_echo_request against the independent builder."""
    mismatches: list[tuple[str, str, str]] = []
    for identifier, sequence, payload, src_ip, dst_ip in generate_build_v6_cases():
        desc = (
            f"id={identifier}, seq={sequence}, payload_len={len(payload)}, "
            f"src={src_ip}, dst={dst_ip}"
        )
        our_result = _build_icmpv6_echo_request(
            identifier, sequence, payload, src_ip, dst_ip
        )
        oracle_result = oracle_build_icmpv6_echo_request(
            identifier, sequence, payload, src_ip, dst_ip
        )
        if our_result != oracle_result:
            mismatches.append((desc, our_result.hex(), oracle_result.hex()))
            continue

        # Independently validate the v6 checksum over the pseudo-header.
        message = struct.pack("!BBHHH", ICMPV6_ECHO_REQUEST, 0, 0, identifier, sequence) + payload
        pseudo = (
            socket.inet_pton(socket.AF_INET6, src_ip)
            + socket.inet_pton(socket.AF_INET6, dst_ip)
            + struct.pack("!I", len(message))
            + b"\x00\x00\x00"
            + struct.pack("!B", ICMPV6_NEXT_HEADER)
        )
        if oracle_checksum(pseudo + our_result) != 0:
            mismatches.append((desc + " [checksum]", "nonzero", "0"))
    return mismatches


def verify_parse_icmpv6_reply() -> list[tuple[str, str, str]]:
    """Verify _parse_icmpv6_reply against the independent parser."""
    mismatches: list[tuple[str, str, str]] = []
    for i, (data, expected_id) in enumerate(generate_parse_v6_cases()):
        desc = f"case_{i}_len{len(data)}_id{expected_id}"
        try:
            our_result = _parse_icmpv6_reply(data, expected_id)
        except Exception as e:  # noqa: BLE001
            mismatches.append((desc, f"EXCEPTION: {type(e).__name__}: {e}", "ORACLE_N/A"))
            continue

        oracle_kind, oracle_fields = oracle_parse_icmpv6_reply(data, expected_id)

        if oracle_kind == "ok":
            if not isinstance(our_result, dict) or our_result.get("error") is not None:
                mismatches.append((desc, str(our_result), "ok"))
            elif our_result != oracle_fields:
                mismatches.append((desc, str(our_result), str(oracle_fields)))
        else:
            if not isinstance(our_result, dict) or our_result.get("error") is None:
                mismatches.append((desc, "valid result", oracle_kind))
            else:
                our_kind = _classify_v6_error(cast(dict[str, Any], our_result))
                if our_kind != oracle_kind:
                    mismatches.append((desc, our_kind, oracle_kind))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_checksum", verify_checksum()),
        ("_build_icmp_echo_request", verify_build_icmp_echo_request()),
        ("_parse_icmp_reply", verify_parse_icmp_reply()),
        ("_build_icmpv6_echo_request", verify_build_icmpv6_echo_request()),
        ("_parse_icmpv6_reply", verify_parse_icmpv6_reply()),
    ]

    for func_name, mismatches in checks:
        if mismatches:
            all_mismatches.extend([(func_name,) + m for m in mismatches])
            print(f"  FAIL: {func_name}: {len(mismatches)} mismatches", file=sys.stderr)
        else:
            print(f"  OK: {func_name}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp!r}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())