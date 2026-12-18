#!/usr/bin/env python3
"""Independent oracle verification for ethscan.mysql pure helpers.

This script verifies the pure helper functions in ethscan.mysql against
stdlib oracles over a hostile input matrix.

Functions verified:
- _parse_handshake
- _assess_handshake

The oracle re-implements the MySQL initial handshake packet
(Protocol::HandshakeV10) parsing and the documented handshake assessment
using only stdlib, independently of the implementation. The script runs
silently on success, prints mismatches on failure, and exits with
non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import contextlib
import random
import sys
from typing import Any, NamedTuple

from ethscan.mysql import _assess_handshake, _parse_handshake

OLD_VERSION_FINDING = "Old MySQL version detected (potentially unsupported)"
SECURE_CONN_FINDING = "Secure connection capability advertised"
SSL_FINDING = "SSL/TLS capability advertised"


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct / manual byte walking)
# ──────────────────────────────────────────────────────────────────────────────

class _HandshakeParams(NamedTuple):
    protocol_version: int
    server_version: str
    thread_id: int
    salt1: bytes
    capabilities_lower: int
    charset: int
    status: int
    capabilities_upper: int
    auth_plugin_data_length: int
    salt2: bytes
    auth_plugin_name: str


def oracle_encode_handshake(params: _HandshakeParams) -> bytes:
    """Encode a MySQL handshake packet from scratch (independent encoder).

    Layout (Protocol::HandshakeV10, as parsed by _parse_handshake):

    - 4-byte packet header: 3 bytes length (little-endian), 1 byte sequence
    - Payload:
      - protocol_version (1 byte)
      - server_version (null-terminated UTF-8)
      - thread_id (4 bytes, little-endian)
      - salt1 (fixed 8-byte window, never null-terminated) + 1 filler byte
      - capabilities_lower (2 bytes, little-endian)
      - charset (1 byte)
      - status (2 bytes, little-endian)
      - capabilities_upper (2 bytes, little-endian)
      - auth_plugin_data_length (1 byte)
      - reserved (10 bytes)
      - salt2 (MAX(13, auth_plugin_data_length - 8) bytes when length > 0)
      - auth_plugin_name (null-terminated, optional)
    """
    payload = bytearray()
    payload.append(params.protocol_version & 0xFF)
    payload += params.server_version.encode("utf-8") + b"\x00"
    payload += (params.thread_id & 0xFFFFFFFF).to_bytes(4, byteorder="little", signed=False)
    salt1_padded = params.salt1[:8].ljust(8, b"\x00")
    payload += salt1_padded
    payload.append(0x00)  # filler after the fixed salt1 window
    payload += (params.capabilities_lower & 0xFFFF).to_bytes(2, byteorder="little", signed=False)
    payload.append(params.charset & 0xFF)
    payload += (params.status & 0xFFFF).to_bytes(2, byteorder="little", signed=False)
    payload += (params.capabilities_upper & 0xFFFF).to_bytes(2, byteorder="little", signed=False)
    payload.append(params.auth_plugin_data_length & 0xFF)
    payload += b"\x00" * 10  # reserved
    if params.auth_plugin_data_length > 0:
        salt2_len = max(13, params.auth_plugin_data_length - 8)
        payload += params.salt2[:salt2_len].ljust(salt2_len, b"\x00")
    if params.auth_plugin_name:
        payload += params.auth_plugin_name.encode("utf-8") + b"\x00"
    length = len(payload)
    header = bytes([length & 0xFF, (length >> 8) & 0xFF, (length >> 16) & 0xFF, 0x00])
    return header + bytes(payload)


def oracle_parse_handshake(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_handshake using a manual walk of the handshake bytes."""
    if not data or len(data) < 5:
        return {}

    # Packet header: 3 bytes length + 1 byte sequence number
    payload = data[4:] if len(data) > 4 else b""
    if not payload:
        return {}

    pos = 0
    protocol_version = payload[pos]
    pos += 1

    # Null-terminated server version string
    end = payload.find(b"\x00", pos)
    if end == -1:
        server_version = payload[pos:].decode("utf-8", errors="replace")
        pos = len(payload)
    else:
        server_version = payload[pos:end].decode("utf-8", errors="replace")
        pos = end + 1

    result: dict[str, Any] = {
        "protocol_version": protocol_version,
        "server_version": server_version,
    }

    if pos + 4 > len(payload):
        return result

    # Thread ID (4 bytes, little-endian)
    thread_id = int.from_bytes(payload[pos:pos + 4], byteorder="little", signed=False)
    pos += 4
    result["thread_id"] = thread_id

    if pos >= len(payload):
        return result

    # Salt1: fixed 8-byte window (embedded NULs are real salt bytes) + filler
    salt1_end = min(pos + 8, len(payload))
    salt1 = payload[pos:salt1_end].decode("utf-8", errors="replace")
    pos = salt1_end
    if pos < len(payload):
        pos += 1  # consume the filler byte
    result["salt1"] = salt1

    if pos + 2 > len(payload):
        return result

    # Capabilities (lower 2 bytes)
    capabilities_lower = int.from_bytes(payload[pos:pos + 2], byteorder="little", signed=False)
    pos += 2
    result["capabilities"] = capabilities_lower

    if pos >= len(payload):
        return result

    # Charset (1 byte)
    charset = payload[pos]
    pos += 1
    result["charset"] = charset

    if pos + 2 > len(payload):
        return result

    # Status (2 bytes, little-endian)
    status = int.from_bytes(payload[pos:pos + 2], byteorder="little", signed=False)
    pos += 2
    result["status"] = status

    if pos + 2 > len(payload):
        return result

    capabilities_upper = int.from_bytes(payload[pos:pos + 2], byteorder="little", signed=False)
    pos += 2
    capabilities = (capabilities_upper << 16) | capabilities_lower
    result["capabilities"] = capabilities

    if pos >= len(payload):
        return result

    # Auth plugin data length
    auth_plug_len = payload[pos]
    pos += 1

    # Skip reserved 10 bytes
    pos += 10
    if pos >= len(payload):
        result["auth_plugin_data_length"] = auth_plug_len
        return result

    # Auth plugin data part 2: fixed-length field; only a single trailing NUL
    # is the terminator, internal NULs stay in the salt.
    salt2_len = max(13, auth_plug_len - 8) if auth_plug_len > 0 else 0
    salt2_field = payload[pos:pos + salt2_len]
    if salt2_field.endswith(b"\x00"):
        salt2 = salt2_field[:-1].decode("utf-8", errors="replace")
    else:
        salt2 = salt2_field.decode("utf-8", errors="replace")
    salt_full = (salt1 + salt2) if salt1 or salt2 else ""

    # Auth plugin name (null-terminated), immediately after the fixed field
    auth_plugin_name = ""
    plugin_start = pos + salt2_len
    remaining = payload[plugin_start:] if plugin_start < len(payload) else b""
    if salt2_len > 0 and remaining:
        end_ap = remaining.find(b"\x00")
        if end_ap != -1:
            auth_plugin_name = remaining[:end_ap].decode("utf-8", errors="replace")
        else:
            auth_plugin_name = remaining.decode("utf-8", errors="replace")

    return {
        "protocol_version": protocol_version,
        "server_version": server_version,
        "thread_id": thread_id,
        "salt1": salt1,
        "salt2": salt2,
        "salt": salt_full,
        "capabilities": capabilities,
        "charset": charset,
        "status": status,
        "auth_plugin_data_length": auth_plug_len,
        "auth_plugin_name": auth_plugin_name,
    }


