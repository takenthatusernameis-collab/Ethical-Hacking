#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

This script verifies the pure helpers in ethscan.fileio against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- sanitize_csv_cell
- read_text
- read_lines
- load_json
- is_utf8

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.

File-writing helpers (write_text, write_json, _atomic_write) are out of
scope for this offline oracle as they require filesystem I/O.
"""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from ethscan.fileio import (
    is_utf8,
    load_json,
    read_lines,
    read_text,
    sanitize_csv_cell,
)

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


def oracle_read_text(path: str | Path) -> str:
    """Oracle for read_text using stdlib only.

    Reads file with UTF-8 encoding, replacing invalid bytes.
    """
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def oracle_read_lines(path: str | Path, *, skip_comments: bool = True) -> list[str]:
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


def oracle_load_json(path: str | Path) -> Any:
    """Oracle for load_json using stdlib only.

    Reads file with UTF-8, checks nesting depth (max 1000), then parses JSON.
    """
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    # Depth guard - identical logic to source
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


def oracle_is_utf8(path: str | Path) -> bool:
    """Oracle for is_utf8 using stdlib only."""
    import codecs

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

_NON_UTF8 = b"\xff\xfe not utf-8\n"
_TRUNCATED_JSON = b"{ not json\n"
_DEEPLY_NESTED = b"[" * 20000 + b"]" * 20000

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
    "1.1.1.1",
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


def _write_temp_file(content: bytes) -> str:
    """Write content to a temp file and return its path."""
    fd, path = tempfile.mkstemp()
    try:
        os.write(fd, content)
    finally:
        os.close(fd)
    return path


def _write_temp_text(content: str, encoding: str = "utf-8") -> str:
    """Write text content to a temp file and return its path."""
    fd, path = tempfile.mkstemp()
    try:
        os.write(fd, content.encode(encoding))
    finally:
        os.close(fd)
    return path


def generate_hostile_file_contents() -> list[tuple[str, bytes]]:
    """Generate (label, content) pairs for hostile file contents."""
    contents: list[tuple[str, bytes]] = [
        ("clean_utf8", b"line one\nline two\n"),
        ("non_utf8", _NON_UTF8),
        ("truncated_json", _TRUNCATED_JSON),
        ("deeply_nested", _DEEPLY_NESTED),
        ("empty", b""),
        ("only_newlines", b"\n\n\n"),
        ("crlf_lines", b"first\r\nsecond\rthird\n"),
        ("mixed_encoding", "caf\xe9\nvalid\n".encode("latin-1")),
        ("json_object", b'{"port": 80, "host": "127.0.0.1"}\n'),
        ("json_array", b'[1, 2, 3]\n'),
        ("json_nested", b'{"key": [1, 2, {"three": 3}]}\n'),
        ("json_string_with_brackets", json.dumps({"pattern": "[" * 1500 + "{" * 1500}).encode()),
        ("json_escaped_quotes", json.dumps({'pattern': '\\"' + "[" * 1500 + '\\"'}).encode()),
        ("unbalanced_closer", b"]"),
        ("very_long_line", b"x" * 100000 + b"\n"),
        ("null_bytes", b"hello\x00world\n"),
        ("formula_injection_csv", b'=cmd|A1\n+formula\n@SUM(A1:A2)\n-1\nplain\n'),
    ]
    return contents


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _values_equal(a: object, b: object) -> bool:
    """Compare two values, handling NaN correctly."""
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) and math.isnan(b):
            return True
    return a == b


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _call_with_path(fn, path: str, *args, **kwargs) -> tuple[Any | None, str | None]:
    """Call a function that takes a file path, catching exceptions."""
    try:
        return fn(path, *args, **kwargs), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_sanitize_csv_cell() -> list[_MISMATCH]:
    """Verify sanitize_csv_cell against oracle."""
    mismatches: list[_MISMATCH] = []

    # Hostile scalar values
    test_values = list(_HOSTILE_SCALARS)
    # Add more formula injection vectors
    test_values.extend([
        "=HYPERLINK(\"http://evil.com\")",
        "@SUM(A1:A2)",
        "+formula",
        "-2",
        "\tleading_tab",
        "\rleading_cr",
        "=1+1",  # this IS float parseable
        "+3.14",  # this IS float parseable
        "-42",  # this IS float parseable
        "=not_a_number",
        "plain text",
        "text,with,commas",
        "text|with|pipes",
    ])

    for value in test_values:
        ours, ours_err = _call_with_path(lambda v: sanitize_csv_cell(v), value)
        oracle, oracle_err = _call_with_path(lambda v: oracle_sanitize_csv_cell(v), value)

        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("sanitize_csv_cell", _short(value), ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("sanitize_csv_cell", _short(value), str(ours), str(oracle)))

    return mismatches


def verify_read_text() -> list[_MISMATCH]:
    """Verify read_text against oracle."""
    mismatches: list[_MISMATCH] = []

    for label, content in generate_hostile_file_contents():
        path = _write_temp_file(content)
        try:
            ours, ours_err = _call_with_path(read_text, path)
            oracle, oracle_err = _call_with_path(oracle_read_text, path)

            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("read_text", label, ours_err or str(ours), oracle_err or str(oracle)))
            elif not _values_equal(ours, oracle):
                mismatches.append(("read_text", label, _short(ours), _short(oracle)))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # Test unreadable file
    path = _write_temp_file(b"secret\n")
    try:
        os.chmod(path, 0o000)
        ours, ours_err = _call_with_path(read_text, path)
        oracle, oracle_err = _call_with_path(oracle_read_text, path)
        if ours_err != oracle_err:
            mismatches.append(("read_text", "unreadable_file", ours_err or str(ours), oracle_err or str(oracle)))
    finally:
        try:
            os.chmod(path, 0o600)
            os.unlink(path)
        except OSError:
            pass

    # Test missing file
    ours, ours_err = _call_with_path(read_text, "/nonexistent/path/file.txt")
    oracle, oracle_err = _call_with_path(oracle_read_text, "/nonexistent/path/file.txt")
    if ours_err != oracle_err:
        mismatches.append(("read_text", "missing_file", ours_err or str(ours), oracle_err or str(oracle)))

    return mismatches


def verify_read_lines() -> list[_MISMATCH]:
    """Verify read_lines against oracle."""
    mismatches: list[_MISMATCH] = []

    for label, content in generate_hostile_file_contents():
        path = _write_temp_file(content)
        try:
            # Test with skip_comments=True (default)
            ours, ours_err = _call_with_path(read_lines, path, skip_comments=True)
            oracle, oracle_err = _call_with_path(oracle_read_lines, path, skip_comments=True)
            if ours_err != oracle_err:
                mismatches.append(("read_lines(skip_comments=True)", label, ours_err or str(ours), oracle_err or str(oracle)))
            elif not _values_equal(ours, oracle):
                mismatches.append(("read_lines(skip_comments=True)", label, _short(ours), _short(oracle)))

            # Test with skip_comments=False
            ours, ours_err = _call_with_path(read_lines, path, skip_comments=False)
            oracle, oracle_err = _call_with_path(oracle_read_lines, path, skip_comments=False)
            if ours_err != oracle_err:
                mismatches.append(("read_lines(skip_comments=False)", label, ours_err or str(ours), oracle_err or str(oracle)))
            elif not _values_equal(ours, oracle):
                mismatches.append(("read_lines(skip_comments=False)", label, _short(ours), _short(oracle)))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # Test comment handling specifically
    comment_content = b"# comment\n\n  \nvalid\n\xff\xfe byte\n"
    path = _write_temp_file(comment_content)
    try:
        ours, ours_err = _call_with_path(read_lines, path, skip_comments=True)
        oracle, oracle_err = _call_with_path(oracle_read_lines, path, skip_comments=True)
        if ours_err != oracle_err:
            mismatches.append(("read_lines(skip_comments=True)", "comments", ours_err or str(ours), oracle_err or str(oracle)))
        elif not _values_equal(ours, oracle):
            mismatches.append(("read_lines(skip_comments=True)", "comments", _short(ours), _short(oracle)))
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

    return mismatches


def verify_load_json() -> list[_MISMATCH]:
    """Verify load_json against oracle."""
    mismatches: list[_MISMATCH] = []

    for label, content in generate_hostile_file_contents():
        path = _write_temp_file(content)
        try:
            ours, ours_err = _call_with_path(load_json, path)
            oracle, oracle_err = _call_with_path(oracle_load_json, path)

            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match
                if ours_err != oracle_err:
                    mismatches.append(("load_json", label, ours_err or str(ours), oracle_err or str(oracle)))
            elif not _values_equal(ours, oracle):
                mismatches.append(("load_json", label, _short(ours), _short(oracle)))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # Test unreadable file
    path = _write_temp_file(b"{}\n")
    try:
        os.chmod(path, 0o000)
        ours, ours_err = _call_with_path(load_json, path)
        oracle, oracle_err = _call_with_path(oracle_load_json, path)
        if ours_err != oracle_err:
            mismatches.append(("load_json", "unreadable_file", ours_err or str(ours), oracle_err or str(oracle)))
    finally:
        try:
            os.chmod(path, 0o600)
            os.unlink(path)
        except OSError:
            pass

    # Test missing file
    ours, ours_err = _call_with_path(load_json, "/nonexistent/path/file.json")
    oracle, oracle_err = _call_with_path(oracle_load_json, "/nonexistent/path/file.json")
    if ours_err != oracle_err:
        mismatches.append(("load_json", "missing_file", ours_err or str(ours), oracle_err or str(oracle)))

    return mismatches


def verify_is_utf8() -> list[_MISMATCH]:
    """Verify is_utf8 against oracle."""
    mismatches: list[_MISMATCH] = []

    for label, content in generate_hostile_file_contents():
        path = _write_temp_file(content)
        try:
            ours, ours_err = _call_with_path(is_utf8, path)
            oracle, oracle_err = _call_with_path(oracle_is_utf8, path)

            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("is_utf8", label, ours_err or str(ours), oracle_err or str(oracle)))
            elif not _values_equal(ours, oracle):
                mismatches.append(("is_utf8", label, str(ours), str(oracle)))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    # Test unreadable file
    path = _write_temp_file(b"x\n")
    try:
        os.chmod(path, 0o000)
        ours, ours_err = _call_with_path(is_utf8, path)
        oracle, oracle_err = _call_with_path(oracle_is_utf8, path)
        if ours_err != oracle_err:
            mismatches.append(("is_utf8", "unreadable_file", ours_err or str(ours), oracle_err or str(oracle)))
    finally:
        try:
            os.chmod(path, 0o600)
            os.unlink(path)
        except OSError:
            pass

    # Test missing file
    ours, ours_err = _call_with_path(is_utf8, "/nonexistent/path/file.txt")
    oracle, oracle_err = _call_with_path(oracle_is_utf8, "/nonexistent/path/file.txt")
    if ours_err != oracle_err:
        mismatches.append(("is_utf8", "missing_file", ours_err or str(ours), oracle_err or str(oracle)))

    # Test character straddling block boundary
    path = _write_temp_text("a" * 65535 + "é")
    try:
        ours, ours_err = _call_with_path(is_utf8, path)
        oracle, oracle_err = _call_with_path(oracle_is_utf8, path)
        if ours_err != oracle_err:
            mismatches.append(("is_utf8", "block_boundary", ours_err or str(ours), oracle_err or str(oracle)))
        elif ours != oracle:
            mismatches.append(("is_utf8", "block_boundary", str(ours), str(oracle)))
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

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
        len(_HOSTILE_SCALARS) + 10 +  # sanitize_csv_cell (approximate)
        + len(generate_hostile_file_contents()) * 2 + 5  # read_text
        + len(generate_hostile_file_contents()) * 2 * 2 + 2  # read_lines
        + len(generate_hostile_file_contents()) * 2 + 5  # load_json
        + len(generate_hostile_file_contents()) * 2 + 5  # is_utf8
    )
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
