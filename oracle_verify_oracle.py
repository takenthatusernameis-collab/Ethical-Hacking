#!/usr/bin/env python3
"""Independent oracle verification for ethscan.oracle pure helpers.

This script verifies the pure helper functions in ethscan.oracle against
stdlib oracles (struct, re) over a hostile input matrix.

Functions verified:
- _normalize_target
- _build_connect_request
- _parse_accept_response
- _parse_refuse_response
- _assess_version

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import ipaddress
import random
import re
import struct
import sys
from typing import Any

from ethscan.oracle import (
    DEFAULT_PORT,
    _assess_version,
    _build_connect_request,
    _normalize_target,
    _parse_accept_response,
    _parse_refuse_response,
)
from ethscan.target import TargetSpecError

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

# Valid Oracle version pattern (major.minor.patch[.patch])
ORACLE_VERSION_RE = re.compile(r"^\d+(\.\d+)*$")


def _check_port(port: int | str) -> int:
    """Validate and return port number, raising TargetSpecError if invalid."""
    if isinstance(port, str):
        try:
            value = int(port)
        except ValueError:
            raise TargetSpecError(f"Invalid port {port!r}") from None
    else:
        value = port
    if value < 0 or value > 65535:
        raise TargetSpecError("Port out of range 0-65535")
    return value


def _bracket_ipv6_netloc(parsed: Any) -> tuple[str, int | None]:
    """Bracket an unbracketed IPv6 literal in the authority of parsed.

    Returns (hostname, port) tuple. The userinfo is split off the authority
    before bracketing and restored afterwards, mirroring
    ethscan.target._bracket_ipv6_netloc, so credentials do not truncate an
    unbracketed IPv6 literal.
    """
    netloc = parsed.netloc
    if not netloc or "[" in netloc:
        port = parsed.port
        if port is not None:
            port = _check_port(port)
        return parsed.hostname or "", port

    userinfo = ""
    authority = netloc
    if "@" in authority:
        userinfo, _, authority = authority.rpartition("@")
        userinfo += "@"

    port_part: str | None = None
    host_part = authority
    if ":" in authority:
        head, _, tail = authority.rpartition(":")
        if tail and tail.isdigit():
            port_part = tail
            host_part = head

    candidates = [host_part, authority]
    for candidate in candidates:
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if isinstance(ip, ipaddress.IPv4Address):
            continue
        if candidate == authority:
            new_netloc = "[" + candidate + "]"
        else:
            new_netloc = "[" + candidate + "]:" + (port_part or "")
        new_netloc = userinfo + new_netloc
        # Re-parse with bracketed netloc
        from urllib.parse import urlparse
        try:
            reparsed = urlparse(parsed._replace(netloc=new_netloc).geturl())
        except ValueError:
            raise TargetSpecError("Could not parse host from target") from None
        port = reparsed.port
        if port is not None:
            port = _check_port(port)
        return reparsed.hostname or "", port
    # No IPv6 literal found, return original parsed result
    port = parsed.port
    if port is not None:
        port = _check_port(port)
    return parsed.hostname or "", port


def oracle_normalize_target(target: str) -> tuple[str, int] | None:
    """Oracle for _normalize_target using stdlib only.

    Returns (host, port) tuple or None if target has no usable host.
    Raises TargetSpecError for empty/whitespace targets to match ethscan behavior.
    """
    normalized = (target or "").strip()
    if not normalized:
        raise TargetSpecError(f"Could not parse host from target {target!r}")

    host: str | None = None
    port: int | None = None

    if "://" in normalized:
        try:
            from urllib.parse import urlparse
            parsed = urlparse(normalized)
        except ValueError:
            raise TargetSpecError(f"Could not parse host from target {target!r}") from None

        try:
            host, port = _bracket_ipv6_netloc(parsed)
        except ValueError:
            raise TargetSpecError(f"Could not parse host from target {target!r}") from None
        host = (host or "").strip()
    else:
        host = normalized
        if host and host.startswith("["):
            close = host.find("]")
            if close > 0:
                maybe_port = host[close + 1:]
                if maybe_port.startswith(":"):
                    port = _check_port(maybe_port[1:])
                host = host[1:close]
        elif host and host.count(":") == 1 and "]" not in host:
            base, _, rest = host.rpartition(":")
            host = base
            port = _check_port(rest)

    if not host:
        raise TargetSpecError(f"Could not parse host from target {target!r}")

    return host, int(port) if port else DEFAULT_PORT


def oracle_build_connect_request(
    desired_version: int = 0x03FF,
    min_version: int = 0x0000,
    connect_data: str = "",
) -> bytes:
    """Oracle for _build_connect_request using stdlib only.

    Pure re-implementation of the TNS Connect packet construction.
    """
    connect_data_bytes = connect_data.encode("utf-8")
    connect_data_len = len(connect_data_bytes)
    offset_to_connect_data = 58
    total_length = offset_to_connect_data + connect_data_len

    pkt = bytearray()
    pkt.extend(struct.pack("!H", total_length))
    pkt.extend(struct.pack("!H", 0x0000))
    pkt.append(0x01)
    pkt.append(0x00)
    pkt.extend(struct.pack("!H", 0x0000))
    pkt.extend(struct.pack("!H", desired_version))
    pkt.extend(struct.pack("!H", min_version))
    pkt.extend(struct.pack("!H", 0x0000))
    pkt.extend(struct.pack("!H", 0x0800))
    pkt.extend(struct.pack("!H", 0xFFFF))
    pkt.extend(struct.pack("!H", 0x7F08))
    pkt.extend(struct.pack("!H", 0x0000))
    pkt.extend(struct.pack("!H", 0x0001))
    pkt.extend(struct.pack("!H", connect_data_len))
    pkt.extend(struct.pack("!H", offset_to_connect_data))
    pkt.extend(struct.pack("!I", 0x00000000))
    pkt.append(0x00)
    pkt.append(0x00)
    pkt.extend(struct.pack("!I", 0x00000000))
    pkt.extend(struct.pack("!I", 0x00000000))
    pkt.extend(struct.pack("!Q", 0x0000000000000000))
    pkt.extend(b"\x00" * 8)
    pkt.extend(connect_data_bytes)

    return bytes(pkt)


def oracle_parse_accept_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_accept_response using stdlib only."""
    result: dict[str, Any] = {
        "version": None,
        "error": None,
    }
    if not data or len(data) < 8:
        result["error"] = f"Response too short: {len(data)} bytes"
        return result

    try:
        _pkt_len, _chk_sum, pkt_type, _reserved, _hdr_chk_sum = struct.unpack(
            "!HHBBH", data[:8]
        )
    except struct.error:
        result["error"] = "Failed to parse TNS header"
        return result

    if pkt_type != 0x02:
        result["error"] = f"Expected Accept response (type 0x02), got type 0x{pkt_type:02x}"
        return result

    payload = data[8:]
    if len(payload) < 2:
        result["error"] = "Accept payload too short to contain version"
        return result

    version_bytes = payload[:2]
    try:
        version = struct.unpack("!H", version_bytes)[0]
        result["version"] = f"{version}"
    except struct.error:
        result["error"] = "Failed to parse version from Accept payload"
        return result

    return result


