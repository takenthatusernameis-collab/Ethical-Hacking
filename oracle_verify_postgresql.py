#!/usr/bin/env python3
"""Independent oracle verification for ethscan.postgresql wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.postgresql against
stdlib oracles (struct only) over a hostile input matrix.

Functions verified:
- _build_startup_request
- _parse_startup_response
- _parse_error_fields

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.postgresql import (
    _build_startup_request,
    _parse_error_fields,
    _parse_startup_response,
    _PG_PROTOCOL_VERSION_3_0,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct)
# ──────────────────────────────────────────────────────────────────────────────

_AUTH_TYPE_NAMES: dict[int, str] = {
    0: "Ok",
    1: "KerberosV5",
    2: "CleartextPassword",
    3: "MD5Password",
    4: "SCMCredential",
    5: "GSS",
    6: "GSSContinue",
    7: "GSSFinal",
    10: "SASL",
    11: "SASLContinue",
    12: "SASLFinal",
    13: "SASLexchange",
}


def oracle_build_startup_request(user: str = "ethscan") -> bytes:
    """Oracle for _build_startup_request using stdlib struct only."""
    params = b"user\x00" + user.encode("utf-8") + b"\x00"
    params += b"\x00"  # terminate the parameter list

    message_length = 4 + 4 + len(params)
    header = (
        message_length.to_bytes(4, "big")
        + _PG_PROTOCOL_VERSION_3_0.to_bytes(4, "big")
    )
    return header + params


def oracle_parse_error_fields(body: bytes) -> dict[str, str]:
    """Oracle for _parse_error_fields using stdlib only."""
    fields: dict[str, str] = {}
    pos = 0
    n = len(body)
    while pos < n:
        ftype = body[pos:pos + 1]
        if ftype == b"\x00":
            break
        rest = body[pos + 1:]
        nul = rest.find(b"\x00")
        if nul == -1:
            fields[ftype.decode("ascii", errors="replace")] = rest.decode(
                "utf-8", errors="replace"
            )
            break
        fields[ftype.decode("ascii", errors="replace")] = rest[:nul].decode(
            "utf-8", errors="replace"
        )
        pos = pos + 1 + nul + 1
    return fields


def oracle_parse_startup_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_startup_response using stdlib only."""
    result: dict[str, Any] = {
        "server_version": None,
        "auth_type_code": None,
        "auth_type_name": None,
        "process_id": None,
        "parameters": {},
        "errors": [],
        "notices": [],
    }
    if not data:
        return result

    pos = 0
    n = len(data)
    while pos < n:
        msg_type = data[pos:pos + 1]
        if not msg_type:
            break
        if pos + 5 > n:
            break
        length = int.from_bytes(data[pos + 1:pos + 5], "big")
        if length < 4:
            break
        body_start = pos + 5
        body_end = pos + 1 + length
        if body_end > n:
            body = data[body_start:]
        else:
            body = data[body_start:body_end]

        t = msg_type[0:1]
        if t == b"S":  # ParameterStatus
            parts = body.split(b"\x00")
            if len(parts) >= 2:
                name = parts[0].decode("utf-8", errors="replace")
                value = parts[1].decode("utf-8", errors="replace")
                result["parameters"][name] = value
                if name == "server_version":
                    result["server_version"] = value
        elif t == b"R":  # Authentication
            if len(body) >= 4:
                code = int.from_bytes(body[0:4], "big")
                result["auth_type_code"] = code
                result["auth_type_name"] = _AUTH_TYPE_NAMES.get(code, f"Unknown({code})")
        elif t == b"K":  # BackendKeyData
            if len(body) >= 4:
                result["process_id"] = int.from_bytes(body[0:4], "big")
        elif t == b"E":  # ErrorResponse
            fields = oracle_parse_error_fields(body)
            message = fields.get("M") or fields.get("C") or ""
            result["errors"].append({"message": message, "fields": fields})
        elif t == b"N":  # NoticeResponse
            fields = oracle_parse_error_fields(body)
            message = fields.get("M") or fields.get("C") or ""
            result["notices"].append({"message": message, "fields": fields})

        pos = body_end

    return result


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class StartupResponseCase(NamedTuple):
    data: bytes
    desc: str


