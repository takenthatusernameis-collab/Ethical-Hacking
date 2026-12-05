#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

This script verifies the pure helpers in ethscan.fileio against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- sanitize_csv_cell (CWE-1236 formula-injection sanitizer)
- read_text
- read_lines
- load_json
- is_utf8

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

Write functions (write_text, write_json, _atomic_write, csv_writer,
SanitizingCSVWriter) perform I/O and are intentionally out of scope for
an offline oracle.
"""

from __future__ import annotations

import codecs
import json
import os
import sys
import tempfile
from typing import Any

from ethscan.fileio import (
    is_utf8,
    load_json,
    read_lines,
    read_text,
    sanitize_csv_cell,
)

# ──────────────────────────────────────────────────────────────────────────────
# Type aliases
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]

# ──────────────────────────────────────────────────────────────────────────────
# Oracle implementations using stdlib only
# ──────────────────────────────────────────────────────────────────────────────


def oracle_sanitize_csv_cell(value: object) -> object:
    """Independent re-implementation of ethscan.fileio.sanitize_csv_cell.

    Neutralises CSV formula injection (CWE-1236): string cells whose first
    character is one of = + - @ TAB CR are prefixed with a single quote unless
    they are purely numeric (float-parseable). Non-string values are unchanged.
    """
    if not isinstance(value, str) or not value:
        return value
    if value[0] in ("=", "+", "-", "@", "\t", "\r"):
        try:
            float(value)
            return value
        except ValueError:
            return "'" + value
    return value


def _make_temp_file(content: bytes) -> str:
    """Create a temporary file with the given bytes content and return its path."""
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(content)
        return f.name


def _cleanup_temp_file(path: str) -> None:
    """Remove a temporary file, ignoring errors."""
    try:
        os.unlink(path)
    except OSError:
        pass


def oracle_read_text(path: str) -> str:
    """Oracle for read_text using stdlib only."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def oracle_read_lines(path: str, *, skip_comments: bool = True) -> list[str]:
    """Oracle for read_lines using stdlib only."""
    lines: list[str] = []
    for raw_line in oracle_read_text(path).split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if skip_comments and stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def oracle_load_json(path: str) -> Any:
    """Oracle for load_json using stdlib only."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    # Guard against inputs that nest deeper than the parser can safely handle
    depth = 0
    max_depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch in "[{":
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif ch in "]}":
            if depth > 0:
                depth -= 1
    if max_depth > 1000:
        raise ValueError("the file nests too deeply to be parsed as JSON")
    try:
        return json.loads(text)
    except RecursionError as exc:
        raise ValueError(
            "the file nests too deeply to be parsed as JSON"
        ) from exc


def oracle_is_utf8(path: str) -> bool:
    """Oracle for is_utf8 using stdlib only."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except (UnicodeDecodeError, OSError):
        return False
    return True


# ──────────────────────────────────────────────────────────────────────────────
# Hostile input generators
# ──────────────────────────────────────────────────────────────────────────────


_HOSTILE_SCALARS: list[object] = [
    None,
    0,
    1,
    -7,
    3.14,
    True,
    False,
    "",
    "text",
    "=cmd",
    "+cmd",
    "-1",
    "@x",
    "\ttab",
    "\rcr",
    "a,b",
    '"quoted"',
    "line\nbreak",
    b"bytes",
    bytearray(b"ab"),
    float("nan"),
    float("inf"),
    float("-inf"),
    [],
    {},
    [1, 2],
    {"k": "v"},
]


def generate_hostile_csv_cells() -> list[object]:
    """Hostile values for sanitize_csv_cell."""
    cells: list[object] = list(_HOSTILE_SCALARS)
    cells.extend([
        "=HYPERLINK(\"http://x\")",
        "@SUM(A1:A2)",
        "=cmd|' /C calc'!A0",
        "=1+1",  # formula but also float-parseable? No, "=1+1" is not
        "-1.5",  # negative float - should pass through
        "+3.14",  # positive float - should pass through
        "3.14",  # plain float - should pass through (no trigger)
        "plain text",  # no trigger
        "=NOT_A_NUMBER",  # trigger but not float
        "\t",  # just tab
        "\r",  # just cr
        "=\nmultiline",  # trigger with newline
        "@",  # just @
        "=-inf",  # float("-inf") is parseable
        "=inf",  # float("inf") is parseable
        "=nan",  # float("nan") is parseable
    ])
    return cells


