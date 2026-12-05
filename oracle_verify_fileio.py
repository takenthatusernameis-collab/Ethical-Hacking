#!/usr/bin/env python3
"""Independent oracle verification for ethscan.fileio pure helpers.

This script verifies the pure helpers in ethscan.fileio against stdlib-only
oracles over a hostile input matrix.

Functions verified:
- sanitize_csv_cell (CWE-1236 formula-injection sanitizer — security-relevant)
- read_text
- read_lines
- load_json
- is_utf8

The file-writing helpers (write_text, write_json, _atomic_write) are
exercised via tmp files in the verification.

The script runs silently on success, prints mismatches on failure, and
exits with non-zero code if any oracle mismatch is found.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from ethscan.fileio import (
    csv_writer,
    is_utf8,
    load_json,
    read_lines,
    read_text,
    sanitize_csv_cell,
    write_json,
    write_text,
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


def oracle_read_text(path: Path) -> str:
    """Oracle for read_text using stdlib only."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def oracle_read_lines(path: Path, *, skip_comments: bool = True) -> list[str]:
    """Oracle for read_lines using stdlib only."""
    lines: list[str] = []
    text = oracle_read_text(path)
    for raw_line in text.split("\n"):
        stripped = raw_line.strip()
        if not stripped:
            continue
        if skip_comments and stripped.startswith("#"):
            continue
        lines.append(stripped)
    return lines


def oracle_load_json(path: Path) -> Any:
    """Oracle for load_json using stdlib only.

    Mirrors the implementation: depth guard (ignoring brackets in strings),
    then json.loads. RecursionError is converted to ValueError.
    """
    with open(path, encoding="utf-8", errors="replace") as handle:
        text = handle.read()

    # Depth guard (same logic as ethscan.fileio.load_json)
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
        raise ValueError("the file nests too deeply to be parsed as JSON") from exc


def oracle_is_utf8(path: Path) -> bool:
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


def oracle_write_text(path: Path, content: str, *, encoding: str = "utf-8") -> None:
    """Oracle for write_text using stdlib only (atomic write)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(
        mode="w",
        dir=str(path.parent),
        prefix=path.name + ".",
        suffix=".tmp",
        delete=False,
        encoding=encoding,
    )
    try:
        with tmp as handle:
            handle.write(content)
        os.replace(tmp.name, path)
    except BaseException:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise


def oracle_write_json(path: Path, data: Any, *, indent: int = 2) -> None:
    """Oracle for write_json using stdlib only (atomic write)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(
        mode="w",
        dir=str(path.parent),
        prefix=path.name + ".",
        suffix=".tmp",
        delete=False,
        encoding="utf-8",
    )
    try:
        with tmp as handle:
            json.dump(data, handle, indent=indent)
            handle.write("\n")
        os.replace(tmp.name, path)
    except BaseException:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
        raise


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


def _write_bytes(path: Path, content: bytes) -> None:
    path.write_bytes(content)


def _write_text(path: Path, content: str) -> None:
    path.write_text(content)


def generate_hostile_sanitize_inputs() -> list[object]:
    """Hostile values for sanitize_csv_cell."""
    values: list[object] = list(_HOSTILE_SCALARS)
    # Additional edge cases for formula injection
    values.extend([
        "=HYPERLINK(\"http://evil.com\")",
        "+123",
        "-456",
        "@SUM(A1:A2)",
        "\tcell",
        "\rcell",
        "=1+1",  # parseable as float? No, = is not valid float prefix
        "+1.5",  # parseable as float
        "-2.5",  # parseable as float
        "=NOT_A_NUMBER",
        "  =leading_space",  # doesn't start with trigger
        "",
        "plain text",
        "123",
        "3.14",
    ])
    return values


def generate_hostile_file_contents() -> list[bytes]:
    """Hostile file contents for read_text, read_lines, load_json, is_utf8."""
    contents: list[bytes] = [
        b"",  # empty
        b"hello\nworld\n",  # normal
        b"caf\xe9\n",  # invalid UTF-8 (latin-1 é)
        b"\xff\xfe not utf-8\n",  # UTF-16 BOM + garbage
        b"line1\r\nline2\rline3\n",  # mixed line endings
        b"# comment\nvalid\n  # indented\nanother\n",  # comments
        b"  \n\n  \n",  # only whitespace
        b"not json at all",  # invalid JSON
        b'{"key": "value"}',  # valid JSON
        b"[" * 2000 + b"]" * 2000,  # deeply nested JSON
        b"[" * 500 + b"]" * 500,  # moderately nested (under 1000)
        b'{"pattern": "' + b"[" * 1500 + b'"}',  # bracket-heavy string
        b'{"pattern": "\\"' + b"[" * 1500 + b'\\""}',  # escaped quotes around brackets
        b"]",  # stray closing bracket
        b"caf\xc3\xa9\n",  # valid UTF-8 é
        b"a" * 65535 + "é".encode(),  # multi-byte char on block boundary
    ]
    return contents


