#!/usr/bin/env python3
"""Independent oracle verification for ethscan.memcached wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.memcached against
stdlib oracles over a hostile input matrix.

Functions verified:
- _build_memcached_request
- _parse_version_response
- _parse_stats_response
- _coerce_int

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import sys
from typing import Any, NamedTuple

from ethscan.memcached import (
    _build_memcached_request,
    _parse_stats_response,
    _parse_version_response,
    _coerce_int,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

def oracle_build_memcached_request(command: str) -> bytes:
    """Oracle for _build_memcached_request using stdlib only."""
    return command.rstrip("\r\n").encode("utf-8") + b"\r\n"


def oracle_parse_version_response(data: bytes | None) -> str | None:
    """Oracle for _parse_version_response using stdlib only."""
    if not data:
        return None
    text = data.decode("utf-8", errors="replace")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("VERSION "):
            return line[len("VERSION "):].strip()
        if line.startswith("VERSION\t"):
            return line[len("VERSION\t"):].strip()
        # tolerate a bare version token on its own line
        if line and line[0].isdigit():
            return line
    return None


def oracle_parse_stats_response(data: bytes | None) -> dict[str, str]:
    """Oracle for _parse_stats_response using stdlib only."""
    stats: dict[str, str] = {}
    if not data:
        return stats
    text = data.decode("utf-8", errors="replace")
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line == "END":
            break
        if line.startswith("STAT "):
            body = line[len("STAT "):]
            parts = body.split(None, 1)
            if len(parts) == 2:
                stats[parts[0].strip()] = parts[1].strip()
            elif len(parts) == 1:
                stats[parts[0].strip()] = ""
        elif line.startswith("STAT\t"):
            body = line[len("STAT\t"):]
            parts = body.split(None, 1)
            if len(parts) == 2:
                stats[parts[0].strip()] = parts[1].strip()
            elif len(parts) == 1:
                stats[parts[0].strip()] = ""
    return stats


def oracle_coerce_int(value: str) -> int | None:
    """Oracle for _coerce_int using stdlib only."""
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class MemcachedCase(NamedTuple):
    data: bytes
    desc: str


def generate_build_request_inputs() -> list[tuple[str, str]]:
    """Generate inputs for _build_memcached_request."""
    cases: list[tuple[str, str]] = []
    cases.append(("version", "version"))
    cases.append(("stats", "stats"))
    cases.append(("version\r\n", "version_with_crlf"))
    cases.append(("stats\r\n", "stats_with_crlf"))
    cases.append(("get mykey", "get_command"))
    cases.append(("set mykey 0 0 5\r\nhello", "set_command"))
    cases.append(("VERSION", "uppercase"))
    cases.append(("", "empty"))
    cases.append(("  version  ", "with_spaces"))
    cases.append(("stats\r\n\r\n", "double_crlf"))
    cases.append(("command with spaces and\ttabs", "spaces_tabs"))
    cases.append(("unicode café 🎉", "unicode"))
    return cases


def generate_version_response_inputs() -> list[MemcachedCase]:
    """Generate version response test cases."""
    cases: list[MemcachedCase] = []
    cases.append(MemcachedCase(b"VERSION 1.6.0\r\n", "standard"))
    cases.append(MemcachedCase(b"VERSION\t1.5.22\r\n", "tab_separator"))
    cases.append(MemcachedCase(b"1.6.0\r\n", "bare_version"))
    cases.append(MemcachedCase(b"VERSION 1.6.0\r\nEND\r\n", "with_end"))
    cases.append(MemcachedCase(b"VERSION 1.6.0-beta\r\n", "beta_version"))
    cases.append(MemcachedCase(b"VERSION 1.6.0-rc1\r\n", "rc_version"))
    cases.append(MemcachedCase(b"VERSION 1.6.0\r", "cr_only"))
    cases.append(MemcachedCase(b"VERSION 1.6.0\n", "lf_only"))
    cases.append(MemcachedCase(b"VERSION 1.6.0", "no_newline"))
    cases.append(MemcachedCase(b"", "empty"))
    cases.append(MemcachedCase(b"ERROR\r\n", "error_response"))
    cases.append(MemcachedCase(b"CLIENT_ERROR bad command\r\n", "client_error"))
    cases.append(MemcachedCase(b"SERVER_ERROR out of memory\r\n", "server_error"))
    cases.append(MemcachedCase(b"VERSION 1.6.0\r\nVERSION 1.5.0\r\n", "multiple_versions"))
    cases.append(MemcachedCase(b"  VERSION 1.6.0  \r\n", "with_spaces"))
    cases.append(MemcachedCase(b"VERSION 1.6.0\r\nEND", "end_no_newline"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(100):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(MemcachedCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(MemcachedCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(MemcachedCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(MemcachedCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(MemcachedCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    return cases


def generate_stats_response_inputs() -> list[MemcachedCase]:
    """Generate stats response test cases."""
    cases: list[MemcachedCase] = []

    # Standard stats response
    standard = (
        b"STAT pid 12345\r\n"
        b"STAT uptime 3600\r\n"
        b"STAT time 1700000000\r\n"
        b"STAT version 1.6.0\r\n"
        b"STAT bytes 1048576\r\n"
        b"STAT limit_maxbytes 67108864\r\n"
        b"STAT curr_connections 10\r\n"
        b"STAT total_connections 1000\r\n"
        b"STAT accepting_conns 1\r\n"
        b"STAT cmd_get 5000\r\n"
        b"STAT cmd_set 3000\r\n"
        b"STAT get_hits 4500\r\n"
        b"STAT get_misses 500\r\n"
        b"STAT evictions 0\r\n"
        b"STAT bytes_read 1000000\r\n"
        b"STAT bytes_written 2000000\r\n"
        b"STAT connection_structures 15\r\n"
        b"END\r\n"
    )
    cases.append(MemcachedCase(standard, "standard"))

    # Minimal stats
    cases.append(MemcachedCase(b"STAT pid 0\r\nEND\r\n", "minimal"))
    cases.append(MemcachedCase(b"END\r\n", "only_end"))
    cases.append(MemcachedCase(b"", "empty"))

    # With tabs
    cases.append(MemcachedCase(b"STAT\tpid\t12345\r\nEND\r\n", "tab_separator"))
    cases.append(MemcachedCase(b"STAT pid 12345\r\nSTAT\tuptime\t3600\r\nEND\r\n", "mixed_separators"))

    # Single stat line (no value)
    cases.append(MemcachedCase(b"STAT pid\r\nEND\r\n", "stat_no_value"))

    # Missing END
    cases.append(MemcachedCase(b"STAT pid 12345\r\nSTAT uptime 3600\r\n", "missing_end"))

    # Truncated
    cases.append(MemcachedCase(b"STAT pid 12345\r\nSTAT uptime", "truncated"))

    # Malformed
    cases.append(MemcachedCase(b"NOTSTAT pid 12345\r\nEND\r\n", "not_stat"))
    cases.append(MemcachedCase(b"STAT\r\nEND\r\n", "stat_no_key"))
    cases.append(MemcachedCase(b"STAT pid 12345 extra\r\nEND\r\n", "stat_extra_field"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(100):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(MemcachedCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(MemcachedCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(MemcachedCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(MemcachedCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(MemcachedCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    # Very large values
    large_val = b"x" * 10000
    cases.append(MemcachedCase(b"STAT large_key " + large_val + b"\r\nEND\r\n", "large_value"))

    return cases


def generate_coerce_int_inputs() -> list[tuple[str, str]]:
    """Generate inputs for _coerce_int."""
    cases: list[tuple[str, str]] = []
    cases.append(("123", "positive"))
    cases.append(("-42", "negative"))
    cases.append(("0", "zero"))
    cases.append(("000123", "leading_zeros"))
    cases.append(("2147483647", "int32_max"))
    cases.append(("-2147483648", "int32_min"))
    cases.append(("9223372036854775807", "int64_max"))
    cases.append(("-9223372036854775808", "int64_min"))
    cases.append(("18446744073709551615", "uint64_max"))
    cases.append(("", "empty"))
    cases.append(("abc", "non_numeric"))
    cases.append(("12.34", "float"))
    cases.append(("123abc", "mixed"))
    cases.append((" 123 ", "with_spaces"))
    cases.append(("0xFF", "hex"))
    cases.append(("0b1010", "binary"))
    cases.append(("inf", "inf_string"))
    cases.append(("nan", "nan_string"))
    cases.append(("\x00", "null_char"))
    cases.append(("\u0000", "unicode_null"))
    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _canonicalize_dict(d: dict[str, str]) -> dict[str, str]:
    """Canonicalize dict for comparison."""
    return {k: d[k] for k in sorted(d.keys())}


def verify_build_memcached_request() -> list[tuple[str, str, str]]:
    """Verify _build_memcached_request against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for cmd, desc in generate_build_request_inputs():
        try:
            our_result = _build_memcached_request(cmd)
            oracle_result = oracle_build_memcached_request(cmd)
            if our_result != oracle_result:
                mismatches.append((f"_build_memcached_request({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError, UnicodeEncodeError) as e:
            mismatches.append((f"_build_memcached_request({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_version_response() -> list[tuple[str, str, str]]:
    """Verify _parse_version_response against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_version_response_inputs():
        try:
            our_result = _parse_version_response(case.data)
            oracle_result = oracle_parse_version_response(case.data)
            if our_result != oracle_result:
                mismatches.append((f"_parse_version_response({case.desc})", repr(our_result), repr(oracle_result)))
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            mismatches.append((f"_parse_version_response({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_stats_response() -> list[tuple[str, str, str]]:
    """Verify _parse_stats_response against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_stats_response_inputs():
        try:
            our_result = _parse_stats_response(case.data)
            oracle_result = oracle_parse_stats_response(case.data)
            if _canonicalize_dict(our_result) != _canonicalize_dict(oracle_result):
                mismatches.append((f"_parse_stats_response({case.desc})", str(_canonicalize_dict(our_result)), str(_canonicalize_dict(oracle_result))))
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            mismatches.append((f"_parse_stats_response({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_coerce_int() -> list[tuple[str, str, str]]:
    """Verify _coerce_int against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for value, desc in generate_coerce_int_inputs():
        try:
            our_result = _coerce_int(value)
            oracle_result = oracle_coerce_int(value)
            if our_result != oracle_result:
                mismatches.append((f"_coerce_int({desc})", repr(our_result), repr(oracle_result)))
        except (ValueError, TypeError, OverflowError) as e:
            mismatches.append((f"_coerce_int({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_memcached_request", verify_build_memcached_request()),
        ("_parse_version_response", verify_parse_version_response()),
        ("_parse_stats_response", verify_parse_stats_response()),
        ("_coerce_int", verify_coerce_int()),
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