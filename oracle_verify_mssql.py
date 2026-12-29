#!/usr/bin/env python3
"""Independent oracle verification for ethscan.mssql wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.mssql against
stdlib oracles (struct only) over a hostile input matrix.

Functions verified:
- _build_prelogin_request
- _parse_prelogin_response

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import struct
import sys
from typing import Any, NamedTuple

from ethscan.mssql import (
    _build_prelogin_request,
    _parse_prelogin_response,
    _OPTION_VERSION,
    _OPTION_ENCRYPTION,
    _OPTION_INSTINST,
    _OPTION_THREADID,
    _TDS_PRELOGIN,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only (struct)
# ──────────────────────────────────────────────────────────────────────────────

def oracle_build_prelogin_request(
    version: int = 0x00000000,
    encryption: bytes = b"\x00",
    instinst: bytes = b"",
    threadid: bytes = b"",
) -> bytes:
    """Oracle for _build_prelogin_request using stdlib struct only."""
    options = b""

    def add_option(opt_type: int, value: bytes) -> None:
        nonlocal options
        options += struct.pack("!BB", opt_type, len(value)) + value

    add_option(_OPTION_VERSION, struct.pack("!I", version))
    add_option(_OPTION_ENCRYPTION, encryption)
    add_option(_OPTION_INSTINST, instinst)
    add_option(_OPTION_THREADID, threadid)

    header_length = 9
    msg_len = header_length + len(options)
    header = struct.pack(
        "!BBHHBH",
        _TDS_PRELOGIN,  # Type
        0x01,           # Flags
        msg_len,        # Length
        0x0000,         # Channel ID
        0x01,           # Packet Number
        0x0000,         # Window
    )
    return header + options


def oracle_parse_prelogin_response(data: bytes) -> dict[str, Any]:
    """Oracle for _parse_prelogin_response using stdlib struct only."""
    result: dict[str, Any] = {
        "version": None,
        "encryption": None,
        "instance_name": None,
        "thread_id": None,
        "error": None,
    }
    if not data or len(data) < 9:
        result["error"] = f"Response too short: {len(data)} bytes"
        return result

    tds_type, _flags, msg_len, _channel_id, _packet_num, _window = struct.unpack(
        "!BBHHBH", data[:9]
    )

    if tds_type != _TDS_PRELOGIN:
        result["error"] = f"Expected PRELOGIN response, got type 0x{tds_type:02x}"
        return result

    payload = data[9:msg_len] if len(data) >= msg_len else data[9:]
    pos = 0
    while pos < len(payload):
        if pos + 2 > len(payload):
            break
        opt_type = payload[pos]
        opt_len = payload[pos + 1]
        pos += 2
        if pos + opt_len > len(payload):
            break
        value = payload[pos : pos + opt_len]
        pos += opt_len

        if opt_type == _OPTION_VERSION:
            if len(value) == 4:
                major = value[0]
                minor = value[1]
                build = struct.unpack("!H", value[2:4])[0]
                version_str = f"{major}.{minor}.{build}"
                result["version"] = version_str
            else:
                result["version"] = value.decode("utf-8", errors="replace")
        elif opt_type == _OPTION_ENCRYPTION:
            if len(value) >= 1:
                enc_val = value[0]
                if enc_val == 0x00:
                    result["encryption"] = "OFF"
                elif enc_val == 0x01:
                    result["encryption"] = "ON"
                elif enc_val == 0x02:
                    result["encryption"] = "REQUIRED"
                elif enc_val == 0x03:
                    result["encryption"] = "NOT SUPPORTED"
                else:
                    result["encryption"] = f"UNKNOWN({enc_val})"
            else:
                result["encryption"] = "UNKNOWN"
        elif opt_type == _OPTION_INSTINST:
            if value:
                result["instance_name"] = value.decode("utf-8", errors="replace")
            else:
                result["instance_name"] = ""
        elif opt_type == _OPTION_THREADID:
            if len(value) >= 4:
                result["thread_id"] = struct.unpack("!I", value[:4])[0]
            else:
                result["thread_id"] = None

    return result


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class PreLoginResponseCase(NamedTuple):
    data: bytes
    desc: str


def generate_prelogin_response_inputs() -> list[PreLoginResponseCase]:
    """Generate a comprehensive matrix of TDS PRELOGIN response packets."""
    cases: list[PreLoginResponseCase] = []

    # Valid responses
    options = b""
    def add_opt(opt_type: int, value: bytes) -> None:
        nonlocal options
        options += struct.pack("!BB", opt_type, len(value)) + value

    # Version: major=16, minor=0, build=0 (SQL Server 2022)
    add_opt(_OPTION_VERSION, struct.pack("!BBH", 16, 0, 0))
    # Encryption: ON
    add_opt(_OPTION_ENCRYPTION, b"\x01")
    # Instance name
    add_opt(_OPTION_INSTINST, b"MSSQLSERVER")
    # Thread ID
    add_opt(_OPTION_THREADID, struct.pack("!I", 42))

    header = struct.pack(
        "!BBHHBH",
        _TDS_PRELOGIN, 0x01,
        9 + len(options),  # msg_len
        0x0000, 0x01, 0x0000
    )
    cases.append(PreLoginResponseCase(header + options, "valid_with_all_options"))

    # Minimal valid response (only version)
    options2 = b""
    add_opt(_OPTION_VERSION, struct.pack("!BBH", 15, 0, 0))
    header2 = struct.pack(
        "!BBHHBH",
        _TDS_PRELOGIN, 0x01,
        9 + len(options2),
        0x0000, 0x01, 0x0000
    )
    cases.append(PreLoginResponseCase(header2 + options2, "minimal_version_only"))

    # Different encryption values
    for enc_val, enc_name in [(0x00, "off"), (0x01, "on"), (0x02, "required"), (0x03, "not_supported"), (0xFF, "unknown_255")]:
        opts = b""
        add_opt(_OPTION_VERSION, struct.pack("!BBH", 14, 0, 0))
        add_opt(_OPTION_ENCRYPTION, bytes([enc_val]))
        hdr = struct.pack("!BBHHBH", _TDS_PRELOGIN, 0x01, 9 + len(opts), 0x0000, 0x01, 0x0000)
        cases.append(PreLoginResponseCase(hdr + opts, f"encryption_{enc_name}"))

    # Instance name variations
    for inst_name in [b"", b"MSSQLSERVER", b"SQL2019", b"INSTANCE\x00WITHNULL", b"x" * 100]:
        opts = b""
        add_opt(_OPTION_VERSION, struct.pack("!BBH", 13, 0, 0))
        add_opt(_OPTION_INSTINST, inst_name)
        hdr = struct.pack("!BBHHBH", _TDS_PRELOGIN, 0x01, 9 + len(opts), 0x0000, 0x01, 0x0000)
        cases.append(PreLoginResponseCase(hdr + opts, f"instance_{len(inst_name)}_bytes"))

    # Thread ID variations
    for tid in [0, 1, 42, 0xFFFFFFFF]:
        opts = b""
        add_opt(_OPTION_VERSION, struct.pack("!BBH", 12, 0, 0))
        add_opt(_OPTION_THREADID, struct.pack("!I", tid))
        hdr = struct.pack("!BBHHBH", _TDS_PRELOGIN, 0x01, 9 + len(opts), 0x0000, 0x01, 0x0000)
        cases.append(PreLoginResponseCase(hdr + opts, f"threadid_{tid}"))

    # Short responses (should error)
    for length in [0, 1, 2, 5, 8]:
        short = b"\x00" * length
        cases.append(PreLoginResponseCase(short, f"short_{length}_bytes"))

    # Wrong TDS type
    wrong_type = struct.pack("!BBHHBH", 0x10, 0x01, 9, 0x0000, 0x01, 0x0000)
    cases.append(PreLoginResponseCase(wrong_type, "wrong_tds_type_0x10"))

    # Hostile: oversized
    cases.append(PreLoginResponseCase(header + options + b"\x00" * 1000, "oversized_with_garbage"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(200):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(PreLoginResponseCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(PreLoginResponseCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(PreLoginResponseCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(PreLoginResponseCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(PreLoginResponseCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    # Hostile: option with length exceeding payload
    malicious = struct.pack(
        "!BBHHBH",
        _TDS_PRELOGIN, 0x01, 20, 0x0000, 0x01, 0x0000
    ) + struct.pack("!BB", _OPTION_VERSION, 100) + b"short"
    cases.append(PreLoginResponseCase(malicious, "option_len_exceeds_payload"))

    # Hostile: truncated option
    truncated = struct.pack(
        "!BBHHBH",
        _TDS_PRELOGIN, 0x01, 15, 0x0000, 0x01, 0x0000
    ) + struct.pack("!BB", _OPTION_VERSION, 4) + b"12"
    cases.append(PreLoginResponseCase(truncated, "truncated_version_value"))

    return cases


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


def verify_build_prelogin_request() -> list[tuple[str, str, str]]:
    """Verify _build_prelogin_request against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    try:
        our_result = _build_prelogin_request()
        oracle_result = oracle_build_prelogin_request()
        if our_result != oracle_result:
            mismatches.append(("_build_prelogin_request", our_result.hex(), oracle_result.hex()))
    except (ValueError, TypeError, struct.error) as e:
        mismatches.append(("_build_prelogin_request", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_prelogin_response() -> list[tuple[str, str, str]]:
    """Verify _parse_prelogin_response against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_prelogin_response_inputs():
        try:
            our_result = _parse_prelogin_response(case.data)
            oracle_result = oracle_parse_prelogin_response(case.data)
            our_str = str(_canonicalize_dict(our_result))
            oracle_str = str(_canonicalize_dict(oracle_result))
            if our_str != oracle_str:
                mismatches.append((f"_parse_prelogin_response({case.desc})", our_str, oracle_str))
        except (ValueError, TypeError, struct.error) as e:
            mismatches.append((f"_parse_prelogin_response({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_prelogin_request", verify_build_prelogin_request()),
        ("_parse_prelogin_response", verify_parse_prelogin_response()),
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