def generate_hostile_file_contents() -> list[tuple[str, bytes]]:
    """Generate (name, content) pairs for hostile file contents."""
    contents: list[tuple[str, bytes]] = [
        ("empty", b""),
        ("clean_text", b"hello\nworld\n"),
        ("utf8_text", b"caf\xc3\xa9\n"),  # valid UTF-8
        ("invalid_utf8", b"caf\xe9\n"),  # invalid UTF-8 (latin-1)
        ("invalid_utf8_multi", b"\xff\xfe not utf-8\n"),  # BOM + invalid
        ("crlf_lines", b"first\r\nsecond\rthird\n"),
        ("mixed_utf8", b"valid\n\xff\xfe\xff\nmore\n"),
        ("commented", b"# comment\n\n  \nvalid\n# another\n"),
        ("only_comments", b"# comment1\n# comment2\n"),
        ("whitespace_only", b"   \n\t\n  \n"),
        ("trailing_newline", b"line1\nline2\n"),
        ("no_newline", b"single line"),
    ]
    return contents


def generate_hostile_json_contents() -> list[tuple[str, bytes]]:
    """Generate (name, content) pairs for hostile JSON file contents."""
    contents: list[tuple[str, bytes]] = [
        ("empty", b""),
        ("valid_object", b'{"key": "value"}\n'),
        ("valid_array", b'[1, 2, 3]\n'),
        ("nested_object", b'{"a": {"b": {"c": 1}}}\n'),
        ("nested_array", b'[[1], [2]]\n'),
        ("broken_json", b"{ not json\n"),
        ("truncated_json", b'{"key": '),
        ("not_json_at_all", b"not json at all"),
        ("json_string_with_brackets", b'{"pattern": "' + b"[" * 1500 + b"{" * 1500 + b'"}\n'),
        ("json_escaped_quotes", b'{"pattern": "\\"[' * 1500 + b'\\"}\n'),
        ("stray_closer", b"]\n"),
        ("too_deep_array", b"[" * 20000 + b"]" * 20000),
        ("too_deep_object", b"{" * 20000 + b"}" * 20000),
        ("null_json", b"null\n"),
        ("number_json", b"42\n"),
        ("string_json", b'"just a string"\n'),
        ("true_json", b"true\n"),
        ("false_json", b"false\n"),
        ("unicode_json", b'{"emoji": "\xf0\x9f\x98\x80"}\n'),
    ]
    return contents


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────


def _values_equal(a: object, b: object) -> bool:
    """Compare two values, handling NaN correctly."""
    if isinstance(a, float) and isinstance(b, float):
        if a != a and b != b:  # both NaN
            return True
    return a == b


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _call_with_exception(fn, *args, **kwargs) -> tuple[Any, str | None]:
    """Call fn and return (result, error_string_or_None)."""
    try:
        return fn(*args, **kwargs), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_sanitize_csv_cell() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_csv_cells():
        ours, ours_err = _call_with_exception(sanitize_csv_cell, value)
        oracle, oracle_err = _call_with_exception(oracle_sanitize_csv_cell, value)
        if ours_err is not None or oracle_err is not None:
            # Parity: identical exceptions are a match
            if ours_err != oracle_err:
                mismatches.append((
                    "sanitize_csv_cell",
                    _short(value),
                    ours_err or str(ours),
                    oracle_err or str(oracle),
                ))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append((
                "sanitize_csv_cell",
                _short(value),
                str(ours),
                str(oracle),
            ))
    return mismatches