def oracle_assess_handshake(handshake: dict[str, Any]) -> list[str]:
    """Oracle for _assess_handshake from the documented version heuristic."""
    findings: list[str] = []
    version = handshake.get("server_version", "")
    if version:
        version = str(version)
        findings.append(f"MySQL/MariaDB server version: {version}")
        v_lower = version.lower()
        if "mariadb" in v_lower:
            findings.append("MariaDB server detected")
        try:
            ver_clean = version.split("-", 1)[0]
            parts = ver_clean.split(".")
            major = int(parts[0])
            minor = int(parts[1]) if len(parts) > 1 else 0
            if major < 5 or (major == 5 and minor <= 1):
                findings.append(OLD_VERSION_FINDING)
        except (ValueError, TypeError):
            if any(x in v_lower for x in ("5.0.", "5.1.", "4.")):
                findings.append(OLD_VERSION_FINDING)

    capabilities = handshake.get("capabilities")
    if capabilities is not None:
        with contextlib.suppress(Exception):  # pragma: no cover - defensive
            if capabilities & (1 << 11):  # CLIENT_SECURE_CONNECTION
                findings.append(SECURE_CONN_FINDING)
            if capabilities & (1 << 9):  # CLIENT_SSL
                findings.append(SSL_FINDING)

    return findings


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class HandshakeCase(NamedTuple):
    data: bytes
    desc: str
    well_formed: bool