def build_parameter_status(name: str, value: str) -> bytes:
    """Build a ParameterStatus ('S') message."""
    body = name.encode("utf-8") + b"\x00" + value.encode("utf-8") + b"\x00"
    length = 4 + len(body)
    return b"S" + length.to_bytes(4, "big") + body


def build_authentication(code: int) -> bytes:
    """Build an Authentication ('R') message."""
    body = code.to_bytes(4, "big")
    length = 4 + len(body)
    return b"R" + length.to_bytes(4, "big") + body


def build_backend_key_data(pid: int) -> bytes:
    """Build a BackendKeyData ('K') message."""
    body = pid.to_bytes(4, "big")
    length = 4 + len(body)
    return b"K" + length.to_bytes(4, "big") + body


def build_error_response(message: str) -> bytes:
    """Build an ErrorResponse ('E') message."""
    body = b"M" + message.encode("utf-8") + b"\x00\x00"
    length = 4 + len(body)
    return b"E" + length.to_bytes(4, "big") + body


def build_notice_response(message: str) -> bytes:
    """Build a NoticeResponse ('N') message."""
    body = b"M" + message.encode("utf-8") + b"\x00\x00"
    length = 4 + len(body)
    return b"N" + length.to_bytes(4, "big") + body


def generate_startup_response_inputs() -> list[StartupResponseCase]:
    """Generate a comprehensive matrix of PostgreSQL startup response packets."""
    cases: list[StartupResponseCase] = []

    # Valid response with all message types
    parts = []
    parts.append(build_parameter_status("server_version", "16.2"))
    parts.append(build_parameter_status("server_encoding", "UTF8"))
    parts.append(build_parameter_status("client_encoding", "UTF8"))
    parts.append(build_parameter_status("application_name", "ethscan"))
    parts.append(build_authentication(0))  # Ok
    parts.append(build_backend_key_data(12345))
    parts.append(build_ready_for_query())
    cases.append(StartupResponseCase(b"".join(parts), "valid_full_response"))

    # Minimal response (just ReadyForQuery)
    cases.append(StartupResponseCase(build_ready_for_query(), "minimal_ready_for_query"))

    # Version variations
    for version in ["16.2", "15.5", "14.10", "13.13", "12.17", "11.22", "10.23", "9.6.24", "8.4.22"]:
        parts = [build_parameter_status("server_version", version), build_ready_for_query()]
        cases.append(StartupResponseCase(b"".join(parts), f"version_{version.replace('.', '_')}"))

    # Authentication type variations
    for auth_code, auth_name in _AUTH_TYPE_NAMES.items():
        parts = [build_authentication(auth_code), build_ready_for_query()]
        cases.append(StartupResponseCase(b"".join(parts), f"auth_{auth_name.lower()}"))

    # Additional auth codes not in the map
    for auth_code in [8, 9, 14, 15, 100, 255]:
        parts = [build_authentication(auth_code), build_ready_for_query()]
        cases.append(StartupResponseCase(b"".join(parts), f"auth_unknown_{auth_code}"))

    # Process ID variations
    for pid in [0, 1, 42, 12345, 0xFFFFFFFF]:
        parts = [build_backend_key_data(pid), build_ready_for_query()]
        cases.append(StartupResponseCase(b"".join(parts), f"pid_{pid}"))

    # Multiple ParameterStatus messages
    params = [
        ("server_version", "16.0"),
        ("server_encoding", "UTF8"),
        ("client_encoding", "LATIN1"),
        ("DateStyle", "ISO, MDY"),
        ("integer_datetimes", "on"),
        ("IntervalStyle", "postgres"),
        ("TimeZone", "UTC"),
        ("application_name", "ethscan"),
        ("custom_param", "custom_value"),
    ]
    parts = [build_parameter_status(k, v) for k, v in params]
    parts.append(build_ready_for_query())
    cases.append(StartupResponseCase(b"".join(parts), "many_parameters"))

    # ErrorResponse
    parts = [build_error_response("FATAL:  database \"test\" does not exist"), build_ready_for_query()]
    cases.append(StartupResponseCase(b"".join(parts), "error_response"))

    # NoticeResponse
    parts = [build_notice_response("NOTICE:  extension \"uuid-ossp\" already exists"), build_ready_for_query()]
    cases.append(StartupResponseCase(b"".join(parts), "notice_response"))

    # Short responses (should error)
    for length in [0, 1, 2, 3, 4, 5]:
        short = b"\x00" * length
        cases.append(StartupResponseCase(short, f"short_{length}_bytes"))

    # Hostile: oversized
    oversized = build_parameter_status("server_version", "16.2") + b"\x00" * 1000
    cases.append(StartupResponseCase(oversized, "oversized_with_garbage"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(200):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(StartupResponseCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(StartupResponseCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(StartupResponseCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(StartupResponseCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(StartupResponseCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    # Hostile: truncated length field
    truncated = b"S" + b"\x00\x00\x00\x02" + b"a\x00"  # length=2 but body only 2 bytes
    cases.append(StartupResponseCase(truncated, "truncated_length_field"))

    # Hostile: length field says more than available
    malicious = b"S" + b"\x00\x00\x01\x00" + b"a\x00"  # length=256 but body tiny
    cases.append(StartupResponseCase(malicious, "length_exceeds_data"))

    # Hostile: malformed ParameterStatus (missing null terminator)
    malformed = b"S" + (4 + 3).to_bytes(4, "big") + b"abc"  # no nulls
    cases.append(StartupResponseCase(malformed, "malformed_parameter_status"))

    return cases


def build_ready_for_query() -> bytes:
    """Build a ReadyForQuery ('Z') message."""
    body = b"I"  # 'I' = idle
    length = 4 + len(body)
    return b"Z" + length.to_bytes(4, "big") + body


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _canonicalize_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Recursively canonicalize dict for order-independent comparison."""
    if not isinstance(d, dict):
        return d
    result: dict[str, Any] = {}
    for k in sorted(d.keys()):
        v = d[k]
        if isinstance(v, dict):
            result[k] = _canonicalize_dict(v)
        elif isinstance(v, list):
            result[k] = [
                _canonicalize_dict(item) if isinstance(item, dict) else item
                for item in v
            ]
        else:
            result[k] = v
    return result


def verify_build_startup_request() -> list[tuple[str, str, str]]:
    """Verify _build_startup_request against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    try:
        our_result = _build_startup_request()
        oracle_result = oracle_build_startup_request()
        if our_result != oracle_result:
            mismatches.append(("_build_startup_request", our_result.hex(), oracle_result.hex()))
    except (ValueError, TypeError, struct.error) as e:
        mismatches.append(("_build_startup_request", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_error_fields() -> list[tuple[str, str, str]]:
    """Verify _parse_error_fields against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        b"MHello\x00C123\x00\x00",
        b"MError message\x00\x00",
        b"",
        b"\x00",
        b"M\x00",
        b"MHello\x00",  # missing final null
        b"MHello\x00CWorld\x00SDetail\x00\x00",
        bytes([0, 1, 9, 10, 13, 31, 127]),
        b"M" + b"x" * 1000 + b"\x00\x00",
    ]
    for i, body in enumerate(test_cases):
        try:
            our_result = _parse_error_fields(body)
            oracle_result = oracle_parse_error_fields(body)
            our_str = str(_canonicalize_dict(our_result))
            oracle_str = str(_canonicalize_dict(oracle_result))
            if our_str != oracle_str:
                mismatches.append((f"_parse_error_fields(case_{i})", our_str, oracle_str))
        except (ValueError, TypeError, struct.error) as e:
            mismatches.append((f"_parse_error_fields(case_{i})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_startup_response() -> list[tuple[str, str, str]]:
    """Verify _parse_startup_response against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_startup_response_inputs():
        try:
            our_result = _parse_startup_response(case.data)
            oracle_result = oracle_parse_startup_response(case.data)
            our_str = str(_canonicalize_dict(our_result))
            oracle_str = str(_canonicalize_dict(oracle_result))
            if our_str != oracle_str:
                mismatches.append((f"_parse_startup_response({case.desc})", our_str, oracle_str))
        except (ValueError, TypeError, struct.error) as e:
            mismatches.append((f"_parse_startup_response({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_startup_request", verify_build_startup_request()),
        ("_parse_error_fields", verify_parse_error_fields()),
        ("_parse_startup_response", verify_parse_startup_response()),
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