def generate_hostile_json_inputs() -> list[bytes]:
    """Hostile JSON file contents specifically for load_json."""
    contents: list[bytes] = [
        b"{}",
        b'{"a": 1}',
        b'{"nested": {"deep": [1, 2, {"x": null}]}}',
        b"not json",
        b'{"unclosed": "string',
        b"[1, 2, 3",
        b'{"key": [1, 2, 3]}',
        b'{"click": "=cmd", "pyyaml": "+cmd"}',  # formula injection in JSON
        b"[" * 20000 + b"]" * 20000,  # too deep
    ]
    return contents


_CSV_HOSTILE_ROWS: list[list[object]] = [
    ["=cmd", "+cmd", "-1", "@x", "\ttab", "\rcr"],
    ["plain", "text", "123", "-456"],
    [None, 42, True, ""],
    ["a,b", '"quoted"', "line\nbreak"],
    [float("nan"), float("inf"), float("-inf")],
    [{"k": "v"}, [1, 2], ("tuple",)],
]


# ──────────────────────────────────────────────────────────────────────────────
# Verification functions
# ──────────────────────────────────────────────────────────────────────────────

_MISMATCH = tuple[str, str, str, str]


def _short(value: object) -> str:
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _values_equal(a: object, b: object) -> bool:
    """Compare two values, handling NaN correctly (NaN == NaN for our purposes)."""
    if isinstance(a, float) and isinstance(b, float):
        if a != a and b != b:  # both are NaN
            return True
    return a == b


def _call_with_exception(fn, *args, **kwargs) -> tuple[Any | None, str | None]:
    try:
        return fn(*args, **kwargs), None
    except Exception as e:  # noqa: BLE001
        return None, f"EXCEPTION {type(e).__name__}: {e}"


