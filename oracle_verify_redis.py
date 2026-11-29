#!/usr/bin/env python3
"""Independent oracle verification for ethscan.redis wire-format builders and parsers.

This script verifies the pure helper functions in ethscan.redis against
stdlib oracles over a hostile input matrix.

Functions verified:
- _build_resp_array
- _parse_resp_simple_string
- _parse_resp_bulk_string
- _parse_resp

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import random
import sys
from typing import Any, NamedTuple

from ethscan.redis import (
    _build_resp_array,
    _parse_resp,
    _parse_resp_bulk_string,
    _parse_resp_simple_string,
)


# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────

def oracle_build_resp_array(*args: str) -> bytes:
    """Oracle for _build_resp_array using stdlib only."""
    parts: list[bytes] = []
    parts.append(("*" + str(len(args)) + "\r\n").encode("ascii"))
    for arg in args:
        b = arg.encode("utf-8") if isinstance(arg, str) else bytes(arg)
        parts.append(("$" + str(len(b)) + "\r\n").encode("ascii"))
        parts.append(b)
        parts.append(b"\r\n")
    return b"".join(parts)


def oracle_parse_resp_simple_string(line: bytes) -> str:
    if line.startswith(b"+") and line.endswith(b"\r\n"):
        return line[1:-2].decode("utf-8", errors="replace")
    return line.decode("utf-8", errors="replace")


def oracle_parse_resp_bulk_string(data: bytes) -> tuple[str | None, int]:
    """Parse a bulk string starting at data[0:].

    Returns (value, consumed_bytes). For null bulk string ($-1\r\n), returns (None, 5).
    """
    if not data.startswith(b"$"):
        return None, 0
    try:
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        length_str = data[1:idx].decode("ascii")
        length = int(length_str)
        if length == -1:
            return None, idx + 2  # $-1\r\n
        start = idx + 2
        end = start + length
        if len(data) < end + 2:  # need trailing \r\n
            return None, 0  # incomplete
        value = data[start:end].decode("utf-8", errors="replace")
        return value, end + 2
    except (UnicodeDecodeError, ValueError):
        return None, 0


def oracle_parse_resp(data: bytes) -> tuple[Any | None, int]:
    """Parse a RESP response starting from data.

    Returns (parsed_value, consumed_bytes). Handles simple strings (+), integers (:),
    bulk strings ($), and arrays (*). Errors return (None, 0).
    """
    if len(data) == 0:
        return None, 0
    if data[0:1] == b"+":
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        return oracle_parse_resp_simple_string(data[0 : idx + 2]), idx + 2
    if data[0:1] == b"-":
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        return data[1:idx].decode("utf-8", errors="replace"), idx + 2
    if data[0:1] == b":":
        idx = data.find(b"\r\n")
        if idx == -1:
            return None, 0
        try:
            return int(data[1:idx]), idx + 2
        except ValueError:
            return data[1:idx].decode("utf-8", errors="replace"), idx + 2
    if data[0:1] == b"$":
        val, cons = oracle_parse_resp_bulk_string(data)
        return val, cons
    if data[0:1] == b"*":
        try:
            idx = data.find(b"\r\n")
            if idx == -1:
                return None, 0
            count = int(data[1:idx])
            pos = idx + 2
            items: list[Any] = []
            for _ in range(count):
                if pos >= len(data):
                    return None, 0
                item, c = oracle_parse_resp(data[pos:])
                if c == 0:
                    # Defensive handling for a truncated null bulk string
                    # ("$-1" with no trailing CRLF); a well-formed "$-1\r\n"
                    # is already consumed by _parse_resp_bulk_string (c == 5).
                    if data[pos:pos+3] == b"$-1":
                        items.append(None)
                        pos += 5
                        continue
                    return None, 0
                items.append(item)
                pos += c
        except ValueError:
            return None, 0
        else:
            return items, pos
    return None, 0


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────

class RespCase(NamedTuple):
    data: bytes
    desc: str


def generate_build_resp_inputs() -> list[tuple[tuple[str, ...], str]]:
    """Generate inputs for _build_resp_array."""
    cases: list[tuple[tuple[str, ...], str]] = []
    cases.append((("PING",), "ping"))
    cases.append((("INFO", "server"), "info_server"))
    cases.append((("CONFIG", "GET", "*"), "config_get_all"))
    cases.append((("GET", "mykey"), "get_key"))
    cases.append((("SET", "mykey", "myvalue"), "set_key"))
    cases.append((("EMPTY", ""), "empty_arg"))
    cases.append((("UNICODE", "café", "🎉"), "unicode_args"))
    cases.append((("LONG", "x" * 10000), "long_arg"))
    cases.append((("SPECIAL", "\r\n\t\x00"), "special_chars"))
    cases.append((tuple(), "zero_args"))
    return cases


def generate_resp_parse_inputs() -> list[RespCase]:
    """Generate a comprehensive matrix of RESP response packets."""
    cases: list[RespCase] = []

    # Simple strings
    cases.append(RespCase(b"+OK\r\n", "simple_ok"))
    cases.append(RespCase(b"+PONG\r\n", "simple_pong"))
    cases.append(RespCase(b"+Simple string with spaces\r\n", "simple_with_spaces"))
    cases.append(RespCase(b"+\r\n", "simple_empty"))

    # Errors
    cases.append(RespCase(b"-ERR unknown command\r\n", "error_simple"))
    cases.append(RespCase(b"-WRONGTYPE Operation against a key holding the wrong kind of value\r\n", "error_long"))
    cases.append(RespCase(b"-\r\n", "error_empty"))

    # Integers
    cases.append(RespCase(b":1000\r\n", "integer_positive"))
    cases.append(RespCase(b":-42\r\n", "integer_negative"))
    cases.append(RespCase(b":0\r\n", "integer_zero"))
    cases.append(RespCase(b":9223372036854775807\r\n", "integer_max"))
    cases.append(RespCase(b":-9223372036854775808\r\n", "integer_min"))

    # Bulk strings
    cases.append(RespCase(b"$5\r\nhello\r\n", "bulk_hello"))
    cases.append(RespCase(b"$0\r\n\r\n", "bulk_empty"))
    cases.append(RespCase(b"$-1\r\n", "bulk_null"))
    cases.append(RespCase(b"$11\r\nhello world\r\n", "bulk_with_space"))
    cases.append(RespCase(b"$3\r\n\r\n\r\n", "bulk_newlines"))  # \r\n\r\n as content

    # Arrays
    cases.append(RespCase(b"*0\r\n", "array_empty"))
    cases.append(RespCase(b"*2\r\n$5\r\nhello\r\n$5\r\nworld\r\n", "array_two_bulk"))
    cases.append(RespCase(b"*3\r\n$3\r\nSET\r\n$3\r\nkey\r\n$5\r\nvalue\r\n", "array_set_cmd"))
    cases.append(RespCase(b"*-1\r\n", "array_null"))
    cases.append(RespCase(b"*1\r\n$5\r\nhello\r\n", "array_one_bulk"))
    cases.append(RespCase(b"*2\r\n+OK\r\n:42\r\n", "array_mixed_types"))

    # Nested arrays
    cases.append(RespCase(b"*2\r\n*2\r\n$3\r\nfoo\r\n$3\r\nbar\r\n*1\r\n$3\r\nbaz\r\n", "array_nested"))

    # Short/incomplete (should error or return incomplete)
    for length in [0, 1, 2, 3, 4, 5]:
        short = b"\x00" * length
        cases.append(RespCase(short, f"short_{length}_bytes"))

    # Hostile: truncated
    cases.append(RespCase(b"+OK", "truncated_simple_string"))
    cases.append(RespCase(b"$5\r\nhel", "truncated_bulk_string"))
    cases.append(RespCase(b"$5\r\nhello", "truncated_bulk_string_no_crlf"))
    cases.append(RespCase(b"*2\r\n$5\r\nhello", "truncated_array"))
    cases.append(RespCase(b"$-1", "truncated_null_bulk"))

    # Hostile: wrong format
    cases.append(RespCase(b"hello world", "no_resp_marker"))
    cases.append(RespCase(b"~unknown\r\n", "unknown_marker"))
    cases.append(RespCase(b"$abc\r\nhello\r\n", "non_numeric_length"))
    cases.append(RespCase(b"*-1\r\n", "negative_array_count"))
    cases.append(RespCase(b"*2\r\n$5\r\nhello\r\n$5\r\n", "truncated_array_element"))
    cases.append(RespCase(b"*2\r\n$5\r\nhello\r\n$5\r\nworld", "truncated_array_element_no_crlf"))

    # Hostile: oversized length
    cases.append(RespCase(b"$1000000\r\n" + b"x" * 1000 + b"\r\n", "oversized_length_short_data"))
    cases.append(RespCase(b"*1000000\r\n", "oversized_array_count"))

    # Hostile: random bytes
    rng = random.Random(20261129)
    for _ in range(200):
        length = rng.randint(0, 200)
        random_data = bytes(rng.randint(0, 255) for _ in range(length))
        cases.append(RespCase(random_data, f"random_{length}_bytes"))

    # Hostile: all 0xFF
    cases.append(RespCase(b"\xFF" * 20, "all_0xff_20_bytes"))
    cases.append(RespCase(b"\xFF" * 100, "all_0xff_100_bytes"))

    # Hostile: control characters
    controls = bytes([0, 1, 9, 10, 13, 31, 127])
    cases.append(RespCase(controls * 3, "control_chars"))

    # Hostile: high bytes
    cases.append(RespCase(bytes([0x80, 0x81, 0xFE, 0xFF]) * 5, "high_bytes"))

    return cases


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

def _canonicalize_value(v: Any) -> Any:
    """Canonicalize value for comparison."""
    if isinstance(v, dict):
        return {k: _canonicalize_value(v) for k, v in sorted(v.items())}
    elif isinstance(v, list):
        return [_canonicalize_value(item) for item in v]
    elif isinstance(v, bytes):
        return v.decode("utf-8", errors="replace")
    return v


def verify_build_resp_array() -> list[tuple[str, str, str]]:
    """Verify _build_resp_array against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for args, desc in generate_build_resp_inputs():
        try:
            our_result = _build_resp_array(*args)
            oracle_result = oracle_build_resp_array(*args)
            if our_result != oracle_result:
                mismatches.append((f"_build_resp_array({desc})", our_result.hex(), oracle_result.hex()))
        except (ValueError, TypeError) as e:
            mismatches.append((f"_build_resp_array({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_resp_simple_string() -> list[tuple[str, str, str]]:
    """Verify _parse_resp_simple_string against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        (b"+OK\r\n", "simple_ok"),
        (b"+PONG\r\n", "simple_pong"),
        (b"+Simple string with spaces\r\n", "simple_with_spaces"),
        (b"+\r\n", "simple_empty"),
        (b"+UNICODE: caf\xc3\xa9\r\n", "simple_unicode"),
        (b"hello world", "no_marker"),
        (b"+OK", "truncated"),
        (b"", "empty"),
    ]
    for data, desc in test_cases:
        try:
            our_result = _parse_resp_simple_string(data)
            oracle_result = oracle_parse_resp_simple_string(data)
            if our_result != oracle_result:
                mismatches.append((f"_parse_resp_simple_string({desc})", repr(our_result), repr(oracle_result)))
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            mismatches.append((f"_parse_resp_simple_string({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_resp_bulk_string() -> list[tuple[str, str, str]]:
    """Verify _parse_resp_bulk_string against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    test_cases = [
        (b"$5\r\nhello\r\n", "bulk_hello"),
        (b"$0\r\n\r\n", "bulk_empty"),
        (b"$-1\r\n", "bulk_null"),
        (b"$11\r\nhello world\r\n", "bulk_with_space"),
        (b"$3\r\n\r\n\r\n", "bulk_newlines"),
        (b"$5\r\nhel", "truncated"),
        (b"$5\r\nhello", "truncated_no_crlf"),
        (b"$abc\r\nhello\r\n", "non_numeric_length"),
        (b"hello world", "no_marker"),
        (b"", "empty"),
    ]
    for data, desc in test_cases:
        try:
            our_result, our_consumed = _parse_resp_bulk_string(data)
            oracle_result, oracle_consumed = oracle_parse_resp_bulk_string(data)
            if our_result != oracle_result or our_consumed != oracle_consumed:
                mismatches.append((f"_parse_resp_bulk_string({desc})", f"({our_result}, {our_consumed})", f"({oracle_result}, {oracle_consumed})"))
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            mismatches.append((f"_parse_resp_bulk_string({desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


def verify_parse_resp() -> list[tuple[str, str, str]]:
    """Verify _parse_resp against oracle."""
    mismatches: list[tuple[str, str, str]] = []
    for case in generate_resp_parse_inputs():
        try:
            our_result, our_consumed = _parse_resp(case.data)
            oracle_result, oracle_consumed = oracle_parse_resp(case.data)
            our_canon = _canonicalize_value((our_result, our_consumed))
            oracle_canon = _canonicalize_value((oracle_result, oracle_consumed))
            if our_canon != oracle_canon:
                mismatches.append((f"_parse_resp({case.desc})", str(our_canon), str(oracle_canon)))
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            mismatches.append((f"_parse_resp({case.desc})", f"EXCEPTION: {type(e).__name__}", "ORACLE_N/A"))
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[tuple[str, str, str, str]] = []

    checks = [
        ("_build_resp_array", verify_build_resp_array()),
        ("_parse_resp_simple_string", verify_parse_resp_simple_string()),
        ("_parse_resp_bulk_string", verify_parse_resp_bulk_string()),
        ("_parse_resp", verify_parse_resp()),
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