def verify_read_text() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in generate_hostile_file_contents():
        path = _make_temp_file(content)
        try:
            ours, ours_err = _call_with_exception(read_text, path)
            oracle, oracle_err = _call_with_exception(oracle_read_text, path)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append((
                        "read_text",
                        f"{name}: {_short(content)}",
                        ours_err or str(ours),
                        oracle_err or str(oracle),
                    ))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append((
                    "read_text",
                    f"{name}: {_short(content)}",
                    str(ours),
                    str(oracle),
                ))
        finally:
            _cleanup_temp_file(path)
    return mismatches


def verify_read_lines() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in generate_hostile_file_contents():
        path = _make_temp_file(content)
        try:
            # Test with skip_comments=True (default)
            ours, ours_err = _call_with_exception(read_lines, path)
            oracle, oracle_err = _call_with_exception(oracle_read_lines, path)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append((
                        "read_lines",
                        f"{name}: {_short(content)}",
                        ours_err or str(ours),
                        oracle_err or str(oracle),
                    ))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append((
                    "read_lines",
                    f"{name}: {_short(content)}",
                    str(ours),
                    str(oracle),
                ))

            # Test with skip_comments=False
            ours, ours_err = _call_with_exception(read_lines, path, skip_comments=False)
            oracle, oracle_err = _call_with_exception(oracle_read_lines, path, skip_comments=False)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append((
                        "read_lines (skip_comments=False)",
                        f"{name}: {_short(content)}",
                        ours_err or str(ours),
                        oracle_err or str(oracle),
                    ))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append((
                    "read_lines (skip_comments=False)",
                    f"{name}: {_short(content)}",
                    str(ours),
                    str(oracle),
                ))
        finally:
            _cleanup_temp_file(path)
    return mismatches


def verify_load_json() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in generate_hostile_json_contents():
        path = _make_temp_file(content)
        try:
            ours, ours_err = _call_with_exception(load_json, path)
            oracle, oracle_err = _call_with_exception(oracle_load_json, path)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match
                if ours_err != oracle_err:
                    mismatches.append((
                        "load_json",
                        f"{name}: {_short(content)}",
                        ours_err or str(ours),
                        oracle_err or str(oracle),
                    ))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append((
                    "load_json",
                    f"{name}: {_short(content)}",
                    str(ours),
                    str(oracle),
                ))
        finally:
            _cleanup_temp_file(path)
    return mismatches


def verify_is_utf8() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for name, content in generate_hostile_file_contents():
        path = _make_temp_file(content)
        try:
            ours, ours_err = _call_with_exception(is_utf8, path)
            oracle, oracle_err = _call_with_exception(oracle_is_utf8, path)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append((
                        "is_utf8",
                        f"{name}: {_short(content)}",
                        ours_err or str(ours),
                        oracle_err or str(oracle),
                    ))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append((
                    "is_utf8",
                    f"{name}: {_short(content)}",
                    str(ours),
                    str(oracle),
                ))
        finally:
            _cleanup_temp_file(path)
    return mismatches


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────


def main() -> int:
    """Run all verifications. Returns 0 on success, 1 on mismatch."""
    all_mismatches: list[_MISMATCH] = []

    print("Verifying sanitize_csv_cell...", file=sys.stderr)
    mismatches = verify_sanitize_csv_cell()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying read_text...", file=sys.stderr)
    mismatches = verify_read_text()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying read_lines...", file=sys.stderr)
    mismatches = verify_read_lines()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying load_json...", file=sys.stderr)
    mismatches = verify_load_json()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying is_utf8...", file=sys.stderr)
    mismatches = verify_is_utf8()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    if all_mismatches:
        print(f"\n=== TOTAL MISMATCHES: {len(all_mismatches)} ===", file=sys.stderr)
        for func, inp, ours, oracle in all_mismatches[:20]:
            print(f"  {func}({inp}) => ours={ours!r}, oracle={oracle!r}", file=sys.stderr)
        if len(all_mismatches) > 20:
            print(f"  ... and {len(all_mismatches) - 20} more", file=sys.stderr)
        return 1

    total = (
        len(generate_hostile_csv_cells())
        + len(generate_hostile_file_contents()) * 2  # read_text + read_lines (2 modes)
        + len(generate_hostile_json_contents())
        + len(generate_hostile_file_contents())  # is_utf8
    )
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())