def verify_sanitize_csv_cell() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    for value in generate_hostile_sanitize_inputs():
        ours, ours_err = _call_with_exception(sanitize_csv_cell, value)
        oracle, oracle_err = _call_with_exception(oracle_sanitize_csv_cell, value)
        label = _short(value)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("sanitize_csv_cell", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        if not _values_equal(ours, oracle):
            mismatches.append(("sanitize_csv_cell", label, str(ours), str(oracle)))
    return mismatches


def verify_read_text() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        for content in generate_hostile_file_contents():
            path = tmpdir_path / "test.txt"
            _write_bytes(path, content)
            label = _short(content[:50])
            ours, ours_err = _call_with_exception(read_text, path)
            oracle, oracle_err = _call_with_exception(oracle_read_text, path)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("read_text", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append(("read_text", label, str(ours), str(oracle)))
    return mismatches


def verify_read_lines() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        for content in generate_hostile_file_contents():
            path = tmpdir_path / "test.txt"
            _write_bytes(path, content)
            label = _short(content[:50])
            # Test with skip_comments=True (default)
            ours, ours_err = _call_with_exception(read_lines, path)
            oracle, oracle_err = _call_with_exception(oracle_read_lines, path)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("read_lines(skip_comments=True)", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append(("read_lines(skip_comments=True)", label, str(ours), str(oracle)))

            # Test with skip_comments=False
            ours, ours_err = _call_with_exception(read_lines, path, skip_comments=False)
            oracle, oracle_err = _call_with_exception(oracle_read_lines, path, skip_comments=False)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("read_lines(skip_comments=False)", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append(("read_lines(skip_comments=False)", label, str(ours), str(oracle)))
    return mismatches


def verify_load_json() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        for content in generate_hostile_json_inputs():
            path = tmpdir_path / "test.json"
            _write_bytes(path, content)
            label = _short(content[:50])
            ours, ours_err = _call_with_exception(load_json, path)
            oracle, oracle_err = _call_with_exception(oracle_load_json, path)
            if ours_err is not None or oracle_err is not None:
                # Parity: identical exceptions are a match
                if ours_err != oracle_err:
                    mismatches.append(("load_json", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append(("load_json", label, str(ours), str(oracle)))
    return mismatches


def verify_is_utf8() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        for content in generate_hostile_file_contents():
            path = tmpdir_path / "test.txt"
            _write_bytes(path, content)
            label = _short(content[:50])
            ours, ours_err = _call_with_exception(is_utf8, path)
            oracle, oracle_err = _call_with_exception(oracle_is_utf8, path)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("is_utf8", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            if not _values_equal(ours, oracle):
                mismatches.append(("is_utf8", label, str(ours), str(oracle)))
        # Also test unreadable file
        missing = tmpdir_path / "missing.txt"
        label = "missing file"
        ours, ours_err = _call_with_exception(is_utf8, missing)
        oracle, oracle_err = _call_with_exception(oracle_is_utf8, missing)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("is_utf8", label, ours_err or str(ours), oracle_err or str(oracle)))
        elif not _values_equal(ours, oracle):
            mismatches.append(("is_utf8", label, str(ours), str(oracle)))
    return mismatches


def verify_write_text() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        test_contents = ["hello\nworld\n", "café\n", "", "a\n" * 1000]
        for content in test_contents:
            path = tmpdir_path / "out.txt"
            label = _short(content[:50])
            ours, ours_err = _call_with_exception(write_text, path, content)
            oracle, oracle_err = _call_with_exception(oracle_write_text, path, content)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("write_text", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            # Verify written content matches
            ours_read = path.read_text()
            oracle_path = tmpdir_path / "oracle_out.txt"
            oracle_write_text(oracle_path, content)
            oracle_read = oracle_path.read_text()
            if ours_read != oracle_read:
                mismatches.append(("write_text", label, str(ours_read), str(oracle_read)))

            # Test atomicity: write to existing file
            path.write_text("original\n")
            ours2, ours2_err = _call_with_exception(write_text, path, content)
            if ours2_err is not None:
                mismatches.append(("write_text overwrite", label, ours2_err, "no error"))
                continue
            ours_read2 = path.read_text()
            if ours_read2 != content:
                mismatches.append(("write_text overwrite", label, str(ours_read2), content))

    return mismatches


def verify_write_json() -> list[_MISMATCH]:
    mismatches: list[_MISMATCH] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        test_data = [
            {"key": "value"},
            {"port": 80, "host": "127.0.0.1"},
            {"nested": {"deep": [1, 2, {"x": None}]}},
            {},
            {"click": "=cmd", "pyyaml": "+cmd"},  # formula injection in JSON
        ]
        for data in test_data:
            path = tmpdir_path / "out.json"
            label = _short(str(data)[:50])
            ours, ours_err = _call_with_exception(write_json, path, data)
            oracle, oracle_err = _call_with_exception(oracle_write_json, path, data)
            if ours_err is not None or oracle_err is not None:
                if ours_err != oracle_err:
                    mismatches.append(("write_json", label, ours_err or str(ours), oracle_err or str(oracle)))
                continue
            # Verify written content matches
            ours_read = load_json(path)
            oracle_path = tmpdir_path / "oracle_out.json"
            oracle_write_json(oracle_path, data)
            oracle_read = load_json(oracle_path)
            if not _values_equal(ours_read, oracle_read):
                mismatches.append(("write_json", label, str(ours_read), str(oracle_read)))
    return mismatches


def verify_csv_writer() -> list[_MISMATCH]:
    """Verify SanitizingCSVWriter / csv_wrapper against oracle."""
    mismatches: list[_MISMATCH] = []
    for i, row in enumerate(_CSV_HOSTILE_ROWS):
        label = f"row_{i}"
        output_ours = io.StringIO()
        output_oracle = io.StringIO()
        writer_ours = csv_writer(output_ours)
        writer_oracle = csv.writer(output_oracle)
        ours, ours_err = _call_with_exception(writer_ours.writerow, row)
        def oracle_writer(r, w=writer_oracle):
            w.writerow([oracle_sanitize_csv_cell(c) for c in r])
        oracle, oracle_err = _call_with_exception(oracle_writer, row)
        if ours_err is not None or oracle_err is not None:
            if ours_err != oracle_err:
                mismatches.append(("csv_writer", label, ours_err or str(ours), oracle_err or str(oracle)))
            continue
        ours_out = output_ours.getvalue().rstrip("\r\n")
        oracle_out = output_oracle.getvalue().rstrip("\r\n")
        if ours_out != oracle_out:
            mismatches.append(("csv_writer", label, str(ours_out), str(oracle_out)))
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

    print("Verifying write_text...", file=sys.stderr)
    mismatches = verify_write_text()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying write_json...", file=sys.stderr)
    mismatches = verify_write_json()
    all_mismatches.extend(mismatches)
    print(f"  {'FAIL: %d mismatches' % len(mismatches) if mismatches else 'OK'}", file=sys.stderr)

    print("Verifying csv_writer / SanitizingCSVWriter...", file=sys.stderr)
    mismatches = verify_csv_writer()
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
        len(generate_hostile_sanitize_inputs())
        + len(generate_hostile_file_contents()) * 2  # read_text + read_lines (2 modes)
        + len(generate_hostile_json_inputs())
        + len(generate_hostile_file_contents()) + 1  # is_utf8 + missing
        + 4  # write_text
        + 5  # write_json
        + len(_CSV_HOSTILE_ROWS)
    )
    print(f"\n=== ALL VERIFICATIONS PASSED ({total} checks) ===", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())