def oracle_parse_refuse_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_refuse_response using stdlib only."""
    result: dict[str, Any] = {
        "error": None,
        "error_code": None,
    }
    if not data or len(data) < 8:
        result["error"] = f"Response too short: {len(data)} bytes"
        return result

    try:
        _pkt_len, _chk_sum, pkt_type, _reserved, _hdr_chk_sum = struct.unpack(
            "!HHBBH", data[:8]
        )
    except struct.error:
        result["error"] = "Failed to parse TNS header"
        return result

    if pkt_type != 0x04:
        result["error"] = f"Expected Refuse response (type 0x04), got type 0x{pkt_type:02x}"
        return result

    payload = data[8:]
    if len(payload) < 4:
        result["error"] = "Refuse payload too short"
        return result

    try:
        data_length = struct.unpack("!H", payload[2:4])[0]
    except struct.error:
        result["error"] = "Failed to parse data length in Refuse payload"
        return result

    if len(payload) < 4 + data_length:
        result["error"] = "Refuse payload length does not match indicated data length"
        return result

    error_data = payload[4:4 + data_length]
    try:
        error_str = error_data.decode("utf-8", errors="replace")
    except UnicodeDecodeError:
        error_str = error_data.hex()

    result["error"] = error_str

    match = re.search(r"\(ERR=(\d+)\)", error_str)
    if match:
        try:
            result["error_code"] = int(match.group(1))
        except ValueError:
            pass

    return result


def oracle_assess_version(accept_resp: dict[str, Any]) -> list[str]:
    """Oracle for _assess_version using stdlib only."""
    findings: list[str] = []
    version = accept_resp.get("version")
    if version:
        findings.append(f"Oracle TNS protocol version: {version}")
    if accept_resp.get("error"):
        findings.append(f"Error: {accept_resp['error']}")
    return findings


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

def generate_hostile_targets() -> list[str]:
    """Generate a comprehensive matrix of hostile target strings."""
    targets = []

    # Empty/whitespace
    targets.extend(["", "   ", "\t\n", " \t \n "])

    # Schemes without hosts
    targets.extend([
        "oracle://", "tns://", "oracle:///", "tns://?", "oracle://#",
    ])

    # Hosts with spaces
    targets.extend([
        "host name", "host\tname", "host\nname",
        "oracle://host name", "tns://host name",
        "host name:1521", "oracle://host name:1522",
    ])

    # Hosts with control characters
    controls = ["\x00", "\x01", "\x09", "\x0a", "\x0d", "\x1f", "\x7f"]
    for c in controls:
        targets.extend([
            f"host{c}name",
            f"oracle://host{c}name",
            f"host{c}name:1521",
            f"oracle://host{c}name:1522",
        ])

    # IPv6 literals (bracketed and unbracketed)
    ipv6_literals = [
        "::1", "2001:db8::1", "fe80::1", "::ffff:192.0.2.1",
        "2001:db8:85a3::8a2e:370:7334",
        "[::1]", "[2001:db8::1]", "[fe80::1]",
        "[::1]:1521", "[2001:db8::1]:1522",
    ]
    for ip in ipv6_literals:
        targets.extend([
            ip,
            f"oracle://{ip}",
            f"tns://{ip}:1522",
            f"{ip}/path",
            f"oracle://{ip}/path?q=1#frag",
        ])

    # IPv4 literals
    ipv4_literals = ["127.0.0.1", "192.168.1.1", "10.0.0.1", "0.0.0.0", "255.255.255.255"]
    for ip in ipv4_literals:
        targets.extend([
            ip,
            f"oracle://{ip}",
            f"tns://{ip}:1522",
            f"{ip}:1521",
            f"oracle://{ip}:1522/path",
        ])

    # DNS names
    dns_names = [
        "example.com", "sub.example.com", "localhost",
        "host-with-dash.com", "sub.domain.example.co.uk",
        "xn--bcher-kva.ch",
        "a", "a.b", "a.b.c",
    ]
    for name in dns_names:
        targets.extend([
            name,
            f"oracle://{name}",
            f"tns://{name}:1522",
            f"{name}:1521",
            f"oracle://{name}/path?q=1#frag",
        ])

    # Port edge cases
    port_cases = [
        "host:0", "host:1", "host:1521", "host:65535",
        "host:65536", "host:99999", "host:-1",
        "host:notaport", "host:1.5", "host: ", "host:\t",
        "[::1]:0", "[::1]:65535", "[::1]:65536",
        "oracle://host:0", "oracle://host:65535", "oracle://host:65536",
    ]
    targets.extend(port_cases)

    # Very long inputs
    long_host = "a" * 1000 + ".com"
    targets.extend([
        long_host,
        f"oracle://{long_host}",
        "oracle://example.com/" + "a" * 5000,
        "oracle://example.com/?" + "q=" + "a" * 5000,
    ])

    # Non-ASCII
    targets.extend([
        "oracle://exämple.com",
        "oracle://例子.测试",
        "oracle://xn--bcher-kva.ch",
        "oracle://example.com/日本語",
    ])

    # Mixed case
    targets.extend([
        "ORACLE://EXAMPLE.COM",
        "OrAcLe://Example.Com:1522",
        "TnS://LoCaLhOsT:1521",
    ])

    return targets


def generate_hostile_connect_data() -> list[str]:
    """Generate hostile connect data strings."""
    data = ["", " ", "\t", "\n", "\r", "\x00", "\x7f"]
    data.extend([
        "A" * 1000,
        "A" * 5000,
        "日本語",
        "🚀",
        "test\x00null",
        "test\nnewline",
        "test\t\ttab",
        '"quotes"',
        "'single'",
        "<xml>test</xml>",
        "{}",
        "[]",
        "()",
        "{}",
        "SELECT * FROM users",
        "'; DROP TABLE users; --",
    ])
    return data


def generate_hostile_versions() -> list[int]:
    """Generate hostile version numbers."""
    versions = list(range(-10, 0x4000))
    versions.extend([0xFFFF, 0x10000, -1, -100])
    return versions


def generate_hostile_response_data() -> list[bytes]:
    """Generate hostile response data for parsing functions."""
    responses = [
        b"",
        b"x" * 7,
        b"x" * 8,
        b"\x00" * 8,
        b"\xff" * 8,
        b"\x00" * 8 + b"\x00\x00",  # Accept with version 0
        b"\x00" * 8 + b"\x03\xff",  # Accept with version 0x03ff
        b"\x00" * 8 + b"\x0c\x02",  # Accept with version 12.2 (0x0c02)
        b"\x00" * 8 + b"\x13\x88",  # Accept with version 19.0 (0x1388)
        b"\x00" * 8 + b"\x17\x70",  # Accept with version 23.0 (0x1770)
        b"\x00\x00\x00\x00\x00\x00\x04\x00",  # Refuse with wrong type
        b"\x00\x00\x00\x00\x00\x00\x02\x00\x00\x00\x00\x00",  # Refuse payload too short
        b"\x00\x00\x00\x00\x00\x00\x04\x00\x00\x00\x00\x00\x00\x00",  # Refuse with zero data
        b"\x00\x00\x00\x00\x00\x00\x04\x00\x00\x00\x00\x0b\x00Error test",  # Refuse with error
        b"\x00\x00\x00\x00\x00\x00\x04\x00\x00\x00\x00\x15\x00(ERR=12514) Some error",  # Refuse with error code
        b"\x00\x00\x00\x00\x00\x00\x04\x00\x00\x00\x00\x05\x00\xff\xfe\xfd",  # Refuse with binary error
        b"\x00" * 20,  # Long response
        b"\xff" * 20,  # All 0xff
        b"not a tns packet",
    ]
    return responses


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _call(fn: Any, *args: Any) -> tuple[str, Any]:
    """Return ('ok', value) or ('err', ExceptionTypeName)."""
    try:
        return ("ok", fn(*args))
    except Exception as exc:  # noqa: BLE001 - oracle harness reports any error type
        return ("err", type(exc).__name__)


def verify_normalize_target() -> list[tuple[str, str, str]]:
    """Verify _normalize_target against oracle."""
    mismatches = []
    targets = generate_hostile_targets()

    # Add random targets for broader coverage
    rng = random.Random(20261126)
    schemes = ("oracle", "tns")
    hosts = (
        "example.com", "sub.example.com", "localhost", "127.0.0.1",
        "192.168.1.1", "[::1]", "[2001:db8::1]", "[fe80::1]",
        "2001:db8::1", "::1",
        "host-with-dash.com", "xn--bcher-kva.ch",
    )
    paths = ("", "/", "/path", "/path?q=1", "/path?q=1#frag", "?q=1", "#frag")
    ports = ("", ":1521", ":1522", ":8080", ":65535")
    userinfos = ("", "user:", "user:pass", "user@")

    for _ in range(2000):
        scheme = rng.choice(schemes)
        host = rng.choice(hosts)
        port = rng.choice(ports)
        path = rng.choice(paths)
        userinfo = rng.choice(userinfos)

        if userinfo:
            auth = f"{userinfo}@{host}{port}"
        else:
            auth = f"{host}{port}"
        url = f"{scheme}://{auth}{path}"
        targets.append(url)

    for target in targets:
        g = _call(_normalize_target, target)
        e = _call(oracle_normalize_target, target)
        if g != e:
            mismatches.append((target, str(g), str(e)))

    return mismatches


def verify_build_connect_request() -> list[tuple[str, str, str]]:
    """Verify _build_connect_request against oracle."""
    mismatches = []
    connect_data_list = generate_hostile_connect_data()
    version_list = generate_hostile_versions()

    for connect_data in connect_data_list:
        for desired_version in version_list:
            for min_version in [0x0000, 0x0100, 0x03FF]:
                desc = f"connect_data={connect_data!r}, desired={desired_version}, min={min_version}"
                g = _call(_build_connect_request, desired_version, min_version, connect_data)
                e = _call(oracle_build_connect_request, desired_version, min_version, connect_data)
                if g != e:
                    if g[0] == "ok" and e[0] == "ok":
                        mismatches.append((desc, g[1].hex(), e[1].hex()))
                    else:
                        mismatches.append((desc, str(g), str(e)))

    return mismatches


def verify_parse_accept_response() -> list[tuple[str, str, str]]:
    """Verify _parse_accept_response against oracle."""
    mismatches = []
    responses = generate_hostile_response_data()

    # Add more Accept-specific responses
    for version in [0, 1, 0x03FF, 0x0C02, 0x1388, 0x1770, 0xFFFF]:
        pkt = bytearray()
        payload = struct.pack("!H", version)
        total_len = 8 + len(payload)
        pkt.extend(struct.pack("!H", total_len))
        pkt.extend(struct.pack("!H", 0x0000))
        pkt.append(0x02)
        pkt.append(0x00)
        pkt.extend(struct.pack("!H", 0x0000))
        pkt.extend(payload)
        responses.append(bytes(pkt))

    for resp in responses:
        desc = resp.hex() if len(resp) < 100 else f"<{len(resp)} bytes>"
        g = _call(_parse_accept_response, resp)
        e = _call(oracle_parse_accept_response, resp)
        if g != e:
            mismatches.append((desc, str(g), str(e)))

    return mismatches


def verify_parse_refuse_response() -> list[tuple[str, str, str]]:
    """Verify _parse_refuse_response against oracle."""
    mismatches = []
    responses = generate_hostile_response_data()

    # Add more Refuse-specific responses
    for error_msg in ["", "Test error", "(ERR=12514) Some error", "Error with (ERR=9999) code", "\x00\x01\x02"]:
        error_bytes = error_msg.encode("utf-8")
        data_len = len(error_bytes)
        pkt = bytearray()
        payload = struct.pack("!H", 0x0000)  # reason
        payload += struct.pack("!H", data_len)
        payload += error_bytes
        total_len = 8 + len(payload)
        pkt.extend(struct.pack("!H", total_len))
        pkt.extend(struct.pack("!H", 0x0000))
        pkt.append(0x04)
        pkt.append(0x00)
        pkt.extend(struct.pack("!H", 0x0000))
        pkt.extend(payload)
        responses.append(bytes(pkt))

    for resp in responses:
        desc = resp.hex() if len(resp) < 100 else f"<{len(resp)} bytes>"
        g = _call(_parse_refuse_response, resp)
        e = _call(oracle_parse_refuse_response, resp)
        if g != e:
            mismatches.append((desc, str(g), str(e)))

    return mismatches


def verify_assess_version() -> list[tuple[str, str, str]]:
    """Verify _assess_version against oracle."""
    mismatches = []

    test_cases: list[dict[str, Any]] = [
        {"version": "12.2.0.1", "error": None},
        {"version": "11.2.0.4", "error": None},
        {"version": "19.0.0.0", "error": None},
        {"version": "21.0.0.0", "error": None},
        {"version": "23.0.0.0", "error": None},
        {"version": "9.2.0.8", "error": None},
        {"version": "8.1.7", "error": None},
        {"version": "0", "error": None},
        {"version": "not-a-version", "error": None},
        {"version": None, "error": None},
        {"version": "19.0.0.0", "error": "Connection refused"},
        {"version": None, "error": "Timeout"},
        {"version": "11.2.0.4", "error": "Some error"},
        {},
        {"version": 123, "error": None},
    ]

    for case in test_cases:
        try:
            our_result = _assess_version(case)
        except Exception as exc:  # noqa: BLE001 - report any mismatch as an error row
            mismatches.append((str(case), f"EXCEPTION: {type(exc).__name__}: {exc}", "ORACLE_N/A"))
            continue

        oracle_result = oracle_assess_version(case)

        if our_result != oracle_result:
            mismatches.append((str(case), str(our_result), str(oracle_result)))

    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches = []

    print("Verifying _normalize_target...", file=sys.stderr)
    mismatches = verify_normalize_target()
    if mismatches:
        all_mismatches.extend([("_normalize_target",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _build_connect_request...", file=sys.stderr)
    mismatches = verify_build_connect_request()
    if mismatches:
        all_mismatches.extend([("_build_connect_request",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _parse_accept_response...", file=sys.stderr)
    mismatches = verify_parse_accept_response()
    if mismatches:
        all_mismatches.extend([("_parse_accept_response",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _parse_refuse_response...", file=sys.stderr)
    mismatches = verify_parse_refuse_response()
    if mismatches:
        all_mismatches.extend([("_parse_refuse_response",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

    print("Verifying _assess_version...", file=sys.stderr)
    mismatches = verify_assess_version()
    if mismatches:
        all_mismatches.extend([("_assess_version",) + m for m in mismatches])
        print(f"  FAIL: {len(mismatches)} mismatches", file=sys.stderr)
    else:
        print("  OK", file=sys.stderr)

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