def generate_handshake_inputs() -> list[HandshakeCase]:
    """Generate well-formed handshakes plus hostile/truncated parse cases."""
    cases: list[HandshakeCase] = []

    def add(params: _HandshakeParams, desc: str) -> None:
        cases.append(HandshakeCase(oracle_encode_handshake(params), desc, True))

    base = _HandshakeParams(
        protocol_version=10,
        server_version="8.0.28",
        thread_id=0x01020304,
        salt1=b"salt1234",
        capabilities_lower=0x1234,
        charset=0x21,
        status=0x0002,
        capabilities_upper=0x0000,
        auth_plugin_data_length=0,
        salt2=b"",
        auth_plugin_name="",
    )
    add(base, "minimal_no_auth_fields")

    add(
        _HandshakeParams(
            protocol_version=10,
            server_version="8.0.28",
            thread_id=0x01020304,
            salt1=b"salt1234",
            capabilities_lower=0x1234,
            charset=0x21,
            status=0x0002,
            capabilities_upper=0x0000,
            auth_plugin_data_length=0,
            salt2=b"",
            auth_plugin_name="",
        ),
        "duplicate_minimal",
    )

    add(
        _HandshakeParams(
            protocol_version=10,
            server_version="5.5.5-10.4.6-MariaDB",
            thread_id=0x04030201,
            salt1=b"ab\x00defgh",
            capabilities_lower=0xFFFF,
            charset=0xFF,
            status=0xFFFF,
            capabilities_upper=0xFFFF,
            auth_plugin_data_length=21,
            salt2=b"scramblesalt1",
            auth_plugin_name="caching_sha2_password",
        ),
        "mariadb_with_full_auth_block",
    )

    add(
        _HandshakeParams(
            protocol_version=9,
            server_version="",
            thread_id=0,
            salt1=b"",
            capabilities_lower=0,
            charset=0,
            status=0,
            capabilities_upper=0,
            auth_plugin_data_length=1,
            salt2=b"\x00",
            auth_plugin_name="",
        ),
        "version_9_empty_everything",
    )

    add(
        _HandshakeParams(
            protocol_version=255,
            server_version="\xff\xfe\u4e2d\u6587 5.7.0",
            thread_id=2**32 - 1,
            salt1=bytes(range(256))[:8],
            capabilities_lower=2**16 - 1,
            charset=255,
            status=2**16 - 1,
            capabilities_upper=2**16 - 1,
            auth_plugin_data_length=255,
            salt2=bytes(range(1, 20)),
            auth_plugin_name="a" * 100,
        ),
        "extreme_values",
    )

    rng = random.Random(20261218)
    alphabet = "abcXYZ019 ._/-:@,+=\xff\xfe"
    for i in range(400):
        params = _HandshakeParams(
            protocol_version=rng.choice([9, 10, 0, 255]),
            server_version="".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60))),
            thread_id=rng.randint(0, 2**32 - 1),
            salt1=bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 12))),
            capabilities_lower=rng.randint(0, 2**16 - 1),
            charset=rng.randint(0, 255),
            status=rng.randint(0, 2**16 - 1),
            capabilities_upper=rng.randint(0, 2**16 - 1),
            auth_plugin_data_length=rng.choice([0, 1, 8, 9, 13, 21, 30, 255]),
            salt2=bytes(rng.randint(0, 255) for _ in range(rng.randint(0, 30))),
            auth_plugin_name="".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
            if rng.random() < 0.7
            else "",
        )
        add(params, f"random_{i}")

    # Truncated at every byte offset of real packets (never crashes; partial dict)
    template_params = _HandshakeParams(
        protocol_version=10,
        server_version="5.7.24-log",
        thread_id=0xDEADBEEF,
        salt1=b"salt1234",
        capabilities_lower=0x1234,
        charset=33,
        status=2,
        capabilities_upper=0,
        auth_plugin_data_length=21,
        salt2=b"salt2data12345",
        auth_plugin_name="mysql_native_password",
    )
    full = oracle_encode_handshake(template_params)
    for cut in range(1, len(full)):
        cases.append(HandshakeCase(full[:cut], f"truncated_cut_{cut}", False))

    # Short inputs
    for length in range(0, 41):
        cases.append(HandshakeCase(b"\x00" * length, f"short_zeros_{length}", False))
    cases.append(HandshakeCase(b"\x01\x00\x00\x00\x0a", "proto_only", False))
    cases.append(HandshakeCase(b"\x02\x00\x00\x00\x0a\x00", "proto_empty_version", False))

    # Hostile: random bytes
    for _ in range(300):
        length = rng.randint(0, 200)
        cases.append(
            HandshakeCase(
                bytes(rng.randint(0, 255) for _ in range(length)),
                f"random_bytes_{length}",
                False,
            )
        )

    # Hostile: constant patterns
    cases.append(HandshakeCase(b"\xff" * 64, "all_ff_64", False))
    cases.append(HandshakeCase(b"\xff" * 300, "all_ff_300", False))
    cases.append(HandshakeCase(b"\x00" * 300, "all_zero_300", False))
    cases.append(HandshakeCase(bytes([0, 1, 9, 10, 13, 31, 127]) * 10, "control_chars", False))
    cases.append(HandshakeCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 20, "high_bytes", False))

    # Hostile: well-formed packet followed by garbage / another packet
    junk = full + b"\x00" * 50
    cases.append(HandshakeCase(junk, "well_formed_plus_garbage", False))
    cases.append(HandshakeCase(full + full, "two_concatenated_packets", False))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def verify_parse_handshake() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_handshake_inputs():
        label = f"_parse_handshake({case.desc})"
        try:
            ours = _parse_handshake(case.data)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        if not isinstance(ours, dict):
            mismatches.append((label, f"NON_DICT {type(ours).__name__}", "dict"))
            continue

        if case.well_formed:
            expected = oracle_parse_handshake(case.data)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))
        else:
            # Truncated / hostile input: dict only, plus the protocol_version
            # invariant once the header and version byte are present.
            if len(case.data) >= 5:
                # payload = data[4:], protocol_version is payload[0]
                expected_proto = case.data[4]
                if ours.get("protocol_version") != expected_proto:
                    mismatches.append(
                        (label, f"protocol_version={ours.get('protocol_version')!r}", f"expected {expected_proto!r}")
                    )
    return mismatches


def verify_assess_handshake() -> list[tuple[str, str, str]]:
    mismatches: list[tuple[str, str, str]] = []
    versions = [
        "4.0.0", "4.1.0", "4.1.2", "5.0.0", "5.0.96", "5.1.0", "5.1.1", "5.1.49",
        "5.5.0", "5.5.5", "5.5.5-10.4.6-MariaDB", "5.5.5-10.6.12-MariaDB",
        "5.6.10", "5.7.0", "5.7.24", "5.7.24-log", "6.0.0", "8.0.0", "8.0.28",
        "8.1.0", "9.0.0", "99.9.9", "10.1.0", "10.2.3", "10.11.0", "MariaDB 10.4",
        "5.5.5-MariaDB", "abc", "5.0", "5", "v8.0.28", "8.0.28-enterprise",
    ]
    capabilities_values = [
        0, 1, 1 << 9, 1 << 11, (1 << 9) | (1 << 11), 0xFFFF, 0xFFFFFFFF,
        2**40, -1, 2**63 - 1,
    ]
    for version in versions:
        for caps in capabilities_values:
            handshake = {"server_version": version, "capabilities": caps}
            label = f"_assess_handshake({handshake!r})"
            ours = _assess_handshake(handshake)
            expected = oracle_assess_handshake(handshake)
            if ours != expected:
                mismatches.append((label, repr(ours), repr(expected)))

    # capabilities present but of a hostile type (bitwise must be suppressed)
    hostile_caps: list[Any] = [None, "0x1234", [], {}, b"\x01\x02", object()]
    for caps in hostile_caps:
        handshake = {"server_version": "8.0.28", "capabilities": caps}
        label = f"_assess_handshake(hostile capabilities={caps!r})"
        try:
            ours = _assess_handshake(handshake)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_assess_handshake(handshake)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))

    # no capabilities key at all
    ours = _assess_handshake({"server_version": "8.0.28"})
    expected = oracle_assess_handshake({"server_version": "8.0.28"})
    if ours != expected:
        mismatches.append(("_assess_handshake(no capabilities)", repr(ours), repr(expected)))

    # hostile server_version values
    hostile_versions: list[Any] = [
        None, 0, 1, 3.14, True, False, [], {}, b"5.0.0", object(), "", "   ",
    ]
    for value in hostile_versions:
        handshake = {"server_version": value}
        label = f"_assess_handshake(hostile server_version={value!r})"
        try:
            ours = _assess_handshake(handshake)
        except Exception as exc:  # noqa: BLE001 - hostile inputs must not raise
            mismatches.append((label, f"EXCEPTION {type(exc).__name__}", "NO_EXCEPTION"))
            continue
        expected = oracle_assess_handshake(handshake)
        if ours != expected:
            mismatches.append((label, repr(ours), repr(expected)))

    # empty handshake
    ours = _assess_handshake({})
    expected = oracle_assess_handshake({})
    if ours != expected:
        mismatches.append(("_assess_handshake({})", repr(ours), repr(expected)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_parse_handshake", verify_parse_handshake()),
        ("_assess_handshake", verify_assess_handshake()),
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
            print(f"  {func}({inp}) => ours={ours}, oracle={oracle}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    print("\n=== ALL VERIFICATIONS PASSED ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
